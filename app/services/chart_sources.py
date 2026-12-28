"""Observed chart coverage and validated, previewable Android CSV imports."""

import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

from app.config import SUPPORTED_COUNTRIES
from app.database.db import get_db_connection, save_snapshot_batch


def record_chart_run(records, platform, country, ranking_type, top_n, status="success", connection=None,
                     source_name="crawler", source_url="", snapshot_date=None, content_hash=None, complete=None,
                     error_message=None, config_hash=None):
    conn = connection or get_db_connection()
    if complete is None:
        ranks = sorted(r["rank"] for r in records)
        # Snapshot upserts collapse repeated game IDs, even if every rank was present.
        game_ids = [r["game_id"] for r in records if "game_id" in r]
        complete = (ranks == list(range(1, top_n + 1)) and len(set(game_ids)) == len(game_ids))
    is_complete = status == "success" and complete
    first = records[0] if records else {}
    conn.execute("""INSERT INTO chart_runs (platform,country,ranking_type,snapshot_date,collected_at,
        rank_source,source_name,source_url,top_n,items_count,is_complete,status,content_hash,error_message,config_hash)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(platform,country,ranking_type,snapshot_date,source_name)
        DO UPDATE SET collected_at=excluded.collected_at,top_n=excluded.top_n,items_count=excluded.items_count,
        is_complete=excluded.is_complete,status=excluded.status,source_url=excluded.source_url,content_hash=excluded.content_hash,
        rank_source=excluded.rank_source,error_message=excluded.error_message,config_hash=excluded.config_hash""",
        (platform, country, ranking_type, snapshot_date or first.get("snapshot_date") or date.today().isoformat(),
         datetime.now().isoformat(timespec="microseconds"), first.get("rank_source", "unknown"), source_name,
         source_url or first.get("source_url", ""), top_n, len(records), int(is_complete), status, content_hash, error_message, config_hash))
    if connection is None:
        conn.commit()
        conn.close()


def chart_state(target, today=None):
    today = today or date.today()
    platform, country, rtype = target["platform"], target["country"], target["ranking_type"]
    if platform == "mobile_googleplay":
        rtype = "external_" + rtype.removeprefix("external_")
    conn = get_db_connection()
    try:
        run = conn.execute("""SELECT * FROM chart_runs WHERE platform=? AND country=? AND ranking_type=?
            AND snapshot_date<=? ORDER BY snapshot_date DESC,collected_at DESC,id DESC LIMIT 1""",
            (platform, country, rtype, today.isoformat())).fetchone()
        base = {"rank": None, "chart_status": "unavailable", "chart_date": None, "top_n": None, "chart_source_url": ""}
        if run:
            base.update(chart_date=run["snapshot_date"], top_n=run["top_n"], chart_source_url=run["source_url"])
            if run["status"] != "success":
                return {**base, "chart_status": "source_error"}
            if run["snapshot_date"] != today.isoformat():
                return {**base, "chart_status": "stale"}
            row = conn.execute("""SELECT rank,source_url FROM snapshots WHERE game_id=? AND platform=?
                AND country=? AND ranking_type=? AND snapshot_date=? AND rank_source IN ('official_chart','external_chart')
                AND (?='' OR source_url=?)""",
                (target["game_id"], platform, country, rtype, run["snapshot_date"], run["source_url"], run["source_url"])).fetchone()
            if row:
                return {**base, "rank": row["rank"], "chart_status": "in_top", "chart_source_url": row["source_url"]}
            return {**base, "chart_status": "outside_top" if run["is_complete"] else "partial"}
        # A legacy point can establish presence, never the completeness of the whole chart.
        row = conn.execute("""SELECT rank,snapshot_date,source_url FROM snapshots WHERE game_id=? AND platform=?
            AND country=? AND ranking_type=? AND snapshot_date<=? AND rank_source IN ('official_chart','external_chart')
            ORDER BY snapshot_date DESC LIMIT 1""", (target["game_id"], platform, country, rtype, today.isoformat())).fetchone()
        if row:
            return {**base, "rank": row["rank"] if row["snapshot_date"] == today.isoformat() else None,
                    "chart_date": row["snapshot_date"], "chart_source_url": row["source_url"],
                    "chart_status": "in_top" if row["snapshot_date"] == today.isoformat() else "stale"}
        return base
    finally:
        conn.close()


def parse_android_csv(text, source_name, source_url, top_n, complete, verified):
    """One import may contain several dated charts; each is validated independently."""
    if not source_name.strip() or len(source_name) > 120:
        raise ValueError("Cần tên nguồn (tối đa 120 ký tự)")
    parsed = urlparse(source_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Cần URL nguồn HTTP(S) không chứa thông tin đăng nhập")
    if not verified:
        raise ValueError("Cần xác nhận đây là BXH theo quốc gia từ nguồn khai báo, không phải kết quả tìm kiếm")
    if not 1 <= top_n <= 1000:
        raise ValueError("Top N phải trong 1–1000")
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    required = {"snapshot_date", "country", "ranking_type", "rank", "game_id", "title"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError("Thiếu cột CSV: " + ", ".join(sorted(required - set(reader.fieldnames or []))))
    groups, errors = defaultdict(list), []
    countries = {c["code"] for c in SUPPORTED_COUNTRIES} - {"global"}
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("Tên cột CSV bị trùng")
    for number, row in enumerate(reader, 2):
        if number > 5001:
            errors.append("Tối đa 5000 dòng cho mỗi file")
            break
        try:
            if None in row:
                raise ValueError("số ô vượt quá số cột")
            day = date.fromisoformat(row["snapshot_date"].strip())
            if day > date.today():
                raise ValueError("ngày quan sát ở tương lai")
            country, rtype = row["country"].strip().lower(), row["ranking_type"].strip()
            if country not in countries or rtype not in ("top_grossing", "top_free"):
                raise ValueError("quốc gia hoặc loại BXH không hợp lệ")
            package = row["game_id"].strip().removeprefix("gp_")
            if not re.fullmatch(r"[A-Za-z][\w]*(?:\.[A-Za-z_][\w]*)+", package):
                raise ValueError("game_id phải là package Android hoặc gp_package")
            rank = int(row["rank"])
            title = row["title"].strip()
            if not title or len(title) > 200 or not 1 <= rank <= top_n:
                raise ValueError("tên game trống/quá dài hoặc rank nằm ngoài Top N")
            score = float(row["score"]) if row.get("score", "").strip() else None
            if score is not None and not 0 <= score <= 5:
                raise ValueError("rating ngoài 0–5")
            rec = {"snapshot_date": day.isoformat(), "snapshot_time": now, "period_type": "daily",
                "week_number": day.strftime("%G-W%V"), "platform": "mobile_googleplay", "country": country,
                "ranking_type": "external_" + rtype, "rank": rank, "game_id": "gp_" + package, "title": title,
                "developer": row.get("developer", ""), "genre": row.get("genre", ""), "score": score,
                "score_source": "observed" if score is not None else "unavailable", "price": row.get("price", "") or "N/A",
                "player_count": 0, "estimated_downloads": "", "icon_url": "",
                "store_url": f"https://play.google.com/store/apps/details?id={package}&gl={country}",
                "rank_change_day": 0, "rank_change_week": 0, "is_new_entry": 0,
                "rank_source": "external_chart", "source_url": source_url, "source_country": country,
                "source_query": source_name.strip()}
            groups[(country, rec["ranking_type"], day.isoformat())].append(rec)
        except (ValueError, TypeError, AttributeError) as exc:
            errors.append(f"Dòng {number}: {exc}")
    if not groups and not errors:
        errors.append("File không có bản ghi")
    for key, rows in groups.items():
        if len({r["rank"] for r in rows}) != len(rows) or len({r["game_id"] for r in rows}) != len(rows):
            errors.append(f"{key}: trùng rank hoặc game trong cùng BXH")
        if complete and sorted(r["rank"] for r in rows) != list(range(1, top_n + 1)):
            errors.append(f"{key}: khai báo đầy đủ nhưng thiếu rank trong 1–{top_n}")
    digest = hashlib.sha256(json.dumps([text, source_name.strip(), source_url, top_n, complete, verified], ensure_ascii=False).encode()).hexdigest()
    return {"groups": groups, "errors": errors[:30], "digest": digest}


def import_android_csv(text, source_name, source_url, top_n, complete, verified, preview=True, expected_digest=None):
    parsed = parse_android_csv(text, source_name, source_url, top_n, complete, verified)
    rows = [r for group in parsed["groups"].values() for r in group]
    result = {"valid": not parsed["errors"], "errors": parsed["errors"], "digest": parsed["digest"],
              "rows_count": len(rows), "charts_count": len(parsed["groups"]), "preview_rows": rows[:10],
              "provenance_note": "Nguồn do người dùng khai báo, chưa kiểm chứng độc lập. Ước tính tiền chỉ bật khi có đủ dữ liệu hiệu chỉnh riêng."}
    if preview or parsed["errors"]:
        return result
    if expected_digest != parsed["digest"]:
        raise ValueError("File hoặc thiết lập đã đổi. Xem trước lại rồi nhập.")
    from app.crawlers.orchestrator import CrawlerOrchestrator
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM chart_imports WHERE content_hash=?", (parsed["digest"],)).fetchone():
            return {**result, "status": "already_imported"}
        for (country, rtype, day), group in sorted(parsed["groups"].items()):
            # Only replace the explicitly selected external chart; preserve all crawl/search history.
            conn.execute("DELETE FROM snapshots WHERE platform='mobile_googleplay' AND rank_source='external_chart' AND country=? AND ranking_type=? AND snapshot_date=?", (country, rtype, day))
            group = CrawlerOrchestrator.__new__(CrawlerOrchestrator).calculate_deltas(group, connection=conn)
            save_snapshot_batch(group, connection=conn)
            record_chart_run(group, "mobile_googleplay", country, rtype, top_n, connection=conn,
                             source_name="android_csv", source_url=source_url, snapshot_date=day,
                             content_hash=parsed["digest"], complete=complete)
        conn.execute("INSERT INTO chart_imports(imported_at,content_hash,source_name,source_url,rows_count) VALUES (?,?,?,?,?)",
                     (datetime.now().isoformat(timespec="seconds"), parsed["digest"], source_name, source_url, len(rows)))
        conn.commit()
        return {**result, "status": "imported"}
    finally:
        conn.close()
