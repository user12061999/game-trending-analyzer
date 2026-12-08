import httpx
import json

from app.analytics.mmp_webhook_engine import MMPWebhookEngine
from app.crawlers import http_utils


def test_ctit_never_invented():
    eng = MMPWebhookEngine()
    assert eng._calculate_ctit("", "") is None
    assert eng._calculate_ctit("garbage", "also garbage") is None
    assert eng._calculate_ctit("100", "105") == 5.0
    assert eng._evaluate_fraud(None, "1.1.1.1", "iPhone", "net")[0] == "CTIT_UNKNOWN"
    assert eng._evaluate_fraud(3.0, "1.1.1.1", "iPhone", "net")[0] == "CLICK_INJECTION"


def test_simulated_postbacks_are_flagged(temp_db):
    eng = MMPWebhookEngine()
    eng.generate_mock_batch(count=5)
    eng.ingest_postback({"network_name": "Real", "click_time": "100", "install_time": "160"})
    stats = eng.get_mmp_stats()
    assert stats["total_postbacks"] == 6
    assert stats["simulated_count"] == 5


def test_get_with_retry_recovers(monkeypatch):
    monkeypatch.setattr(http_utils.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(503 if calls["n"] < 3 else 200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        r = http_utils.get_with_retry(c, "https://example.test/x")
    assert r.status_code == 200 and calls["n"] == 3


def test_dotenv_loader(tmp_path, monkeypatch):
    from app import config
    env = tmp_path / ".env"
    env.write_text("FOO_TEST_KEY='abc'\n# comment\nBAR_TEST_KEY=1\n", encoding="utf-8")
    monkeypatch.delenv("FOO_TEST_KEY", raising=False)
    monkeypatch.setenv("BAR_TEST_KEY", "keep")
    config._load_dotenv(env)
    import os
    assert os.environ["FOO_TEST_KEY"] == "abc"
    assert os.environ["BAR_TEST_KEY"] == "keep"


def test_deepseek_client_sends_one_json_request(monkeypatch):
    from app.analytics import llm_client

    monkeypatch.setattr(llm_client.config, "DEEPSEEK_API_KEY", "test-secret")
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.path == "/chat/completions"
        assert request.headers["authorization"] == "Bearer test-secret"
        body = json.loads(request.content)
        assert body["model"] == "deepseek-chat"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    result = llm_client.generate_deepseek_json("test")

    assert result == {"ok": True}
    assert len(calls) == 1


def test_deepseek_analysis_reuses_cache(temp_db, monkeypatch):
    from app.analytics import deepseek_analysis

    calls = {"n": 0}
    monkeypatch.setattr(deepseek_analysis.llm_client, "deepseek_settings", lambda: {
        "provider": "deepseek", "model": "deepseek-chat", "has_key": True, "masked_key": "Configured"
    })

    def fake_generate(prompt, model=None):
        calls["n"] += 1
        return {"summary": "Observed summary", "findings": ["Evidence"], "actions": ["Check"],
                "data_gaps": ["More samples"], "confidence": "low"}

    monkeypatch.setattr(deepseek_analysis.llm_client, "generate_deepseek_json", fake_generate)
    game = {"game_id": "ios_123", "title": "Test Game", "platform": "mobile_appstore",
            "country": "vn", "ranking_type": "top_grossing", "rank": 3,
            "rank_source": "official_chart", "snapshot_date": "2026-12-08"}

    first = deepseek_analysis.analyze(game, "market_position")
    second = deepseek_analysis.analyze(game, "market_position")

    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert calls["n"] == 1
