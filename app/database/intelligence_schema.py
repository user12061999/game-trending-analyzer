"""Additive schema for watch monitoring and reproducible research."""


def init_intelligence_schema(conn):
    from app.services.gameplay_scans import init_scan_cache
    init_scan_cache(conn)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS auto_research (
            id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
            day TEXT DEFAULT '', used INTEGER DEFAULT 0, state TEXT DEFAULT 'idle',
            run_id TEXT DEFAULT '', updated REAL DEFAULT 0, title TEXT DEFAULT '',
            total INTEGER DEFAULT 0, done INTEGER DEFAULT 0, found INTEGER DEFAULT 0,
            errors INTEGER DEFAULT 0, attempted TEXT DEFAULT '[]'
        );
        INSERT OR IGNORE INTO auto_research(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS game_research_notes (
            id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, platform TEXT NOT NULL,
            country TEXT NOT NULL, observed_on TEXT NOT NULL, topic TEXT NOT NULL,
            focus TEXT NOT NULL, observation TEXT NOT NULL, source_url TEXT NOT NULL,
            hypothesis TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_game_research_notes
            ON game_research_notes(game_id, platform, country, observed_on DESC, id DESC);
        CREATE TABLE IF NOT EXISTS prototype_ideas (
            id INTEGER PRIMARY KEY, target_date TEXT NOT NULL, country TEXT NOT NULL,
            signal TEXT NOT NULL, curated_only INTEGER NOT NULL, mechanic TEXT NOT NULL,
            snapshot_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(target_date, country, signal, curated_only, mechanic)
        );
        CREATE TABLE IF NOT EXISTS prototype_events (
            idea_id INTEGER NOT NULL REFERENCES prototype_ideas(id), version INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('prototype', 'playtest', 'continue', 'stop')),
            detail_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(idea_id, version)
        );
        CREATE TABLE IF NOT EXISTS prototype_actuals (
            idea_id INTEGER NOT NULL, plan_version INTEGER NOT NULL, revision INTEGER NOT NULL,
            day_hundredths INTEGER CHECK(day_hundredths >= 0), usd_cents INTEGER CHECK(usd_cents >= 0),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(idea_id, plan_version, revision),
            FOREIGN KEY(idea_id, plan_version) REFERENCES prototype_events(idea_id, version)
        );
        CREATE TABLE IF NOT EXISTS watch_targets (
            id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, title TEXT NOT NULL,
            platform TEXT NOT NULL, country TEXT NOT NULL, ranking_type TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            track_updates INTEGER NOT NULL DEFAULT 1, track_price INTEGER NOT NULL DEFAULT 1,
            track_rating INTEGER NOT NULL DEFAULT 1, track_rank INTEGER NOT NULL DEFAULT 1,
            rank_threshold INTEGER NOT NULL DEFAULT 10, created_at TEXT NOT NULL,
            UNIQUE(game_id, platform, country, ranking_type)
        );
        CREATE TABLE IF NOT EXISTS watch_observations (
            id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL, observed_at TEXT NOT NULL,
            title TEXT, version TEXT, price_amount REAL, currency TEXT, rating REAL,
            rating_count INTEGER, release_date TEXT, source_url TEXT,
            metadata_status TEXT NOT NULL, error TEXT,
            rank INTEGER, chart_status TEXT NOT NULL, chart_date TEXT, top_n INTEGER,
            chart_source_url TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_watch_observations ON watch_observations(target_id, id);
        CREATE TABLE IF NOT EXISTS watch_changes (
            id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL, game_id TEXT NOT NULL,
            title TEXT NOT NULL, platform TEXT NOT NULL, country TEXT NOT NULL,
            kind TEXT NOT NULL, observed_at TEXT NOT NULL, before_value TEXT, after_value TEXT,
            summary TEXT NOT NULL, source_url TEXT NOT NULL, dedup_key TEXT NOT NULL UNIQUE,
            acknowledged INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_watch_changes_time ON watch_changes(observed_at, game_id);
        CREATE TABLE IF NOT EXISTS chart_runs (
            id INTEGER PRIMARY KEY, platform TEXT NOT NULL, country TEXT NOT NULL,
            ranking_type TEXT NOT NULL, snapshot_date TEXT NOT NULL, collected_at TEXT NOT NULL,
            rank_source TEXT NOT NULL, source_name TEXT NOT NULL, source_url TEXT NOT NULL,
            top_n INTEGER NOT NULL, items_count INTEGER NOT NULL, is_complete INTEGER NOT NULL,
            status TEXT NOT NULL, content_hash TEXT,
            UNIQUE(platform, country, ranking_type, snapshot_date, source_name)
        );
        CREATE INDEX IF NOT EXISTS idx_chart_runs_chart ON chart_runs(platform,country,ranking_type,snapshot_date);
        CREATE TABLE IF NOT EXISTS chart_imports (
            id INTEGER PRIMARY KEY, imported_at TEXT NOT NULL, content_hash TEXT NOT NULL UNIQUE,
            source_name TEXT NOT NULL, source_url TEXT NOT NULL, rows_count INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS store_reviews (
            id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, platform TEXT NOT NULL, country TEXT NOT NULL,
            review_id TEXT NOT NULL, published_at TEXT NOT NULL, rating INTEGER NOT NULL,
            title TEXT NOT NULL DEFAULT '', content TEXT NOT NULL, version TEXT,
            source_url TEXT NOT NULL, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            UNIQUE(game_id,platform,country,review_id)
        );
        CREATE INDEX IF NOT EXISTS idx_store_reviews_date ON store_reviews(game_id,platform,country,published_at);
        CREATE TABLE IF NOT EXISTS review_fetches (
            id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, platform TEXT NOT NULL, country TEXT NOT NULL,
            fetched_at TEXT NOT NULL, status TEXT NOT NULL, items_count INTEGER NOT NULL,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS monitor_runs (
            id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
            status TEXT NOT NULL, targets_count INTEGER NOT NULL DEFAULT 0, result_json TEXT
        );
        CREATE TABLE IF NOT EXISTS game_segments (
            game_id TEXT NOT NULL, dimension TEXT NOT NULL, tag TEXT NOT NULL,
            source_url TEXT, notes TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
            PRIMARY KEY(game_id,dimension,tag)
        );
        CREATE INDEX IF NOT EXISTS idx_segments_tag ON game_segments(dimension,tag,game_id);
        CREATE TABLE IF NOT EXISTS research_preferences (
            id INTEGER PRIMARY KEY CHECK(id=1), preferences_json TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS research_briefs (
            id INTEGER PRIMARY KEY, target_date TEXT NOT NULL, preferences_hash TEXT NOT NULL,
            generated_at TEXT NOT NULL, payload_json TEXT NOT NULL,
            UNIQUE(target_date,preferences_hash)
        );
        CREATE TABLE IF NOT EXISTS deepseek_analysis_cache (
            cache_key TEXT PRIMARY KEY, game_id TEXT NOT NULL, platform TEXT NOT NULL,
            country TEXT NOT NULL, ranking_type TEXT NOT NULL, topic TEXT NOT NULL,
            model TEXT NOT NULL, created_at TEXT NOT NULL, response_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_deepseek_cache_game
            ON deepseek_analysis_cache(game_id, platform, country, topic, created_at);
        CREATE TABLE IF NOT EXISTS deepseek_analysis_history (
            id INTEGER PRIMARY KEY, cache_key TEXT NOT NULL, game_id TEXT NOT NULL,
            platform TEXT NOT NULL, country TEXT NOT NULL, ranking_type TEXT NOT NULL,
            topic TEXT NOT NULL, model TEXT NOT NULL, days INTEGER NOT NULL,
            created_at TEXT NOT NULL, payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_deepseek_history_game
            ON deepseek_analysis_history(game_id,platform,country,ranking_type,id);
        CREATE TABLE IF NOT EXISTS watch_alert_deliveries (
            delivery_key TEXT PRIMARY KEY, status TEXT NOT NULL, lease_until TEXT,
            sent_at TEXT
        );
        CREATE TABLE IF NOT EXISTS radar_refresh_runs (
            id INTEGER PRIMARY KEY, finished_at TEXT NOT NULL, total_games INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS aso_keywords (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT NOT NULL,
            platform TEXT NOT NULL,
            country TEXT NOT NULL,
            target_game_id TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(keyword, platform, country)
        );
        CREATE TABLE IF NOT EXISTS aso_keyword_ranks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword_id INTEGER NOT NULL,
            snapshot_date TEXT NOT NULL,
            rank INTEGER NOT NULL,
            game_id TEXT NOT NULL,
            title TEXT NOT NULL,
            developer TEXT DEFAULT '',
            icon_url TEXT DEFAULT '',
            store_url TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            collected_at TEXT NOT NULL,
            UNIQUE(keyword_id, snapshot_date, game_id)
        );
        CREATE INDEX IF NOT EXISTS idx_aso_kw_ranks ON aso_keyword_ranks(keyword_id, snapshot_date, rank);
        CREATE TABLE IF NOT EXISTS game_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ios_game_id TEXT DEFAULT '',
            android_game_id TEXT DEFAULT '',
            steam_game_id TEXT DEFAULT '',
            label TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ad_creatives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id TEXT DEFAULT '',
            game_title TEXT NOT NULL,
            network TEXT NOT NULL,
            format TEXT NOT NULL,
            ad_url TEXT DEFAULT '',
            media_url TEXT DEFAULT '',
            hook_text TEXT DEFAULT '',
            cta_text TEXT DEFAULT '',
            observed_on TEXT NOT NULL,
            source_url TEXT NOT NULL,
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ad_creatives_game ON ad_creatives(game_id, observed_on DESC);
        CREATE TABLE IF NOT EXISTS store_listing_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            country TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            title TEXT DEFAULT '',
            version TEXT DEFAULT '',
            icon_url TEXT DEFAULT '',
            screenshots_hash TEXT DEFAULT '',
            screenshots_json TEXT DEFAULT '[]',
            release_notes TEXT DEFAULT '',
            iap_summary TEXT DEFAULT '',
            price_str TEXT DEFAULT '',
            source_url TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_listing_snaps_game ON store_listing_snapshots(game_id, platform, country, id DESC);
    """)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(game_events)")}
    for name, declaration in (("event_key", "TEXT"), ("platform", "TEXT"), ("country", "TEXT"),
                               ("source_kind", "TEXT DEFAULT 'manual'")):
        if name not in columns:
            conn.execute(f"ALTER TABLE game_events ADD COLUMN {name} {declaration}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_game_event_key ON game_events(event_key)")
    additions = {
        "chart_runs": (("error_message", "TEXT"), ("config_hash", "TEXT")),
        "watch_targets": (("notify", "INTEGER NOT NULL DEFAULT 1"),),
        "deepseek_analysis_cache": (("evidence_json", "TEXT NOT NULL DEFAULT '[]'"), ("days", "INTEGER NOT NULL DEFAULT 30")),
        "upcoming_mobile_games": (("verification_status", "TEXT NOT NULL DEFAULT 'unverified'"),
            ("source_url", "TEXT NOT NULL DEFAULT ''"), ("last_verified_at", "TEXT"),
            ("verification_notes", "TEXT NOT NULL DEFAULT ''"), ("is_user_edited", "INTEGER NOT NULL DEFAULT 0"),
            ("original_title", "TEXT"), ("original_platform", "TEXT")),
    }
    for table, declarations in additions.items():
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, declaration in declarations:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
    # Existing watchlist entries become active targets once; disabled targets stay disabled.
    conn.execute("""INSERT OR IGNORE INTO watch_targets
        (game_id,title,platform,country,ranking_type,created_at)
        SELECT game_id,title,platform,CASE WHEN platform='pc_steam' THEN 'global' ELSE COALESCE(NULLIF(country,''),'us') END,
        CASE WHEN platform='pc_steam' THEN 'most_played' ELSE 'top_grossing' END,added_at
        FROM watchlist WHERE platform IN ('pc_steam','mobile_appstore','mobile_googleplay')""")
