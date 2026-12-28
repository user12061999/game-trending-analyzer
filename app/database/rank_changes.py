"""Calendar deltas computed from observations, including legacy data and late CSV imports."""


def chart_usable_sql(alias):
    """SQL for a trusted table alias. A recorded failure/partial run overrides saved rows.

    Before chart_runs existed, two observed ranks can establish movement. They cannot
    establish that a missing game left the chart.
    """
    return f"""COALESCE((
        SELECT cr.status = 'success' AND cr.is_complete = 1 FROM chart_runs cr
        WHERE cr.platform = {alias}.platform AND cr.country = {alias}.country
          AND cr.ranking_type = {alias}.ranking_type AND cr.snapshot_date = {alias}.snapshot_date
        ORDER BY cr.collected_at DESC, cr.id DESC LIMIT 1
    ), 1)"""


# Keep the raw snapshot table intact. In older databases rank_change_day meant
# "since the previous crawl", which may be several days earlier. Find the prior
# date of the chart first so a game that left and re-entered isn't compared across
# its absence. Use the unique snapshot key for both rank lookups.
RANKED_SNAPSHOTS = f"""(
    SELECT s.id, s.snapshot_date, s.snapshot_time, s.period_type, s.week_number,
           s.platform, s.country, s.ranking_type, s.rank, s.game_id, s.title, s.developer,
           s.genre, s.score, s.price, s.player_count, s.estimated_downloads, s.icon_url, s.store_url,
           CASE WHEN p.snapshot_date = date(s.snapshot_date, '-1 day') THEN p.rank - s.rank END AS rank_change_day,
           w.rank - s.rank AS rank_change_week,
           CASE WHEN s.is_new_entry = 1 AND {chart_usable_sql('s')} AND NOT EXISTS (
               SELECT 1 FROM snapshots earlier WHERE earlier.game_id = s.game_id
                 AND earlier.platform = s.platform AND earlier.country = s.country
                 AND earlier.ranking_type = s.ranking_type AND earlier.period_type = s.period_type
                 AND earlier.rank_source = s.rank_source AND earlier.snapshot_date < s.snapshot_date
           ) THEN 1 ELSE 0 END AS is_new_entry,
           s.rank_source, s.score_source, s.installs_source, s.source_url, s.source_country, s.source_query,
           p.snapshot_date AS previous_snapshot_date, p.rank - s.rank AS rank_change_previous
    FROM snapshots s
    LEFT JOIN snapshots p ON p.platform = s.platform AND p.country = s.country
        AND p.ranking_type = s.ranking_type AND p.game_id = s.game_id
        AND p.period_type = s.period_type AND p.rank_source = s.rank_source
        AND p.snapshot_date = (
            SELECT MAX(h.snapshot_date) FROM snapshots h
            WHERE h.platform = s.platform AND h.country = s.country AND h.ranking_type = s.ranking_type
              AND h.period_type = s.period_type AND h.rank_source = s.rank_source
              AND h.snapshot_date < s.snapshot_date
        )
        AND {chart_usable_sql('s')} AND {chart_usable_sql('p')}
    LEFT JOIN snapshots w ON w.platform = s.platform AND w.country = s.country
        AND w.ranking_type = s.ranking_type AND w.game_id = s.game_id
        AND w.period_type = s.period_type AND w.rank_source = s.rank_source
        AND w.snapshot_date = date(s.snapshot_date, '-7 days')
        AND {chart_usable_sql('s')} AND {chart_usable_sql('w')}
)"""
