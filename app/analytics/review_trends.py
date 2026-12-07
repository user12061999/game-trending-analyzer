"""Dated review samples, deduplication and adjacent-window comparisons."""

from datetime import date, datetime, timedelta

from app.analytics.review_miner import CHURN_CATEGORIES
from app.database.db import get_db_connection
from app.services.store_client import iso_timestamp


def save_reviews(target, reviews):
    now = datetime.now().isoformat(timespec="seconds")
    added, skipped = 0, 0
    conn = get_db_connection()
    try:
        for review in reviews:
            published = iso_timestamp(review.get("published_at"))
            rating = review.get("rating")
            if (not published or published[:10] > date.today().isoformat() or not review.get("review_id")
                    or not isinstance(rating, int) or not 1 <= rating <= 5 or not review.get("content")
                    or not str(review.get("source_url", "")).startswith(("https://", "http://"))):
                skipped += 1
                continue
            key = (target["game_id"], target["platform"], target["country"], str(review["review_id"]))
            exists = conn.execute("SELECT 1 FROM store_reviews WHERE game_id=? AND platform=? AND country=? AND review_id=?", key).fetchone()
            conn.execute("""INSERT INTO store_reviews (game_id,platform,country,review_id,published_at,rating,
                title,content,version,source_url,first_seen_at,last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(game_id,platform,country,review_id) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
                (*key, published, rating, review.get("title") or "", review["content"], review.get("version"), review["source_url"], now, now))
            # Preserve the first observed text/date for historical reproducibility; re-fetches don't rewrite history.
            added += not exists
        conn.commit()
    finally:
        conn.close()
    return {"added": int(added), "skipped_undated_or_invalid": skipped}


def compare_reviews(game_id, platform, country, days=7, end_date=None, event_date=None):
    end = end_date or date.today()
    if event_date:
        before_start, before_end = event_date - timedelta(days=days), event_date - timedelta(days=1)
        after_start, after_end = event_date, min(end, event_date + timedelta(days=days - 1))
    else:
        after_start, after_end = end - timedelta(days=days - 1), end
        before_start, before_end = after_start - timedelta(days=days), after_start - timedelta(days=1)
    conn = get_db_connection()
    try:
        rows = [dict(r) for r in conn.execute("""SELECT review_id,published_at,rating,title,content,version,source_url
            FROM store_reviews WHERE game_id=? AND platform=? AND country=? AND substr(published_at,1,10) BETWEEN ? AND ?
            ORDER BY published_at DESC""", (game_id, platform, country, before_start.isoformat(), after_end.isoformat()))]
        fetches = [dict(r) for r in conn.execute("""SELECT fetched_at,status,items_count,error FROM review_fetches
            WHERE game_id=? AND platform=? AND country=? ORDER BY id DESC LIMIT 10""", (game_id, platform, country))]
    finally:
        conn.close()

    def summarize(start, finish):
        sample = [r for r in rows if start.isoformat() <= r["published_at"][:10] <= finish.isoformat()]
        negative = [r for r in sample if r["rating"] <= 2]
        categories = []
        for category in CHURN_CATEGORIES:
            hits = [r for r in negative if any(k in (r["title"] + " " + r["content"]).lower() for k in category["keywords"])]
            categories.append({"key": category["key"], "label": category["label"], "mentions": len(hits),
                "share_negative_pct": round(len(hits) / len(negative) * 100, 1) if negative else None,
                "quotes": [{"text": r["content"][:300], "published_at": r["published_at"], "source_url": r["source_url"], "review_id": r["review_id"]} for r in hits[:3]]})
        return {"start": start.isoformat(), "end": finish.isoformat(), "reviews": len(sample), "negative_reviews": len(negative),
                "negative_pct": round(len(negative) / len(sample) * 100, 1) if sample else None,
                "average_rating": round(sum(r["rating"] for r in sample) / len(sample), 2) if sample else None,
                "sample_days": len({r["published_at"][:10] for r in sample}), "categories": categories}
    before, after = summarize(before_start, before_end), summarize(after_start, after_end)
    enough = before["reviews"] >= 5 and after["reviews"] >= 5
    category_comparison = before["negative_reviews"] >= 3 and after["negative_reviews"] >= 3
    differences = [{"key": b["key"], "label": b["label"], "before": b, "after": a,
                    "delta_pp": round(a["share_negative_pct"] - b["share_negative_pct"], 1) if category_comparison else None}
                   for b, a in zip(before["categories"], after["categories"])]
    return {"game_id": game_id, "platform": platform, "country": country, "before": before, "after": after,
            "has_comparison": enough, "has_category_comparison": category_comparison, "categories": differences,
            "negative_delta_pp": round(after["negative_pct"] - before["negative_pct"], 1) if enough else None,
            "recent_fetches": fetches, "is_steam_vote_mapping": platform == "pc_steam",
            "note": "Mẫu review mới nhất thu thập được, không đại diện toàn bộ người chơi. Cần ≥5 review/kỳ để so sánh và ≥3 review tiêu cực/kỳ để so sánh nhóm phàn nàn. Tỷ lệ nhóm lấy review tiêu cực làm mẫu số; một review có thể thuộc nhiều nhóm. Ngày lấy từ store, không dùng ngày crawl. Nội dung lưu ở lần gặp đầu; review đã sửa không ghi đè lịch sử. Steam dùng phiếu khuyên/không khuyên chơi, không phải sao rating. So sánh trước/sau không chứng minh tác động nhân quả."}
