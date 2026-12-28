"""Personal research briefs made from observed changes and chart evidence, without an LLM."""

import hashlib
import json
from datetime import date, datetime, timedelta

from app.analytics.segments import CATALOG
from app.config import SUPPORTED_COUNTRIES
from app.database.db import get_db_connection
from app.database.rank_changes import RANKED_SNAPSHOTS

DEFAULT_PREFERENCES = {"countries": [], "platforms": [], "mechanics": [], "monetization": [], "watchlist_only": True, "days": 7, "rank_threshold": 10}


def get_preferences():
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT preferences_json FROM research_preferences WHERE id=1").fetchone()
        return {**DEFAULT_PREFERENCES, **json.loads(row[0])} if row else dict(DEFAULT_PREFERENCES)
    finally:
        conn.close()


def save_preferences(preferences):
    preferences = {**DEFAULT_PREFERENCES, **preferences}
    allowed = {"countries": [c["code"] for c in SUPPORTED_COUNTRIES], "platforms": ["pc_steam", "mobile_appstore", "mobile_googleplay"], **CATALOG}
    for key, values in allowed.items():
        if not isinstance(preferences[key], list) or not set(preferences[key]).issubset(values):
            raise ValueError(f"Bộ lọc {key} không hợp lệ")
        preferences[key] = sorted(set(preferences[key]))
    if preferences["days"] not in (7, 14, 30) or not 1 <= preferences["rank_threshold"] <= 100:
        raise ValueError("Chọn 7/14/30 ngày và ngưỡng rank 1–100")
    conn = get_db_connection()
    try:
        conn.execute("INSERT INTO research_preferences VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET preferences_json=excluded.preferences_json,updated_at=excluded.updated_at",
            (json.dumps(preferences), datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    finally:
        conn.close()
    return preferences


def build_brief(target_date=None):
    end = target_date or date.today()
    preferences = get_preferences()
    start = end - timedelta(days=preferences["days"] - 1)
    conn = get_db_connection()
    try:
        tags = {}
        for r in conn.execute("SELECT game_id,dimension,tag FROM game_segments"):
            tags.setdefault(r["game_id"], {}).setdefault(r["dimension"], set()).add(r["tag"])
        watched = {(r["game_id"], r["platform"], r["country"]) for r in conn.execute("SELECT * FROM watch_targets WHERE active=1")}

        def matches(row):
            if preferences["watchlist_only"] and (row["game_id"], row["platform"], row["country"]) not in watched:
                return False
            for key, field in (("countries", "country"), ("platforms", "platform")):
                if preferences[key] and row[field] not in preferences[key]:
                    return False
            for dimension in CATALOG:
                if preferences[dimension] and not set(preferences[dimension]) & tags.get(row["game_id"], {}).get(dimension, set()):
                    return False
            return True

        changes = [dict(r) for r in conn.execute("SELECT * FROM watch_changes WHERE substr(observed_at,1,10) BETWEEN ? AND ? ORDER BY observed_at DESC,id DESC", (start.isoformat(), end.isoformat()))]
        suggestions = {"update": "Đọc ghi chú phiên bản và đối chiếu review trước/sau ngày cập nhật.",
            "price": "Kiểm tra chương trình giá trên store và đối chiếu biến động rank.",
            "rating": "Xem review mới và nhóm vấn đề được nhắc tới; không suy ra nguyên nhân chỉ từ rating.",
            "rank": "Đối chiếu các thị trường và mốc sự kiện để tìm giả thuyết cần kiểm tra.",
            "outside_top": "Kiểm tra Top N và theo dõi lần quan sát kế tiếp; ngoài Top không đồng nghĩa ngừng hoạt động.",
            "reentry": "Xem lịch sử bảng và sự kiện gần nhất."}
        items = [{**r, "action": suggestions.get(r["kind"], "Kiểm tra nguồn dữ liệu."), "evidence_type": "store_observation"} for r in changes if matches(r)]
        charts = [dict(r) for r in conn.execute(f"""SELECT * FROM {RANKED_SNAPSHOTS} WHERE snapshot_date BETWEEN ? AND ?
            AND rank_source IN ('official_chart','external_chart') AND rank_change_previous>=?
            ORDER BY snapshot_date DESC,rank_change_previous DESC""", (start.isoformat(), end.isoformat(), preferences["rank_threshold"]))]
        seen = set()
        for row in charts:
            key = (row["game_id"], row["platform"], row["country"], row["ranking_type"])
            if not matches(row) or key in seen:
                continue
            seen.add(key)
            items.append({"game_id": row["game_id"], "title": row["title"], "platform": row["platform"], "country": row["country"],
                "kind": "chart_movement", "observed_at": row["snapshot_date"],
                "summary": f"Tăng {row['rank_change_previous']} bậc từ {row['previous_snapshot_date']} đến {row['snapshot_date']} trên {row['ranking_type']}, đạt #{row['rank']}.",
                "source_url": row["source_url"], "action": suggestions["rank"], "evidence_type": row["rank_source"]})
        coverage = [dict(r) for r in conn.execute("""SELECT platform,country,ranking_type,
            COUNT(DISTINCT snapshot_date) AS days_observed, MAX(snapshot_date) AS last_date
            FROM snapshots WHERE snapshot_date BETWEEN ? AND ? AND rank_source IN ('official_chart','external_chart')
            GROUP BY platform,country,ranking_type""", (start.isoformat(), end.isoformat()))]
        coverage = [r for r in coverage if (not preferences["countries"] or r["country"] in preferences["countries"])
                    and (not preferences["platforms"] or r["platform"] in preferences["platforms"])]
        failures = [dict(r) for r in conn.execute("""SELECT t.game_id,t.title,t.platform,t.country,o.metadata_status,o.chart_status,o.error,o.observed_at
            FROM watch_targets t JOIN watch_observations o ON o.id=(SELECT MAX(id) FROM watch_observations WHERE target_id=t.id AND substr(observed_at,1,10)<=?)
            WHERE t.active=1 AND (o.metadata_status!='success' OR o.chart_status IN ('source_error','stale','partial','unavailable'))""", (end.isoformat(),)) if matches(r)]
    finally:
        conn.close()
    items = sorted(items, key=lambda r: r["observed_at"], reverse=True)[:50]
    lines = [f"# Bản tin nghiên cứu cá nhân — {end.isoformat()}", "", f"> Kỳ theo dõi: {start.isoformat()} → {end.isoformat()}",
             "> Số liệu từ mẫu theo dõi và nguồn đã ghi. Nhận định nguyên nhân cần kiểm chứng.", "", "## Thay đổi đáng chú ý"]
    for item in items:
        lines += [f"- **{item['title']}** · {item['platform']}/{item['country']} · {item['summary']}",
                  f"  - Việc cần kiểm tra: {item['action']}", f"  - Nguồn: {item['source_url'] or 'Chưa ghi URL nguồn cho dữ liệu lịch sử'}"]
    if not items:
        lines.append("- Chưa có thay đổi đáp ứng bộ lọc. Thêm mục tiêu, cập nhật Watchlist hoặc điều chỉnh phân khúc; không suy ra thị trường đứng yên.")
    lines += ["", "## Chất lượng dữ liệu"]
    lines += [f"- {r['platform']}/{r['country']}/{r['ranking_type']}: {r['days_observed']}/{preferences['days']} ngày trong mẫu." for r in coverage]
    lines += [f"- {r['title']} ({r['country']}): store={r['metadata_status']}, BXH={r['chart_status']}." for r in failures]
    return {"target_date": end.isoformat(), "start_date": start.isoformat(), "preferences": preferences,
            "generated_at": datetime.now().isoformat(timespec="seconds"), "items": items, "coverage": coverage,
            "data_issues": failures, "markdown": "\n".join(lines)}


def save_daily_brief():
    payload = build_brief()
    digest = hashlib.sha256(json.dumps(payload["preferences"], sort_keys=True).encode()).hexdigest()
    conn = get_db_connection()
    try:
        conn.execute("""INSERT INTO research_briefs(target_date,preferences_hash,generated_at,payload_json) VALUES(?,?,?,?)
            ON CONFLICT(target_date,preferences_hash) DO UPDATE SET generated_at=excluded.generated_at,payload_json=excluded.payload_json""",
            (payload["target_date"], digest, payload["generated_at"], json.dumps(payload, ensure_ascii=False)))
        conn.commit()
    finally:
        conn.close()
    return payload
