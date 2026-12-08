"""Explicit DeepSeek research topics with source-scoped context and caching."""

import hashlib
import json
from datetime import datetime
from typing import Any, Dict, Optional

from app.analytics import llm_client
from app.database.db import get_db_connection

TOPICS = {
    "market_position": ("Vị thế thị trường & đối thủ", "Đánh giá vị thế trong bảng đã chọn, tín hiệu thay đổi và câu hỏi cần kiểm chứng với đối thủ."),
    "monetization": ("Mô hình kiếm tiền", "Phân tích giả thuyết về mô hình kiếm tiền và dữ liệu cần thu thập trước khi quyết định."),
    "player_pain_points": ("Điểm đau người chơi từ review", "Tổng hợp các chủ đề review thật đã lưu, phân biệt vấn đề lặp lại với ý kiến đơn lẻ."),
    "aso": ("ASO & thông điệp listing", "Đề xuất câu hỏi nghiên cứu ASO và thông điệp thử nghiệm, không khẳng định hiệu quả nếu chưa có A/B test."),
    "liveops": ("LiveOps & cơ hội cập nhật", "Đọc các thay đổi và mốc sự kiện đã quan sát để đề xuất giả thuyết LiveOps cần kiểm chứng."),
    "product_actions": ("Ưu tiên hành động sản phẩm", "Chuyển bằng chứng hiện có thành tối đa 5 hành động ưu tiên, nêu rõ dữ liệu còn thiếu."),
}
REQUIRED_RESULT_KEYS = ("summary", "findings", "actions", "data_gaps", "confidence")


def topic_catalog():
    return [{"id": key, "label": value[0]} for key, value in TOPICS.items()]


def _safe(value: Any):
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _rows(query: str, params: tuple) -> list[dict[str, Any]]:
    conn = get_db_connection()
    try:
        return [_safe(dict(row)) for row in conn.execute(query, params)]
    finally:
        conn.close()


def build_context(game_data: Dict[str, Any]) -> Dict[str, Any]:
    fields = (
        "game_id", "title", "developer", "genre", "platform", "country", "ranking_type", "rank",
        "snapshot_date", "rank_source", "source_url", "score", "score_source", "price",
        "estimated_revenue_monthly_formatted", "estimated_downloads_formatted", "data_quality",
    )
    context = {key: _safe(game_data.get(key)) for key in fields if game_data.get(key) is not None}
    game_id, platform, country = (str(game_data.get(key) or "") for key in ("game_id", "platform", "country"))
    context["recent_reviews"] = _rows("""SELECT published_at,rating,title,content,version,source_url
        FROM store_reviews WHERE game_id=? AND platform=? AND country=? ORDER BY published_at DESC LIMIT 80""",
        (game_id, platform, country)) if game_id else []
    context["observed_events"] = _rows("""SELECT event_date,event_type,title,source_url,notes FROM game_events
        WHERE game_id=? AND (platform IS NULL OR platform=? OR platform='')
        AND (country IS NULL OR country=? OR country='') ORDER BY event_date DESC LIMIT 30""",
        (game_id, platform, country)) if game_id else []
    return context


def _normalise(value: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(value, dict) or not value.get("summary"):
        return None
    result = {key: value.get(key) for key in REQUIRED_RESULT_KEYS}
    result["summary"] = str(result["summary"])[:4000]
    for key, limit in (("findings", 8), ("actions", 8), ("data_gaps", 8)):
        values = result[key] if isinstance(result[key], list) else [result[key]]
        result[key] = [str(item)[:1200] for item in values if item is not None][:limit]
    result["confidence"] = str(result["confidence"] or "Chưa đủ dữ liệu")[:200]
    return result


def analyze(game_data: Dict[str, Any], topic: str, force_refresh: bool = False) -> Dict[str, Any]:
    if topic not in TOPICS:
        raise ValueError("Chủ đề DeepSeek không hợp lệ")
    settings = llm_client.deepseek_settings()
    if not settings["has_key"]:
        return {"status": "not_configured", "topic": topic, "message": "Chưa cấu hình DeepSeek API Key."}
    context = build_context(game_data)
    raw_key = json.dumps({"topic": topic, "model": settings["model"], "context": context}, sort_keys=True, ensure_ascii=False)
    cache_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    conn = get_db_connection()
    try:
        if not force_refresh:
            row = conn.execute("SELECT * FROM deepseek_analysis_cache WHERE cache_key=?", (cache_key,)).fetchone()
            if row:
                return {"status": "success", "source": "deepseek", "model": row["model"], "topic": topic,
                        "cache_hit": True, "created_at": row["created_at"], "analysis": json.loads(row["response_json"]),
                        "context_note": "Kết quả lấy từ cache; chưa gọi API lại."}
    finally:
        conn.close()
    label, instruction = TOPICS[topic]
    prompt = f"""Bạn là nhà phân tích game. Chủ đề người dùng chọn: {label}.
Mục tiêu: {instruction}
Chỉ dùng dữ liệu quan sát trong JSON bên dưới. Không bịa rank, doanh thu, rating,
phần trăm, nguồn hoặc gameplay không có trong dữ liệu. Mọi suy luận là giả thuyết.
Nếu thiếu dữ liệu, nói rõ thiếu gì.
Trả về JSON thuần với đúng các trường: summary, findings, actions, data_gaps, confidence.
DATA:
{json.dumps(context, ensure_ascii=False, indent=2)}"""
    result = _normalise(llm_client.generate_deepseek_json(prompt, model=settings["model"]) or {})
    if result is None:
        return {"status": "failed", "source": "deepseek", "topic": topic,
                "message": "DeepSeek không trả về JSON hợp lệ; chưa lưu cache."}
    created_at = datetime.now().isoformat(timespec="seconds")
    conn = get_db_connection()
    try:
        conn.execute("""INSERT OR REPLACE INTO deepseek_analysis_cache
            (cache_key,game_id,platform,country,ranking_type,topic,model,created_at,response_json)
            VALUES (?,?,?,?,?,?,?,?,?)""", (cache_key, game_data.get("game_id", ""), game_data.get("platform", ""),
              game_data.get("country", ""), game_data.get("ranking_type", ""), topic, settings["model"],
              created_at, json.dumps(result, ensure_ascii=False)))
        conn.commit()
    finally:
        conn.close()
    return {"status": "success", "source": "deepseek", "model": settings["model"], "topic": topic,
            "cache_hit": False, "created_at": created_at, "analysis": result,
            "context_note": "Phân tích theo yêu cầu; chỉ gửi dữ liệu đã có trong hệ thống."}
