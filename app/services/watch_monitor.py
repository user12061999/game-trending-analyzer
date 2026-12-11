"""Independent store observations for user-selected competitors, including games outside Top N."""

import hashlib
import json
import os
import threading
import time
from datetime import date, datetime

from app import config
from app.analytics.review_trends import save_reviews
from app.database.db import get_db_connection
from app.services.chart_sources import chart_state
from app.services.store_client import StoreClient

_guard = threading.Lock()


def monitor_status():
    conn = get_db_connection()
    try:
        latest = conn.execute("SELECT * FROM monitor_runs ORDER BY id DESC LIMIT 1").fetchone()
        lock = config.DB_PATH.parent / "monitor.lock"
        running = _guard.locked() or (lock.exists() and time.time() - lock.stat().st_mtime < 7200)
        return {"running": running, "latest_run": dict(latest) if latest else None}
    finally:
        conn.close()


def _change(conn, target, kind, old, new, summary, source_url, now):
    digest = hashlib.sha256(json.dumps([target["id"], kind, old, new, now[:10]], sort_keys=True).encode()).hexdigest()
    conn.execute("""INSERT OR IGNORE INTO watch_changes(target_id,game_id,title,platform,country,kind,
        observed_at,before_value,after_value,summary,source_url,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (target["id"], target["game_id"], target["title"], target["platform"], target["country"], kind, now,
         json.dumps(old, ensure_ascii=False), json.dumps(new, ensure_ascii=False), summary, source_url or "", digest))
    if kind in ("update", "price") and source_url:
        conn.execute("""INSERT OR IGNORE INTO game_events(game_id,event_date,event_type,title,source_url,notes,
            created_at,event_key,platform,country,source_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (target["game_id"], now[:10], "update" if kind == "update" else "sale", summary, source_url,
             "Ngày phát hiện thay đổi qua store, có thể khác ngày nhà phát hành áp dụng. " + target["country"],
             now, "monitor:" + digest, target["platform"], target["country"], "store_observation"))


def observe_target(target, client, now=None, collect_reviews=True):
    now = now or datetime.now().isoformat(timespec="seconds")
    state = chart_state(target, date.fromisoformat(now[:10]))
    try:
        metadata = client.metadata(target)
        status, error = "success", None
    except Exception as exc:
        metadata, status, error = {}, "failed", str(exc)[:300]
    conn = get_db_connection()
    try:
        old = conn.execute("SELECT * FROM watch_observations WHERE target_id=? AND metadata_status='success' ORDER BY id DESC LIMIT 1", (target["id"],)).fetchone()
        old_rank = conn.execute("SELECT * FROM watch_observations WHERE target_id=? AND chart_status IN ('in_top','outside_top') ORDER BY id DESC LIMIT 1", (target["id"],)).fetchone()
        if old and status == "success":
            if target["track_updates"] and old["version"] and metadata.get("version") and old["version"] != metadata["version"]:
                _change(conn, target, "update", old["version"], metadata["version"], f"Phiên bản: {old['version']} → {metadata['version']}", metadata.get("source_url"), now)
            price = metadata.get("price_amount")
            if (target["track_price"] and price is not None and old["price_amount"] is not None and old["currency"]
                    and old["currency"] == metadata.get("currency") and price != old["price_amount"]):
                _change(conn, target, "price", old["price_amount"], price, f"Giá: {old['price_amount']:g} → {price:g} {old['currency']}", metadata.get("source_url"), now)
            rating = metadata.get("rating")
            if target["track_rating"] and old["rating"] is not None and rating is not None and abs(rating - old["rating"]) >= 0.2:
                _change(conn, target, "rating", old["rating"], rating, f"Rating: {old['rating']:.2f} → {rating:.2f}", metadata.get("source_url"), now)
        if old_rank and target["track_rank"]:
            if state["chart_status"] == "in_top" and old_rank["rank"] is not None and abs(state["rank"] - old_rank["rank"]) >= target["rank_threshold"]:
                _change(conn, target, "rank", old_rank["rank"], state["rank"], f"Thứ hạng: #{old_rank['rank']} → #{state['rank']}", state["chart_source_url"], now)
            elif state["chart_status"] == "outside_top" and old_rank["chart_status"] == "in_top":
                _change(conn, target, "outside_top", old_rank["rank"], None, f"Không xuất hiện trong Top {state['top_n']} đã quan sát", state["chart_source_url"], now)
            elif state["chart_status"] == "in_top" and old_rank["chart_status"] == "outside_top":
                _change(conn, target, "reentry", None, state["rank"], f"Trở lại bảng ở #{state['rank']}", state["chart_source_url"], now)
        fields = ("title", "version", "price_amount", "currency", "rating", "rating_count", "release_date", "source_url")
        conn.execute("""INSERT INTO watch_observations(target_id,observed_at,title,version,price_amount,currency,rating,
            rating_count,release_date,source_url,metadata_status,error,rank,chart_status,chart_date,top_n,chart_source_url)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (target["id"], now, *[metadata.get(f) for f in fields], status, error,
                state["rank"], state["chart_status"], state["chart_date"], state["top_n"], state["chart_source_url"]))
        conn.commit()
    finally:
        conn.close()
    if not collect_reviews:
        return {"target_id": target["id"], "metadata_status": status, "chart_status": state["chart_status"], "review_status": "shared_sample"}
    try:
        reviews = client.reviews(target)
        review_result = save_reviews(target, reviews)
        review_status, review_error = "success", None
    except Exception as exc:
        reviews, review_result, review_status, review_error = [], {}, "failed", str(exc)[:300]
    conn = get_db_connection()
    try:
        conn.execute("INSERT INTO review_fetches(game_id,platform,country,fetched_at,status,items_count,error) VALUES (?,?,?,?,?,?,?)",
            (target["game_id"], target["platform"], target["country"], now, review_status, len(reviews), review_error))
        conn.commit()
    finally:
        conn.close()
    return {"target_id": target["id"], "metadata_status": status, "chart_status": state["chart_status"],
            "review_status": review_status, **review_result}


def refresh_watchlist(client=None):
    if not _guard.acquire(blocking=False):
        return {"status": "busy"}
    lock = config.DB_PATH.parent / "monitor.lock"
    fd = None
    run_id = None
    try:
        try:
            if lock.exists() and time.time() - lock.stat().st_mtime > 7200:
                lock.unlink()
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return {"status": "busy"}
        conn = get_db_connection()
        try:
            targets = [dict(r) for r in conn.execute("SELECT * FROM watch_targets WHERE active=1 ORDER BY id LIMIT 100")]
            cur = conn.execute("INSERT INTO monitor_runs(started_at,status,targets_count) VALUES (?,'running',?)",
                (datetime.now().isoformat(timespec="seconds"), len(targets)))
            run_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        results, review_keys = [], set()
        store = client or StoreClient()
        for target in targets:
            # The same game's review sample need only be fetched once per store/country/run.
            key = (target["game_id"], target["platform"], target["country"])
            collect_reviews = key not in review_keys
            review_keys.add(key)
            results.append(observe_target(target, store, collect_reviews=collect_reviews))
        result = {"status": "completed", "targets": results}
        from app.analytics.personal_brief import save_daily_brief
        save_daily_brief()
        from app.notifications.notifier import AlertNotifier
        from app.notifications.alert_engine import AlertEngine
        notifier = AlertNotifier()
        try:
            result["alerts"] = AlertEngine(notifier).send_watchlist_alerts(notifier.get_config())
        except Exception:
            result["alerts"] = {"error": "Không gửi được cảnh báo Watchlist; có thể chạy kiểm tra lại."}
        return result
    except Exception as exc:
        result = {"status": "failed", "error": str(exc)[:300]}
        return result
    finally:
        if run_id is not None:
            conn = get_db_connection()
            try:
                conn.execute("UPDATE monitor_runs SET finished_at=?,status=?,result_json=? WHERE id=?",
                    (datetime.now().isoformat(timespec="seconds"), result["status"], json.dumps(result), run_id))
                conn.commit()
            finally:
                conn.close()
        if fd is not None:
            os.close(fd)
            lock.unlink(missing_ok=True)
        _guard.release()
