"""Calls every parameter-free GET endpoint to catch import/NameError regressions."""
from fastapi.testclient import TestClient

from tests.conftest import make_record, days_ago


def test_get_endpoints_do_not_500(insert, monkeypatch):
    import app.main as main
    # Don't start the scheduler / catch-up crawl during tests
    monkeypatch.setattr(main.crawl_service, "start_schedule", lambda *a, **k: None)
    monkeypatch.setattr(main.crawl_service, "catch_up_if_needed", lambda: False)
    monkeypatch.setattr(main.orchestrator.mobile_radar_crawler, "run_radar_update", lambda: {})
    insert([make_record("g1", 3, days_ago(0)), make_record("730", 1, days_ago(0), platform="pc_steam",
                                                           country="global", ranking_type="most_played")])
    skip_prefixes = ("/api/steam/app", "/api/radar/refresh")
    with TestClient(main.app) as client:
        for route in main.app.routes:
            methods = getattr(route, "methods", set()) or set()
            path = route.path
            if "GET" not in methods or path.startswith(skip_prefixes) or path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
                continue
            if "{" in path:
                path = path.replace("{game_id}", "g1").replace("{app_id}", "730")
                if "{" in path:
                    continue
            resp = client.get(path)
            assert resp.status_code < 500, f"{path} -> {resp.status_code}: {resp.text[:200]}"


def test_all_referenced_static_files_exist():
    import re
    from app.config import BASE_DIR
    html = (BASE_DIR / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="/static/([^"?#]+)', html)
    assert refs, "no static references found"
    for ref in refs:
        assert (BASE_DIR / "app" / "static" / ref).exists(), ref


def test_cdn_scripts_are_pinned():
    """Unpinned CDN URLs (no version / @latest) can silently break the dashboard."""
    import re
    from app.config import BASE_DIR
    html = (BASE_DIR / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    urls = re.findall(r'<script[^>]+src="(https?://[^"]+)"', html)
    assert urls
    for u in urls:
        assert "@latest" not in u, u
        assert re.search(r"[@/]\d+\.\d+\.\d+", u), f"CDN URL without pinned version: {u}"


def test_opening_game_returns_observations_and_only_explicit_analysis_calls_ai(insert, monkeypatch):
    from app.main import app
    from app.analytics import deepseek_analysis
    from app.analytics.trend_analyzer import TrendAnalyzer
    from app.crawlers import media_fetcher

    insert([make_record('one', 2, days_ago(0), country='vn'), make_record('one', 12, days_ago(0)),
            make_record('two', 7, days_ago(0))])
    calls = []
    def analyze(game, topic, *args, **kwargs):
        calls.append((game['game_id'], game['country'], game['rank'], topic))
        return {'status': 'success'}

    def unexpected_estimate(*args):
        raise AssertionError('The game profile should not run the revenue model')

    monkeypatch.setattr(TrendAnalyzer, 'enrich_record_with_estimates', unexpected_estimate)
    monkeypatch.setattr(deepseek_analysis, 'analyze', analyze)
    monkeypatch.setattr(media_fetcher, '_fetch_appstore_screenshots', lambda game, country, url: [f'{game}-{country}'])
    client = TestClient(app)
    for game_id, country, rank in [('one', 'vn', 2), ('two', 'us', 7), ('one', 'us', 12), ('one', 'vn', 2)]:
        scope = dict(platform='mobile_appstore', country=country, ranking_type='top_grossing')
        path = f'/api/game/{game_id}'
        profile = client.get(path, params=scope).json()
        assert profile['game']['rank'] == rank and profile['history'][-1]['rank'] == rank
        assert client.get(path + '/screenshots', params=scope).json()['screenshots'] == [f'{game_id}-{country}']
    assert not calls
    client.post('/api/deepseek/analyze', json={**scope, 'game_id': 'one', 'topic': 'market_position'})
    assert calls == [('one', 'vn', 2, 'market_position')]


def test_deepseek_research_controls_are_outside_hidden_modal_cards():
    from bs4 import BeautifulSoup
    from app.config import BASE_DIR

    html = (BASE_DIR / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    control = soup.find(id="deepseekAnalysisResult")
    assert control is not None
    hidden_ai_result = soup.find(id="modalAiResultCard")
    assert hidden_ai_result is not None and hidden_ai_result not in control.parents
    assert not any(str(parent.get("id", "")).startswith("modalSubTabContent-") for parent in control.parents)


def test_overview_items_include_game_id_and_resolve_details(insert, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main.crawl_service, "start_schedule", lambda *a, **k: None)
    monkeypatch.setattr(main.crawl_service, "catch_up_if_needed", lambda: False)
    monkeypatch.setattr(main.orchestrator.mobile_radar_crawler, "run_radar_update", lambda: {})

    today = days_ago(0)
    rec_rising = make_record("m_rising", 2, today, platform="mobile_appstore", country="us", ranking_type="top_grossing")
    rec_previous = make_record("m_rising", 14, days_ago(1))
    rec_new = make_record("m_new", 1, today, platform="mobile_appstore", country="vn", ranking_type="top_free")
    rec_new["is_new_entry"] = 1
    rec_steam = make_record("730", 1, today, platform="pc_steam", country="global", ranking_type="most_played")
    rec_steam["player_count"] = 900000

    insert([rec_previous, rec_rising, rec_new, rec_steam])

    with TestClient(main.app) as client:
        ov = client.get(f"/api/overview?target_date={today}").json()
        for bucket in ("rising_games", "new_entries", "top_steam_ccu", "top_mobile_grossing"):
            items = ov.get(bucket, [])
            assert items, f"{bucket} unexpectedly empty"
            for item in items:
                gid = item.get("game_id")
                assert gid, f"missing game_id in {bucket}: {item}"
                detail = client.get(f"/api/game/{gid}").json()
                assert "error" not in detail and detail["game"]["game_id"] == gid
