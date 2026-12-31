"""Report Generator for Daily / Weekly Game Market Analysis and File Exports."""

import io
from typing import Dict, Any, Optional
from datetime import datetime, date, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import pandas as pd
from app.analytics.trend_analyzer import TrendAnalyzer
from app.database.db import get_db_connection
from app.database.rank_changes import RANKED_SNAPSHOTS
from app.analytics.market_signals import MarketSignals
from app.data_quality import public_snapshot
from app.services.crawl_coverage import chart_run_status, coverage_history


def _report_source_url(value):
    """Keep public citations without authentication parameters from older imports."""
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            return None
        parsed.port  # Reject malformed ports instead of exporting an unusable citation.
        def public_parameter(key):
            name = "".join(char for char in key.lower() if char.isalnum())
            return (name not in {"key", "auth", "authorization", "sig", "accesskey"}
                    and "apikey" not in name
                    and not name.endswith(("token", "password", "secret", "signature", "credential", "credentials")))

        query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                 if public_parameter(key)]
        return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path, urlencode(query), ""))
    except ValueError:
        return None


def _verified_top_n(day, games, run):
    """An absent game only establishes an exit when the entire chart was observed."""
    if not games:
        return None
    if run is None:
        # Built-in official charts used Top 50 before per-run metadata was recorded.
        if any(g["rank_source"] != "official_chart" or g["platform"] not in ("mobile_appstore", "pc_steam")
               for g in games.values()):
            return None
        top_n = 50
    else:
        top_n = run["top_n"]
        observed = {"ranking_type": run["ranking_type"], "top_n": len(games)}
        if run["snapshot_date"] != day or chart_run_status(observed, run) != "complete" or run["items_count"] != top_n:
            return None
        if run["source_url"] and any(g["source_url"] != run["source_url"] for g in games.values()):
            return None
    if len(games) == top_n and sorted(g["rank"] for g in games.values()) == list(range(1, top_n + 1)):
        return top_n
    return None


class ReportGenerator:
    def __init__(self):
        self.analyzer = TrendAnalyzer()

    def generate_market_report(self, target_date: Optional[str] = None, period: str = "daily",
                               persist: bool = True) -> Dict[str, Any]:
        """Generates a comprehensive market intelligence report in markdown format."""
        if not target_date:
            target_date = self.analyzer.get_latest_snapshot_date()
        if period not in ("daily", "weekly"):
            raise ValueError("period phải là daily hoặc weekly")
        end = date.fromisoformat(target_date)
        if period == "weekly":
            if end < date(1, 1, 14) or end > date.today():
                raise ValueError("Ngày cuối báo cáo tuần phải từ 0001-01-14 và không ở tương lai.")
            return self._weekly_report(target_date, persist=persist)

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
        comparable = overview['chart_coverage']['comparable_entries']
        md.append(f"Có {comparable}/{overview['chart_entries']} vị trí BXH so sánh được với ngày liền trước.\n")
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

        if persist:
            conn = get_db_connection()
            try:
                conn.execute("""INSERT INTO market_reports (created_at, period, target_date, title, summary_markdown)
                    VALUES (?, ?, ?, ?, ?)""",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), period, target_date, report_title, md_content))
                conn.commit()
            finally:
                conn.close()

        return {
            "title": report_title,
            "target_date": target_date,
            "period": period,
            "markdown": md_content
        }

    def _weekly_report(self, target_date, persist=True):
        end = date.fromisoformat(target_date)
        start, previous_start = end - timedelta(days=6), end - timedelta(days=13)
        previous_end = start - timedelta(days=1)
        conn = get_db_connection()
        try:
            conn.execute("BEGIN")
            rows = [dict(r) for r in conn.execute(f"""SELECT * FROM {RANKED_SNAPSHOTS}
                WHERE snapshot_date BETWEEN ? AND ? AND period_type = 'daily'
                  AND rank_source IN ('official_chart','external_chart')
                ORDER BY snapshot_date, id""", (previous_start.isoformat(), target_date)).fetchall()]
            # Include failed attempts with no snapshots, even when a prior crawl left rows behind.
            latest_runs = {}
            for run in conn.execute("""SELECT * FROM chart_runs WHERE snapshot_date BETWEEN ? AND ?
                    ORDER BY snapshot_date, collected_at, id""", (previous_start.isoformat(), target_date)):
                chart = (run["platform"], run["country"], run["ranking_type"])
                latest_runs[chart, run["snapshot_date"] >= start.isoformat()] = run
            audit = coverage_history(days=14, end_date=end, connection=conn)
        finally:
            conn.close()
        current = [r for r in rows if r["snapshot_date"] >= start.isoformat()]
        previous = [r for r in rows if r["snapshot_date"] < start.isoformat()]
        observed_dates = {row["snapshot_date"] for row in rows}
        missing_dates = {
            "current": [(start + timedelta(days=offset)).isoformat() for offset in range(7)
                        if (start + timedelta(days=offset)).isoformat() not in observed_dates],
            "previous": [(previous_start + timedelta(days=offset)).isoformat() for offset in range(7)
                         if (previous_start + timedelta(days=offset)).isoformat() not in observed_dates],
        }
        sources = sorted({url for row in rows if (url := _report_source_url(row.get("source_url")))})
        generated_at = datetime.now().isoformat(timespec="seconds")
        data_note = ("Phạm vi là mẫu game có quan sát BXH chính thức hoặc BXH nhập ngoài, không đại diện toàn thị trường. "
                     "Google Play Search và mẫu hoạt động SteamSpy không được dùng làm BXH trong báo cáo. "
                     "Doanh thu/lượt tải, khi có hiển thị, là kịch bản ước tính từ mô hình, không phải số liệu thực tế.")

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
        trends = MarketSignals.get_genre_trends(today=end)
        breakouts = MarketSignals.get_sustained_breakouts(today=end, window_days=7)
        title = f"Báo Cáo Tuần — {start.isoformat()} → {target_date}"
        current_days = len({r["snapshot_date"] for r in current})
        previous_days = len({r["snapshot_date"] for r in previous})
        coverage_by_chart = []
        for chart in sorted(now_charts.keys() | old_charts.keys()):
            def chart_days(items):
                return len({r["snapshot_date"] for r in items if (r["platform"], r["country"], r["ranking_type"]) == chart})
            new_day, new_games = now_charts.get(chart, (None, {}))
            old_day, old_games = old_charts.get(chart, (None, {}))
            new_n = _verified_top_n(new_day, new_games, latest_runs.get((chart, True)))
            old_n = _verified_top_n(old_day, old_games, latest_runs.get((chart, False)))
            reason = None
            if not new_n or not old_n:
                reason = "chưa xác nhận được bảng đầy đủ ở cả hai kỳ"
            elif new_n != old_n:
                reason = f"phạm vi thay đổi từ Top {old_n} sang Top {new_n}"
            else:
                entered.extend(new_games[g] for g in new_games.keys() - old_games.keys())
                exited.extend(old_games[g] for g in old_games.keys() - new_games.keys())
            coverage_by_chart.append({"platform": chart[0], "country": chart[1], "ranking_type": chart[2],
                                      "current_days": chart_days(current), "previous_days": chart_days(previous),
                                      "current_date": new_day, "previous_date": old_day, "skip_reason": reason})
        lines = [f"# {title}", "", f"> So với {previous_start.isoformat()} → {previous_end.isoformat()}",
                 f"> Có dữ liệu trong {current_days}/7 ngày của tuần này và {previous_days}/7 ngày của tuần trước.",
                 f"> {data_note}",
                 "", "## Tổng hợp", f"- Game duy nhất tuần này: {len({r['game_id'] for r in current})}.",
                 f"- Bản ghi BXH: {len(current)} (tuần trước: {len(previous)}).",
                 "", "## Ngày chưa có quan sát BXH",
                 f"- Tuần này: {', '.join(missing_dates['current']) or 'không có ngày trống'}.",
                 f"- Tuần trước: {', '.join(missing_dates['previous']) or 'không có ngày trống'}.",
                 "- Có quan sát không đồng nghĩa bảng đã đầy đủ. Không tạo thêm điểm cho ngày trống.",
                 "", "## Độ phủ từng bảng"]
        for c in coverage_by_chart:
            note = (f"Bỏ qua so sánh vào/rời Top vì {c['skip_reason']}." if c["skip_reason"]
                    else f"So sánh {c['previous_date']} → {c['current_date']}.")
            lines.append(f"- {c['platform']}/{c['country']}/{c['ranking_type']} · Tuần này {c['current_days']}/7, tuần trước {c['previous_days']}/7 ngày. {note}")
        lines += ["", "## Kiểm tra độ đầy đủ theo cấu hình hiện tại",
                  f"- {audit['ranked_chart_days']['complete']}/{audit['expected_ranked_chart_days']} tổ hợp ngày/BXH được xác nhận đầy đủ trong hai kỳ.",
                  f"- Chưa xác minh: {audit['ranked_chart_days']['unverified']}; thiếu: {audit['ranked_chart_days']['missing']}; "
                  f"lỗi: {audit['ranked_chart_days']['failed']}; chưa đủ: {audit['ranked_chart_days']['partial']}; "
                  f"đổi cấu hình: {audit['ranked_chart_days']['configuration_changed']}.",
                  *[f"- {limitation}" for limitation in audit["limitations"]]]
        lines += ["", "## Game tăng trưởng bền vững"]
        lines += [f"- {g['title']} · {g['platform']}/{g['country']}/{g['ranking_type']}: #{g['start_rank']} → #{g['current_rank']} qua {g['observations']} lần quan sát." for g in breakouts[:10]] or ["- Chưa đủ tín hiệu tăng trưởng bền vững."]
        comparable = any(not c["skip_reason"] for c in coverage_by_chart)
        for label, games in (("Vào Top so với kỳ trước", entered), ("Rời Top so với kỳ trước", exited)):
            lines += ["", f"## {label}", "Chỉ so sánh lần thu thập cuối của từng bảng khi cả hai kỳ đủ cùng số hạng. "
                      "Việc vào hoặc rời Top không cho biết game vừa ra mắt hay đã ngừng hoạt động."]
            if not comparable:
                lines.append("- Chưa đủ dữ liệu để so sánh vào/rời Top.")
            else:
                lines += [f"- {g['title']} · {g['platform']}/{g['country']}/{g['ranking_type']} · ngày {g['snapshot_date']}." for g in sorted(games, key=lambda g: g["title"])[:20]] or ["- Không có thay đổi trên các bảng đủ điều kiện so sánh."]
        lines += ["", "## Thay đổi thể loại trong mẫu"]
        if trends["has_comparison"]:
            lines += [f"- {g['genre']}: {g['share_pct']:.1f}% (chênh {g['delta_pp']:+.1f} điểm phần trăm)." for g in trends["genres"][:10]]
        else:
            lines.append("- Chưa đủ dữ liệu cho cả hai kỳ.")
        lines += ["", "## Nguồn của cả hai kỳ", *[f"- {url}" for url in sources],
                  "- Doanh thu/lượt tải là kịch bản mô hình khi có hiển thị, không phải số liệu doanh thu thực tế."]
        markdown = "\n".join(lines)
        if persist:
            conn = get_db_connection()
            try:
                conn.execute("INSERT INTO market_reports (created_at, period, target_date, title, summary_markdown) VALUES (?, ?, ?, ?, ?)",
                             (generated_at, "weekly", target_date, title, markdown))
                conn.commit()
            finally:
                conn.close()
        return {"title": title, "target_date": target_date, "period": "weekly", "markdown": markdown,
                "window": {"start": start.isoformat(), "end": target_date,
                           "previous_start": previous_start.isoformat(), "previous_end": previous_end.isoformat()},
                "generated_at": generated_at,
                "summary": {"unique_games": len({r["game_id"] for r in current}),
                            "current_records": len(current), "previous_records": len(previous)},
                "coverage": {"current_days": current_days, "previous_days": previous_days},
                "coverage_audit": audit, "missing_dates": missing_dates, "sources": sources,
                "genre_trends": trends, "data_note": data_note,
                "coverage_by_chart": coverage_by_chart,
                "entered": entered, "exited": exited, "breakouts": breakouts}

    def export_to_excel(self, target_date: Optional[str] = None) -> bytes:
        """Exports snapshot rankings for the target date to an Excel binary stream."""
        if not target_date:
            target_date = self.analyzer.get_latest_snapshot_date()

        conn = get_db_connection()
        query = f"SELECT * FROM {RANKED_SNAPSHOTS} WHERE snapshot_date = ? ORDER BY platform, ranking_type, rank ASC"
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
        query = f"SELECT * FROM {RANKED_SNAPSHOTS} WHERE snapshot_date = ? ORDER BY platform, ranking_type, rank ASC"
        df = pd.read_sql_query(query, conn, params=[target_date])
        conn.close()
        if not df.empty:
            df = pd.DataFrame([public_snapshot(row) for row in df.to_dict("records")])
        return df.to_csv(index=False)
