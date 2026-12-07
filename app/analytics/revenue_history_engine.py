"""Revenue & Download Historical Estimation Engine (rank-based power-law model).

Calculates multi-day estimated revenue/download curves and explicitly modelled trends.

IMPORTANT: every revenue / download number here is a MODEL ESTIMATE derived from
chart rank. Only the rank itself comes from real crawl snapshots, and each timeline
point says whether its rank was observed ("snapshot") or filled in.
"""

from datetime import date, timedelta
from typing import Dict, Any, List, Tuple

from app.database.db import get_db_connection
from app.analytics.revenue_estimator import RevenueEstimator
from app.analytics.trend_analyzer import TrendAnalyzer
from app.data_quality import can_estimate


class RevenueHistoryEngine:
    """Calculates N-day scenarios, never measured ARPU or country revenue splits."""

    @staticmethod
    def _load_rows(game_id: str) -> List[Dict[str, Any]]:
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT snapshot_date, rank, player_count, price, platform, country, ranking_type,
                       title, developer, genre, icon_url
                FROM snapshots
                WHERE game_id = ?
                ORDER BY snapshot_date ASC
            """, (game_id,))
            rows = [dict(r) for r in cursor.fetchall()]

        finally:
            conn.close()
        return rows

    @staticmethod
    def get_game_revenue_history(game_id: str, days: int = 30, platform=None, country=None, ranking_type=None, target_date=None) -> Dict[str, Any]:
        """Returns N-day estimated revenue, downloads, ARPU and lifecycle intelligence."""
        latest = TrendAnalyzer()._latest_chart_record(game_id, platform, country, ranking_type, target_date or date.today().isoformat())
        if not latest or not can_estimate(latest):
            note = "Chưa có dữ liệu game." if not latest else "Không ước tính doanh thu/lượt tải từ vị trí tìm kiếm hoặc mẫu hoạt động."
            return {"game_id": game_id, "status": "unavailable", "timeline": [], "metrics_summary": {}, "tier_breakdown": {},
                    "lifecycle": {"phase": "Chưa có ước tính", "description": note},
                    "data_quality": {"actual_snapshot_days": 0, "days_requested": days, "coverage_pct": 0,
                                     "has_reliable_wow": False, "is_model_estimate": True, "note": note}}
        rows = [r for r in RevenueHistoryEngine._load_rows(game_id) if r["snapshot_date"] <= (target_date or date.today().isoformat())]

        latest_record = latest
        title, platform, country = latest["title"], latest["platform"], latest["country"]
        genre, base_rank = latest.get("genre"), latest["rank"]
        player_count, price_str = latest.get("player_count") or 0, latest.get("price") or ""
        icon_url = latest.get("icon_url", "")
        rows = [r for r in rows if all(r[key] == latest[key] for key in ("platform", "country", "ranking_type"))]

        is_pc = "pc" in platform.lower() or "steam" in platform.lower()

        snapshot_map: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            d_str = r.get("snapshot_date")
            if d_str:
                snapshot_map[d_str] = r

        today = date.fromisoformat(target_date) if target_date else date.today()
        window_dates = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
        rank_by_date = RevenueHistoryEngine._fill_rank_series(window_dates, snapshot_map, base_rank)

        timeline: List[Dict[str, Any]] = []
        running_cum_rev = 0
        running_cum_dl = 0

        for cur_date in window_dates:
            cur_date_str = cur_date.isoformat()
            day_rank, data_source = rank_by_date[cur_date_str]
            snap = snapshot_map.get(cur_date_str)

            if is_pc:
                p_cnt = snap.get("player_count", 0) if snap else player_count
                day_est = RevenueEstimator.estimate_steam_revenue(day_rank, p_cnt, snap.get("price", price_str) if snap else price_str)
                d_rev = day_est.get("daily_revenue", 0)
                d_dl = day_est.get("estimated_units_sold_daily", 0)
            else:
                rtype = latest_record["ranking_type"].removeprefix("external_")
                d_rev = RevenueEstimator.estimate_mobile_revenue(day_rank, country=country, ranking_type=rtype, platform=platform).get("daily_revenue", 0)
                d_dl = RevenueEstimator.estimate_mobile_downloads(day_rank, country=country, ranking_type=rtype).get("daily_downloads", 0)

            running_cum_rev += d_rev
            running_cum_dl += d_dl

            timeline.append({
                "date": cur_date_str,
                "display_date": cur_date.strftime("%d/%m"),
                "daily_revenue": d_rev,
                "daily_downloads": d_dl,
                "cumulative_revenue": running_cum_rev,
                "cumulative_downloads": running_cum_dl,
                "rank": day_rank,
                "revenue_per_install": round(d_rev / max(1, d_dl), 2),
                "is_model_estimate": True,
                "is_weekend": cur_date.weekday() in (5, 6),
                # "snapshot"     = rank observed by a crawl that day
                # "interpolated" = gap between two crawls (linear)
                # "carried"      = before first / after last crawl (nearest known rank)
                # "assumed"      = no crawl data at all for this game
                "data_source": data_source,
                "is_estimated": data_source != "snapshot",
            })

        actual_days = sum(1 for d in timeline if d["data_source"] == "snapshot")
        coverage_pct = round(actual_days / max(1, days) * 100, 1)

        # Aggregate summary metrics
        total_rev = sum(d["daily_revenue"] for d in timeline)
        total_dl = sum(d["daily_downloads"] for d in timeline)
        avg_daily_rev = int(total_rev / days)
        avg_daily_dl = int(total_dl / days)
        blended_arpu = round(total_rev / max(1, total_dl), 2)

        # WoW velocity (last 7 days vs previous 7 days)
        last_7 = timeline[-7:]
        prev_7 = timeline[-14:-7] if len(timeline) >= 14 else last_7
        last_7d_rev = sum(d["daily_revenue"] for d in last_7)
        prev_7d_rev = sum(d["daily_revenue"] for d in prev_7)
        wow_growth_pct = round(((last_7d_rev - prev_7d_rev) / max(1, prev_7d_rev)) * 100, 1)

        has_real_wow = (
            len(timeline) >= 14
            and sum(1 for d in last_7 if d["data_source"] == "snapshot") >= 2
            and sum(1 for d in prev_7 if d["data_source"] == "snapshot") >= 2
        )
        lifecycle_phase, lifecycle_desc, badge_color = RevenueHistoryEngine._lifecycle(
            wow_growth_pct, has_real_wow, actual_days, days
        )

        return {
            "game_id": game_id,
            "title": title,
            "platform": platform,
            "genre": genre,
            "country": country,
            "icon_url": icon_url,
            "days_requested": days,
            "timeline": timeline,
            "metrics_summary": {
                "total_revenue": total_rev,
                "total_revenue_formatted": RevenueHistoryEngine._format_currency(total_rev),
                "total_downloads": total_dl,
                "total_downloads_formatted": RevenueHistoryEngine._format_number(total_dl),
                "average_daily_revenue": avg_daily_rev,
                "average_daily_revenue_formatted": RevenueHistoryEngine._format_currency(avg_daily_rev),
                "average_daily_downloads": avg_daily_dl,
                "average_daily_downloads_formatted": RevenueHistoryEngine._format_number(avg_daily_dl),
                "revenue_per_install": blended_arpu,
                "revenue_per_install_formatted": f"${blended_arpu:.2f}",
                "monetization_score": None,
                "wow_growth_pct": wow_growth_pct,
            },
            "data_quality": {
                "actual_snapshot_days": actual_days,
                "days_requested": days,
                "coverage_pct": coverage_pct,
                "has_reliable_wow": has_real_wow,
                "is_model_estimate": True,
                "range_kind": "scenario_bounds",
                "aggregation_basis": "sum_of_daily_model_estimates",
                "note": (
                    "Doanh thu & lượt tải là ƯỚC TÍNH từ mô hình Power-law theo thứ hạng, không phải số liệu thật. "
                    f"{actual_days}/{days} ngày có thứ hạng crawl thật; các ngày còn lại được nội suy tuyến tính "
                    "hoặc giữ nguyên thứ hạng gần nhất. Tỷ số doanh thu/lượt tải không phải ARPU; khoảng kịch bản chưa được kiểm định thống kê."
                ),
            },
            "lifecycle": {
                "phase": lifecycle_phase,
                "description": lifecycle_desc,
                "wow_growth_pct": wow_growth_pct,
                "badge_color": badge_color,
            },
            "tier_breakdown": {},
        }

    @staticmethod
    def _lifecycle(wow: float, reliable: bool, actual_days: int, days: int) -> Tuple[str, str, str]:
        if not reliable:
            return (
                "❔ Chưa Đủ Dữ Liệu (Insufficient Data)",
                f"Chỉ có {actual_days}/{days} ngày có snapshot thật. Cần ít nhất 2 ngày crawl trong mỗi tuần "
                "của 14 ngày gần nhất để đánh giá xu hướng tuần đáng tin cậy.",
                "slate",
            )
        if wow >= 12.0:
            return (
                "🚀 Tăng Trưởng Nóng (Hyper Growth)",
                f"Doanh thu ước tính tuần qua tăng +{wow}%. Lượng người chơi mới gia tăng nhanh, cơ hội tối ưu chuyển đổi nạp lần đầu (FTUE IAP).",
                "emerald",
            )
        if wow >= -4.0:
            return (
                "⚖️ Bão Hòa / Trưởng Thành (Maturity)",
                f"Doanh thu ước tính ổn định (biến động {wow}% WoW). Cần đẩy mạnh chuỗi sự kiện LiveOps định kỳ.",
                "indigo",
            )
        if wow >= -15.0:
            return (
                "📉 Hạ Nhiệt Nhẹ (Early Fatigue)",
                f"Doanh thu ước tính giảm {wow}% WoW. Cần cập nhật nội dung mới, Battle Pass Season mới để tái kích hoạt người chơi cũ.",
                "amber",
            )
        return (
            "⚠️ Thoái Trào Cần Can Thiệp (Decline)",
            f"Doanh thu ước tính sụt mạnh {wow}% so với tuần trước. Cần xem lại phễu D7-D30 retention và chính sách giá.",
            "rose",
        )

    @staticmethod
    def _fill_rank_series(window_dates, snapshot_map, base_rank) -> Dict[str, Tuple[int, str]]:
        """Returns {date_str: (rank, data_source)} for every date in the window.

        Real snapshot ranks are kept as-is. Gaps between two snapshots are linearly
        interpolated; dates outside the observed range carry the nearest known rank.
        No random noise is ever introduced.
        """
        known = sorted(
            (date.fromisoformat(d), int(r.get("rank") or base_rank))
            for d, r in snapshot_map.items()
        )
        result: Dict[str, Tuple[int, str]] = {}
        for cur in window_dates:
            key = cur.isoformat()
            if not known:
                result[key] = (int(base_rank), "assumed")
                continue
            if key in snapshot_map:
                result[key] = (int(snapshot_map[key].get("rank") or base_rank), "snapshot")
                continue
            before = [(d, r) for d, r in known if d < cur]
            after = [(d, r) for d, r in known if d > cur]
            if before and after:
                (d0, r0), (d1, r1) = before[-1], after[0]
                frac = (cur - d0).days / max(1, (d1 - d0).days)
                result[key] = (max(1, round(r0 + (r1 - r0) * frac)), "interpolated")
            elif before:
                result[key] = (before[-1][1], "carried")
            else:
                result[key] = (after[0][1], "carried")
        return result

    @staticmethod
    def _format_currency(val: int) -> str:
        if val >= 1_000_000:
            return f"${val / 1_000_000:.2f}M"
        elif val >= 1_000:
            return f"${val / 1_000:.1f}K"
        return f"${val:,}"

    @staticmethod
    def _format_number(val: int) -> str:
        if val >= 1_000_000:
            return f"{val / 1_000_000:.2f}M"
        elif val >= 1_000:
            return f"{val / 1_000:.1f}K"
        return f"{val:,}"
