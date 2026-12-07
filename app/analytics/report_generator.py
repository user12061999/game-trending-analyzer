"""Report Generator for Daily / Weekly Game Market Analysis and File Exports."""

import io
from typing import Dict, Any, Optional
from datetime import datetime, date, timedelta
import pandas as pd
from app.analytics.trend_analyzer import TrendAnalyzer
from app.database.db import get_db_connection
from app.analytics.market_signals import MarketSignals
from app.data_quality import public_snapshot

class ReportGenerator:
    def __init__(self):
        self.analyzer = TrendAnalyzer()

    def generate_market_report(self, target_date: Optional[str] = None, period: str = "daily") -> Dict[str, Any]:
        """Generates a comprehensive market intelligence report in markdown format."""
        if not target_date:
            target_date = self.analyzer.get_latest_snapshot_date()
        if period not in ("daily", "weekly"):
            raise ValueError("period phải là daily hoặc weekly")
        date.fromisoformat(target_date)
        if period == "weekly":
            return self._weekly_report(target_date)

        overview = self.analyzer.get_market_overview(target_date)
        genre_dist = self.analyzer.get_genre_distribution(target_date=target_date)

        report_title = f"Báo Cáo Xu Hướng Thị Trường Game ({'Hàng Ngày' if period == 'daily' else 'Hàng Tuần'}) - {target_date}"
        
        # Build Markdown Text
        md = []
        md.append(f"# 🎮 {report_title}\n")
        md.append(f"> **Ngày phân tích:** `{target_date}` | **Game duy nhất:** **{overview.get('total_tracked', 0):,}** | **Vị trí BXH chính thức:** {overview['chart_entries']} | **Bản ghi khám phá:** {overview['discovery_entries']}\n")
        md.append("> Phạm vi: mẫu game được theo dõi, không đại diện toàn thị trường. Google Play Search và mẫu SteamSpy không được dùng làm BXH/doanh thu.\n")
        
        # 1. Executive Summary
        md.append("## 📌 1. Tóm Tắt Thị Trường (Executive Summary)")
        pc_count = overview.get('platform_counts', {}).get('pc_steam', 0)
        ios_count = overview.get('platform_counts', {}).get('mobile_appstore', 0)
        android_count = overview.get('platform_counts', {}).get('mobile_googleplay', 0)
        md.append(f"- **Phạm vi dữ liệu:** PC Steam ({pc_count}), iOS App Store ({ios_count}), Android Google Play ({android_count}).")
        
        if overview.get("top_steam_ccu"):
            top_pc = overview["top_steam_ccu"][0]
            md.append(f"- **PC Đỉnh Bảng:** Tựa game **{top_pc.get('title')}** dẫn đầu với hơn **{top_pc.get('player_count', 0):,} CCU** (người chơi cùng lúc).")
            
        if overview.get("rising_games"):
            top_riser = overview["rising_games"][0]
            md.append(f"- **Tăng Trưởng Nổi Bật:** **{top_riser.get('title')}** bứt phá nhảy vọt **+{top_riser.get('rank_change_day', 0)} bậc** trên bảng xếp hạng.\n")

        # 2. Breakouts / Rising Stars
        md.append("## 🚀 2. Hiện Tượng Bùng Nổ (Breakout / Rising Stars)")
        md.append("| Game | Thể Loại | Nền Tảng | Rank Hiện Tại | Biến Động Rank (DoD) |")
        md.append("| :--- | :--- | :--- | :--- | :--- |")
        for g in overview.get("rising_games", [])[:5]:
            delta = f"+{g.get('rank_change_day')}" if g.get('rank_change_day', 0) > 0 else g.get('rank_change_day')
            plat_badge = "🖥️ PC Steam" if "pc" in g.get("platform", "") else "📱 Mobile"
            md.append(f"| **{g.get('title')}** | {g.get('genre', 'N/A')} | {plat_badge} | #{g.get('rank')} | 🟢 **{delta}** |")
        md.append("")

        # 3. Top Steam Games
        md.append("## 🖥️ 3. Top PC Games Sôi Động Nhất (Steam CCU)")
        md.append("| Rank | Tựa Game | Nhà Phát Triển | Thể Loại | Người Chơi (CCU) |")
        md.append("| :--- | :--- | :--- | :--- | :--- |")
        for g in overview.get("top_steam_ccu", []):
            md.append(f"| #{g.get('rank')} | **{g.get('title')}** | {g.get('developer', 'N/A')} | {g.get('genre', 'N/A')} | **{g.get('player_count', 0):,}** |")
        md.append("")

        # 4. Top Mobile Grossing
        md.append("## 📱 4. Top Grossing iOS — US (cùng cửa hàng và thị trường)")
        md.append("| Rank | Tựa Game | Nhà Phát Triển | Quốc Gia | Điểm Đánh Giá |")
        md.append("| :--- | :--- | :--- | :--- | :--- |")
        for g in overview.get("top_mobile_grossing", []):
            md.append(f"| #{g.get('rank')} | **{g.get('title')}** | {g.get('developer', 'N/A')} | {g.get('country', '').upper()} | {g.get('score') if g.get('score') is not None else 'N/A'} |")
        md.append("")

        # 5. Genre Market Share
        md.append("## 📊 5. Tỷ Trọng Thể Loại Trong Mẫu Theo Dõi")
        md.append("| Thể Loại | Số Lượng Game Trong Top |")
        md.append("| :--- | :--- |")
        for item in genre_dist:
            md.append(f"| **{item.get('genre')}** | {item.get('count')} games |")
        md.append("")

        md_content = "\n".join(md)

        # Save to DB
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO market_reports (created_at, period, target_date, title, summary_markdown)
        VALUES (?, ?, ?, ?, ?)
        """, (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), period, target_date, report_title, md_content))
        conn.commit()
        conn.close()

        return {
            "title": report_title,
            "target_date": target_date,
            "period": period,
            "markdown": md_content
        }

    def _weekly_report(self, target_date):
        end = date.fromisoformat(target_date)
        start, previous_start = end - timedelta(days=6), end - timedelta(days=13)
        previous_end = start - timedelta(days=1)
        conn = get_db_connection()
        try:
            rows = [dict(r) for r in conn.execute("""SELECT * FROM snapshots
                WHERE snapshot_date BETWEEN ? AND ? AND rank_source IN ('official_chart','external_chart')
                ORDER BY snapshot_date, id""", (previous_start.isoformat(), target_date)).fetchall()]
        finally:
            conn.close()
        current = [r for r in rows if r["snapshot_date"] >= start.isoformat()]
        previous = [r for r in rows if r["snapshot_date"] < start.isoformat()]

        def last_charts(items):
            charts = {}
            for row in items:
                key = (row["platform"], row["country"], row["ranking_type"])
                day, games = charts.get(key, (None, {}))
                if day != row["snapshot_date"]:
                    games = {}
                games[row["game_id"]] = row
                charts[key] = (row["snapshot_date"], games)
            return charts

        now_charts, old_charts = last_charts(current), last_charts(previous)
        entered, exited = [], []
        for chart in now_charts.keys() & old_charts.keys():
            new_games, old_games = now_charts[chart][1], old_charts[chart][1]
            entered.extend(new_games[g] for g in new_games.keys() - old_games.keys())
            exited.extend(old_games[g] for g in old_games.keys() - new_games.keys())
        trends = MarketSignals.get_genre_trends(today=end)
        breakouts = MarketSignals.get_sustained_breakouts(today=end, window_days=7)
        title = f"Báo Cáo Tuần — {start.isoformat()} → {target_date}"
        current_days = len({r["snapshot_date"] for r in current})
        previous_days = len({r["snapshot_date"] for r in previous})
        coverage_by_chart = []
        for chart in sorted(now_charts.keys() | old_charts.keys()):
            def chart_days(items):
                return len({r["snapshot_date"] for r in items if (r["platform"], r["country"], r["ranking_type"]) == chart})
            coverage_by_chart.append({"platform": chart[0], "country": chart[1], "ranking_type": chart[2],
                                      "current_days": chart_days(current), "previous_days": chart_days(previous)})
        lines = [f"# {title}", "", f"> So với {previous_start.isoformat()} → {previous_end.isoformat()}",
                 f"> Độ phủ: tuần này {current_days}/7 ngày; tuần trước {previous_days}/7 ngày.",
                 "> Chỉ dùng BXH chính thức trong mẫu theo dõi; ngày thiếu dữ liệu không được coi là 0.",
                 "", "## Tổng hợp", f"- Game duy nhất tuần này: {len({r['game_id'] for r in current})}.",
                 f"- Bản ghi BXH: {len(current)} (tuần trước: {len(previous)}).",
                  "", "## Độ phủ từng bảng"]
        lines += [f"- {c['platform']}/{c['country']}/{c['ranking_type']}: tuần này {c['current_days']}/7, tuần trước {c['previous_days']}/7 ngày." for c in coverage_by_chart]
        lines += ["", "## Game tăng trưởng bền vững"]
        lines += [f"- {g['title']} · {g['platform']}/{g['country']}/{g['ranking_type']}: #{g['start_rank']} → #{g['current_rank']} qua {g['observations']} lần quan sát." for g in breakouts[:10]] or ["- Chưa đủ tín hiệu tăng trưởng bền vững."]
        for label, games in (("Vào Top so với kỳ trước", entered), ("Rời Top so với kỳ trước", exited)):
            lines += ["", f"## {label}", "So sánh lần quan sát cuối của từng bảng trong hai kỳ; không đồng nghĩa mới ra mắt hoặc ngừng hoạt động."]
            lines += [f"- {g['title']} · {g['platform']}/{g['country']}/{g['ranking_type']} · ngày {g['snapshot_date']}." for g in sorted(games, key=lambda g: g["title"])[:20]] or ["- Không có thay đổi xác định được trên các bảng có dữ liệu ở cả hai kỳ."]
        lines += ["", "## Thay đổi thể loại trong mẫu"]
        if trends["has_comparison"]:
            lines += [f"- {g['genre']}: {g['share_pct']:.1f}% (chênh {g['delta_pp']:+.1f} điểm phần trăm)." for g in trends["genres"][:10]]
        else:
            lines.append("- Chưa đủ dữ liệu cho cả hai kỳ.")
        sources = sorted({r.get("source_url") for r in current if r.get("source_url")})
        lines += ["", "## Nguồn", *[f"- {url}" for url in sources],
                  "- Doanh thu/lượt tải là kịch bản mô hình khi có hiển thị, không phải số liệu doanh thu thực tế."]
        markdown = "\n".join(lines)
        conn = get_db_connection()
        try:
            conn.execute("INSERT INTO market_reports (created_at, period, target_date, title, summary_markdown) VALUES (?, ?, ?, ?, ?)",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "weekly", target_date, title, markdown))
            conn.commit()
        finally:
            conn.close()
        return {"title": title, "target_date": target_date, "period": "weekly", "markdown": markdown,
                "coverage": {"current_days": current_days, "previous_days": previous_days},
                "coverage_by_chart": coverage_by_chart,
                "entered": entered, "exited": exited, "breakouts": breakouts}

    def export_to_excel(self, target_date: Optional[str] = None) -> bytes:
        """Exports snapshot rankings for the target date to an Excel binary stream."""
        if not target_date:
            target_date = self.analyzer.get_latest_snapshot_date()

        conn = get_db_connection()
        query = "SELECT * FROM snapshots WHERE snapshot_date = ? ORDER BY platform, ranking_type, rank ASC"
        df = pd.read_sql_query(query, conn, params=[target_date])
        conn.close()
        if not df.empty:
            df = pd.DataFrame([public_snapshot(row) for row in df.to_dict("records")])

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            # All data sheet
            df.to_excel(writer, sheet_name="All Rankings", index=False)
            
            # PC sheet
            pc_df = df[df["platform"].str.startswith("pc")]
            if not pc_df.empty:
                pc_df.to_excel(writer, sheet_name="PC Steam", index=False)

            # Mobile sheet
            mobile_df = df[df["platform"].str.startswith("mobile")]
            if not mobile_df.empty:
                mobile_df.to_excel(writer, sheet_name="Mobile Games", index=False)

        output.seek(0)
        return output.getvalue()

    def export_to_csv(self, target_date: Optional[str] = None) -> str:
        """Exports snapshot rankings for the target date as CSV string."""
        if not target_date:
            target_date = self.analyzer.get_latest_snapshot_date()

        conn = get_db_connection()
        query = "SELECT * FROM snapshots WHERE snapshot_date = ? ORDER BY platform, ranking_type, rank ASC"
        df = pd.read_sql_query(query, conn, params=[target_date])
        conn.close()
        if not df.empty:
            df = pd.DataFrame([public_snapshot(row) for row in df.to_dict("records")])
        return df.to_csv(index=False)
