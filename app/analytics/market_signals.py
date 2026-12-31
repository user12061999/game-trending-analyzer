"""Market signals built only from real crawl data: data health, sustained breakouts, genre trends."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from app.database.db import get_db_connection
from app.database.rank_changes import chart_usable_sql
from app.services.crawl_coverage import SAMPLE_TYPES, coverage_history, expected_sources, source_coverage
from app.data_quality import OFFICIAL_RANK_SQL, infer_rank_source

STALE_AFTER_HOURS = 36
# A source that is still configured can remain stale for longer than a week.
RETIRED_AFTER_DAYS = 7


def _source_health(conn, now):
    """Report every configured source and keep recent retired sources as context."""
    def chart_key(row):
        return row["platform"], row["country"], row["ranking_type"]

    def source_key(row):
        return (*chart_key(row), row.get("source_name") or "crawler")

    expected = {source_key(source): source for source in expected_sources()}
    by_chart = {chart_key(source): source for source in expected.values()}
    runs = [dict(row) for row in conn.execute("""
        SELECT * FROM chart_runs WHERE snapshot_date<=? AND datetime(collected_at)<=datetime(?)
        ORDER BY datetime(collected_at),id
    """, (now.date().isoformat(), now.isoformat()))]
    logs = [dict(row) for row in conn.execute("""
        SELECT *,date(crawled_at) AS snapshot_date FROM crawl_history
        WHERE datetime(crawled_at)<=datetime(?) ORDER BY datetime(crawled_at),id
    """, (now.isoformat(),))]
    snapshot_days = [dict(row) for row in conn.execute("""
        SELECT platform,country,ranking_type,MAX(snapshot_date) AS snapshot_date
        FROM snapshots WHERE period_type='daily' AND snapshot_date<=?
          AND datetime(snapshot_time)<=datetime(?) GROUP BY platform,country,ranking_type
    """, (now.date().isoformat(), now.isoformat()))]
    observed_any = bool(runs or logs or snapshot_days)
    if not observed_any:
        observed_any = conn.execute("""SELECT 1 FROM snapshots WHERE snapshot_date<=?
            AND datetime(snapshot_time)<=datetime(?) LIMIT 1""",
            (now.date().isoformat(), now.isoformat())).fetchone() is not None
    events = defaultdict(list)
    manifested_days = {(source_key(run), run["snapshot_date"]) for run in runs}
    manifest_providers = defaultdict(set)
    for run in runs:
        manifest_providers[(chart_key(run), run["snapshot_date"])].add(run["source_name"])
        events[source_key(run)].append((run["collected_at"], "run", run))
    failures = defaultdict(int)
    for log in logs:
        spec = by_chart.get(chart_key(log), {})
        log["source_name"] = spec.get("source_name", "crawler")
        key = source_key(log)
        if log["status"] != "success" and datetime.fromisoformat(log["crawled_at"]) >= now - timedelta(days=7):
            failures[key] += 1
        # A transport success cannot overwrite a manifest with missing ranks.
        if log["status"] != "success" or (key, log["snapshot_date"]) not in manifested_days:
            events[key].append((log["crawled_at"], "log", log))

    observations_cache = {}

    def observations(key, day):
        cache_key = key[:3], day
        if cache_key not in observations_cache:
            observations_cache[cache_key] = [dict(row) for row in conn.execute("""
                SELECT rank,game_id,rank_source,source_url,snapshot_time FROM snapshots
                WHERE platform=? AND country=? AND ranking_type=? AND snapshot_date=?
                  AND period_type='daily' AND datetime(snapshot_time)<=datetime(?)
            """, (*key[:3], day, now.isoformat()))]
        return observations_cache[cache_key]

    for snapshot in snapshot_days:
        spec = by_chart.get(chart_key(snapshot), {})
        snapshot["source_name"] = spec.get("source_name", "crawler")
        key = source_key(snapshot)
        providers = manifest_providers.get((chart_key(snapshot), snapshot["snapshot_date"]), set())
        if providers and key[3] not in providers:
            continue  # A manual import does not establish a configured feed run.
        newest_day = max((event[2]["snapshot_date"] for event in events[key]), default="")
        if snapshot["snapshot_date"] > newest_day:
            observed = observations(key, snapshot["snapshot_date"])
            snapshot["observed_at"] = max(row["snapshot_time"] for row in observed)
            events[key].append((snapshot["observed_at"], "snapshot", snapshot))

    sources = []
    for key in sorted(set(expected) | set(events)):
        configured = key in expected
        history = sorted(events[key], key=lambda event: (datetime.fromisoformat(event[0]), event[2].get("id", 0)))
        platform, country, kind, provider = key
        observed_top_n = next((event[2]["top_n"] for event in reversed(history) if event[2].get("top_n")),
                              30 if kind.startswith("search_") else 50)
        spec = expected.get(key) or {"platform": platform, "country": country, "ranking_type": kind,
                                    "source_name": provider, "top_n": observed_top_n}
        rank_source = "external_chart" if kind.startswith("external_") else infer_rank_source(platform, kind)
        is_sample = kind in SAMPLE_TYPES or rank_source in ("search_results", "activity_sample")
        last_success, last_data_date, state = None, None, None
        for attempted_at, event_kind, row in history:
            observed = observations(key, row["snapshot_date"])
            result = source_coverage(spec, row if event_kind == "run" else None, observed,
                                     legacy_log=row if event_kind == "log" else None)
            # Older discovery samples have no promise of every rank from 1 to N.
            if event_kind != "run" and is_sample and (observed or (row.get("status") == "success" and row.get("items_count", 0) > 0)):
                if row.get("status") != "failed":
                    result = {**result, "status": "complete", "reason": "legacy_sample_observed"}
            if result["status"] == "complete":
                last_success, last_data_date = attempted_at, row["snapshot_date"]
            state = (attempted_at, row, result)
        if state is None:
            sources.append({**spec, "rank_source": rank_source, "source_kind": "sample" if is_sample else "ranked_chart",
                            "configured": configured, "status": "missing", "last_success": None, "last_attempt": None,
                            "hours_since_success": None, "last_items_count": 0, "last_error": "Nguồn chưa có lần thu thập được ghi nhận",
                            "coverage_reason": "never_attempted", "last_data_date": None, "failures_7d": 0})
            continue
        attempted_at, row, result = state
        if not configured and datetime.fromisoformat(attempted_at) < now - timedelta(days=RETIRED_AFTER_DAYS):
            continue
        age = (now - datetime.fromisoformat(last_success)).total_seconds() / 3600 if last_success else None
        coverage_state, reason = result["status"], result.get("reason")
        error = result.get("error") or row.get("error_message")
        if coverage_state == "failed":
            status = "failing"
        elif reason in ("unverified_completeness", "legacy_log_without_snapshot"):
            status, error = "unverified", "Có dữ liệu/lần thu thập cũ nhưng chưa có bằng chứng độ đầy đủ của bảng"
        elif coverage_state == "missing":
            status = "missing"
            error = error or ("Cần thu thập lại theo cấu hình mới" if reason == "configuration_changed" else "Chưa có dữ liệu khớp nguồn được cấu hình")
        elif coverage_state == "partial":
            status, error = "partial", error or f"Dữ liệu không khớp manifest Top {spec['top_n']}"
        else:
            old_day = last_data_date and (now.date() - date.fromisoformat(last_data_date)).days > 1
            status = "stale" if age is None or age > STALE_AFTER_HOURS or old_day else "ok"
        sources.append({**spec, "rank_source": rank_source, "source_kind": "sample" if is_sample else "ranked_chart",
                        "configured": configured, "status": status, "last_success": last_success, "last_attempt": attempted_at,
                        "hours_since_success": round(age, 1) if age is not None else None,
                        "last_items_count": row.get("items_count", result.get("items_count", 0)), "last_error": error,
                        "observed_items_count": result.get("observed_items_count", 0),
                        "recorded_items_count": result.get("recorded_items_count"),
                        "last_data_date": last_data_date, "coverage_reason": reason, "failures_7d": failures[key]})
    return sources, observed_any


class MarketSignals:
    # ------------------------------------------------------------------ data health
    @staticmethod
    def get_data_health(now: Optional[datetime] = None) -> Dict[str, Any]:
        """Configured source freshness plus audited daily coverage and legacy gaps."""
        now = now or datetime.now()
        conn = get_db_connection()
        try:
            conn.execute("BEGIN")
            sources, observed_any = _source_health(conn, now)
            audit = coverage_history(days=30, end_date=now.date(), connection=conn, now=now)
        finally:
            conn.close()
        coverage = audit["daily"]
        configured = [source for source in sources if source["configured"]]
        counts = defaultdict(int)
        for source in configured:
            counts[source["status"]] += 1
        if not observed_any:
            overall = "no_data"
        elif configured and counts["ok"] == len(configured):
            overall = "healthy"
        else:
            overall = "degraded" if counts["ok"] else "down"
        expected_charts = audit["expected_charts"]
        return {
            "overall_status": overall,
            "sources_ok": counts["ok"],
            "sources_stale": counts["stale"],
            "sources_failing": counts["failing"],
            "sources_partial": counts["partial"],
            "sources_missing": counts["missing"],
            "sources_unverified": counts["unverified"],
            "expected_sources": len(configured),
            "expected_charts": expected_charts,
            "expected_samples": audit["expected_samples"],
            "days_with_complete_charts_30d": sum(expected_charts > 0 and row["complete_charts"] == expected_charts for row in coverage),
            "days_with_data_30d": sum(row["records"] > 0 for row in coverage),
            "missing_days_30d": [row["date"] for row in coverage if row["records"] == 0],
            "daily_coverage": coverage,
            "coverage_audit": audit,
            "sources": sources,
            "generated_at": now.isoformat(timespec="seconds"),
        }

    # ------------------------------------------------------------ sustained breakouts
    @staticmethod
    def get_sustained_breakouts(
        window_days: int = 7,
        min_observations: int = 3,
        min_net_gain: int = 5,
        min_consistency: float = 0.6,
        platform: Optional[str] = None,
        country: Optional[str] = None,
        limit: int = 20,
        today: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """Games that climbed steadily over several snapshots, not just one lucky jump.

        The final observation must fall on the selected date.
        consistency = share of observed steps that were not drops.
        momentum score = net rank gain x consistency, penalised when one jump
        accounts for most of the gain.
        """
        today = today or date.today()
        start = (today - timedelta(days=window_days - 1)).isoformat()
        conditions = ["snapshot_date >= ?", "snapshot_date <= ?", "period_type = 'daily'", OFFICIAL_RANK_SQL]
        params: List[Any] = [start, today.isoformat()]
        if platform and platform != "all":
            if platform in ("pc", "mobile"):
                conditions.append("platform LIKE ?")
                params.append(f"{platform}%")
            else:
                conditions.append("platform = ?")
                params.append(platform)
        if country and country != "all":
            conditions.append("country = ?")
            params.append(country.lower())

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"""
                SELECT snapshot_date, platform, country, ranking_type, game_id, rank,
                       title, developer, genre, icon_url, store_url
                FROM snapshots AS s
                WHERE {' AND '.join(conditions)} AND {chart_usable_sql("s")}
                ORDER BY snapshot_date ASC
            """, params)
            rows = [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

        series: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            series[(r["platform"], r["country"], r["ranking_type"], r["game_id"])].append(r)

        results = []
        for (plat, ctry, rtype, gid), pts in series.items():
            if len(pts) < min_observations or pts[-1]["snapshot_date"] != today.isoformat():
                continue
            ranks = [p["rank"] for p in pts]
            steps = [ranks[i - 1] - ranks[i] for i in range(1, len(ranks))]  # + = climbed
            net_gain = ranks[0] - ranks[-1]
            if net_gain < min_net_gain:
                continue
            consistency = sum(1 for s in steps if s >= 0) / len(steps)
            if consistency < min_consistency:
                continue
            biggest_jump = max(steps)
            jump_share = biggest_jump / net_gain if net_gain else 1
            spike_penalty = 0.5 if jump_share > 0.8 and len(steps) > 1 else 1.0
            score = round(net_gain * consistency * spike_penalty, 1)
            latest = pts[-1]
            results.append({
                "game_id": gid,
                "title": latest["title"],
                "developer": latest["developer"],
                "genre": latest["genre"],
                "icon_url": latest["icon_url"],
                "store_url": latest["store_url"],
                "platform": plat,
                "country": ctry,
                "ranking_type": rtype,
                "start_rank": ranks[0],
                "current_rank": ranks[-1],
                "net_gain": net_gain,
                "observations": len(pts),
                "first_date": pts[0]["snapshot_date"],
                "last_date": latest["snapshot_date"],
                "consistency_pct": round(consistency * 100, 1),
                "biggest_single_jump": biggest_jump,
                "is_single_spike": spike_penalty < 1.0,
                "momentum_score": score,
                "rank_series": [{"date": p["snapshot_date"], "rank": p["rank"]} for p in pts],
            })

        results.sort(key=lambda x: (-x["momentum_score"], x["current_rank"]))
        return results[:limit]

    # ----------------------------------------------------------------- genre trends
    @staticmethod
    def _week_window(end: date) -> tuple:
        return (end - timedelta(days=6)).isoformat(), end.isoformat()

    @staticmethod
    def get_genre_trends(
        platform: Optional[str] = None,
        country: Optional[str] = None,
        top_n_rank: int = 50,
        today: Optional[date] = None,
        limit: int = 15,
    ) -> Dict[str, Any]:
        """Week-over-week change in each genre's weighted share of the charts.

        Each chart entry contributes weight 1/sqrt(rank), so a #1 game counts more
        than a #50 game. Shares are averaged per snapshot day so weeks with more
        crawl days are not over-counted.
        """
        today = today or date.today()
        this_start, this_end = MarketSignals._week_window(today)
        prev_start, prev_end = MarketSignals._week_window(today - timedelta(days=7))

        conditions = ["snapshot_date >= ?", "snapshot_date <= ?", "rank <= ?", OFFICIAL_RANK_SQL,
                      "period_type = 'daily'", "genre IS NOT NULL", "genre != ''"]
        params: List[Any] = [prev_start, this_end, top_n_rank]
        if platform and platform != "all":
            if platform in ("pc", "mobile"):
                conditions.append("platform LIKE ?")
                params.append(f"{platform}%")
            else:
                conditions.append("platform = ?")
                params.append(platform)
        if country and country != "all":
            conditions.append("country = ?")
            params.append(country.lower())

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"""
                SELECT snapshot_date, genre, rank, title FROM snapshots AS s
                WHERE {' AND '.join(conditions)} AND {chart_usable_sql("s")}
            """, params)
            rows = [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

        def shares(start: str, end: str):
            per_day: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
            titles: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
            for r in rows:
                if start <= r["snapshot_date"] <= end:
                    g = MarketSignals._normalize_genre(r["genre"])
                    w = 1.0 / (max(1, r["rank"]) ** 0.5)
                    per_day[r["snapshot_date"]][g] += w
                    titles[g][r["title"]] += w
            if not per_day:
                return {}, 0, titles
            acc: Dict[str, float] = defaultdict(float)
            for day_weights in per_day.values():
                total = sum(day_weights.values()) or 1
                for g, w in day_weights.items():
                    acc[g] += w / total
            n_days = len(per_day)
            return {g: v / n_days * 100 for g, v in acc.items()}, n_days, titles

        this_share, this_days, this_titles = shares(this_start, this_end)
        prev_share, prev_days, _ = shares(prev_start, prev_end)

        has_comparison = this_days > 0 and prev_days > 0
        genres = set(this_share) | set(prev_share)
        trends = []
        for g in genres:
            cur_s = round(this_share.get(g, 0.0), 2)
            prev_s = round(prev_share.get(g, 0.0), 2)
            delta = round(cur_s - prev_s, 2) if has_comparison else None
            direction = "unknown"
            if delta is not None:
                direction = "up" if delta > 0.5 else "down" if delta < -0.5 else "flat"
            top_titles = sorted(this_titles.get(g, {}).items(), key=lambda kv: -kv[1])[:3]
            trends.append({
                "genre": g,
                "share_pct": cur_s,
                "prev_share_pct": prev_s,
                "delta_pp": delta,
                "direction": direction,
                "top_titles": [t for t, _ in top_titles],
            })
        trends.sort(key=lambda t: -t["share_pct"])

        return {
            "this_week": {"start": this_start, "end": this_end, "snapshot_days": this_days},
            "prev_week": {"start": prev_start, "end": prev_end, "snapshot_days": prev_days},
            "has_comparison": has_comparison,
            "genres": trends[:limit],
            "rising": sorted([t for t in trends if t["direction"] == "up"], key=lambda t: -t["delta_pp"])[:5],
            "falling": sorted([t for t in trends if t["direction"] == "down"], key=lambda t: t["delta_pp"])[:5],
        }

    @staticmethod
    def _normalize_genre(genre: str) -> str:
        """Takes the first genre of comma / slash separated lists ("Action, RPG" -> "Action")."""
        g = (genre or "").strip()
        for sep in (",", "/", "|", ";"):
            if sep in g:
                g = g.split(sep)[0].strip()
        return g or "Unknown"
