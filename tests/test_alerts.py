from datetime import date, timedelta

import pytest

from app.database.db import log_crawl
from app.notifications import notifier as notifier_mod
from app.notifications.alert_engine import AlertEngine
from app.notifications.notifier import AlertNotifier
from tests.conftest import make_record, days_ago


@pytest.fixture()
def notif(temp_db, tmp_path, monkeypatch):
    """AlertNotifier with a temp config file and captured (not sent) messages."""
    monkeypatch.setattr(notifier_mod, "CONFIG_PATH", tmp_path / "alerts_config.json")
    n = AlertNotifier()
    n.save_config({"telegram_bot_token": "t", "telegram_chat_id": "c"})
    sent = []
    monkeypatch.setattr(n, "send_telegram_message", lambda bot_token, chat_id, text: sent.append(text) or True)
    monkeypatch.setattr(n, "send_discord_message", lambda **kw: sent.append(kw["title"]) or True)
    n.sent = sent
    return n


def test_save_config_keeps_other_keys(notif):
    notif.save_config({"gemini_api_key": "KEY"})
    notif.save_config({"breakout_threshold": 20})  # alert form doesn't include the gemini key
    cfg = notif.get_config()
    assert cfg["gemini_api_key"] == "KEY"
    assert cfg["breakout_threshold"] == 20


def test_no_channel_sends_nothing(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(notifier_mod, "CONFIG_PATH", tmp_path / "empty.json")
    res = AlertEngine(AlertNotifier()).run_after_crawl()
    assert "skipped" in res


def test_breakout_alert_has_cooldown(notif, insert):
    rec = make_record("hot", 2, days_ago(0), title="Hot <Game> & Co")
    insert([make_record("hot", 32, days_ago(1)), rec])
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.send_breakout_alerts(cfg)["sent"] == 1
    assert eng.send_breakout_alerts(cfg)["sent"] == 0  # within cooldown
    tg = [m for m in notif.sent if "CẢNH BÁO HIỆN TƯỢNG" in m][0]
    assert "Hot &lt;Game&gt; &amp; Co" in tg  # escaped for Telegram HTML
    assert days_ago(1).isoformat() in tg and days_ago(0).isoformat() in tg


def test_alerts_do_not_replay_old_data_or_consume_digest_on_search_only_day(notif, insert, today):
    insert([make_record('old', 36, days_ago(2)), make_record('old', 1, days_ago(1))])
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.send_breakout_alerts(cfg)['candidates'] == 0
    assert not eng.send_daily_digest(cfg)['sent']
    insert([make_record('search', 1, today, platform='mobile_googleplay', ranking_type='search_free')])
    assert not eng.send_daily_digest(cfg)['sent']
    assert not notif.sent and not eng.recent_alerts()
    insert([make_record('fresh', 1, today)])
    assert eng.send_daily_digest(cfg)['sent']


def test_gap_does_not_alert_even_with_a_legacy_delta(notif, insert, today):
    insert([make_record('g', 44, days_ago(6)), dict(make_record('g', 3, today), rank_change_day=41),
            make_record('g', 49, days_ago(1), country='vn'),
            make_record('g', 46, days_ago(1), ranking_type='top_free')])
    eng = AlertEngine(notif)
    assert eng.send_breakout_alerts(notif.get_config()) == {'sent': 0, 'candidates': 0}
    assert not notif.sent


def test_partial_chart_triggers_health_instead_of_rank_alert(notif, insert, today):
    from app.services.chart_sources import record_chart_run

    rec = make_record('hot', 1, today)
    insert([make_record('hot', 32, days_ago(1)), rec])
    record_chart_run([rec], rec['platform'], rec['country'], rec['ranking_type'], 50)
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert not eng.send_daily_digest(cfg)['sent']
    assert eng.send_breakout_alerts(cfg)['candidates'] == 0
    assert eng.check_health(cfg)['sent']
    assert len(notif.sent) == 1 and 'THIẾU' in notif.sent[0]


def test_daily_digest_once_per_day(notif, insert):
    insert([make_record("g", 1, days_ago(0))])
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.send_daily_digest(cfg)["sent"] is True
    assert eng.send_daily_digest(cfg)["sent"] is False
    assert eng.send_daily_digest(cfg, force=True)["sent"] is True


def test_sustained_alert_once_per_window(notif, insert):
    insert([make_record("steady", r, days_ago(4 - i)) for i, r in enumerate([40, 34, 28, 22, 15])])
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.send_sustained_alerts(cfg)["sent"] == 1
    assert eng.send_sustained_alerts(cfg)["sent"] == 0
    assert any("BỨT PHÁ BỀN VỮNG" in m for m in notif.sent)


def test_health_alert_once_per_day_per_problem(notif):
    log_crawl("mobile_appstore", "us", "top_free", 0, "failed", "boom")
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.check_health(cfg)["sent"] is True
    assert eng.check_health(cfg)["sent"] is False
    log_crawl("pc_steam", "global", "most_played", 0, "failed", "down")  # new problem -> new alert
    assert eng.check_health(cfg)["sent"] is True


def _health_source(status, configured=True, country="us"):
    return {"platform": "mobile_appstore", "country": country, "ranking_type": "top_free",
            "status": status, "configured": configured, "hours_since_success": None,
            "last_error": None}


def test_retired_health_problem_does_not_alert_when_configured_sources_are_ok(notif, monkeypatch):
    from app.notifications.alert_engine import MarketSignals

    monkeypatch.setattr(MarketSignals, "get_data_health", lambda: {
        "overall_status": "healthy",
        "sources": [_health_source("ok"), _health_source("failing", configured=False, country="retired")]})
    eng = AlertEngine(notif)
    assert eng.check_health(notif.get_config()) == {"sent": False, "reason": "all sources ok"}
    assert not notif.sent and not eng.recent_alerts()


@pytest.mark.parametrize("status,label", [("missing", "THIẾU BẰNG CHỨNG"),
                                         ("unverified", "CHƯA KIỂM CHỨNG")])
def test_unknown_configured_coverage_alerts_without_claiming_past_failure(notif, monkeypatch, status, label):
    from app.notifications.alert_engine import MarketSignals

    monkeypatch.setattr(MarketSignals, "get_data_health", lambda: {
        "overall_status": "down",
        "sources": [_health_source(status), _health_source("failing", configured=False, country="retired")]})
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.check_health(cfg) == {"sent": True, "sources": 1}
    assert len(notif.sent) == 1 and label in notif.sent[0]
    assert "chưa có lần đạt yêu cầu được xác nhận" in notif.sent[0]
    assert "chưa từng thành công" not in notif.sent[0] and "retired" not in notif.sent[0]
    assert eng.check_health(cfg) == {"sent": False, "reason": "already alerted today"}
    assert len(notif.sent) == len(eng.recent_alerts()) == 1


def test_unknown_coverage_can_retry_after_delivery_failure(notif, monkeypatch):
    from app.notifications.alert_engine import MarketSignals

    monkeypatch.setattr(MarketSignals, "get_data_health", lambda: {
        "overall_status": "down", "sources": [_health_source("missing")]})
    outcomes = iter([False, True])
    monkeypatch.setattr(notif, "send_telegram_message", lambda **kwargs: next(outcomes))
    eng = AlertEngine(notif)
    cfg = notif.get_config()
    assert eng.check_health(cfg) == {"sent": False, "sources": 1}
    assert not eng.recent_alerts()
    assert eng.check_health(cfg) == {"sent": True, "sources": 1}
    assert len(eng.recent_alerts()) == 1


def test_weekly_digest_rules(notif, insert):
    recs = []
    for d in (8, 9):
        recs += [make_record("p", 1, days_ago(d), genre="Puzzle"), make_record("r", 9, days_ago(d), genre="RPG")]
    for d in (0, 1):
        recs += [make_record("p", 9, days_ago(d), genre="Puzzle"), make_record("r", 1, days_ago(d), genre="RPG")]
    insert(recs)
    eng = AlertEngine(notif)
    today = date.today()
    cfg = {**notif.get_config(), "weekly_digest_weekday": 6}
    if today.weekday() < 6:
        assert "skipped" in eng.send_weekly_digest(cfg, today=today)
    cfg["weekly_digest_weekday"] = 0  # Monday: any day of the week is "on/after"
    assert eng.send_weekly_digest(cfg, today=today)["sent"] is True
    assert eng.send_weekly_digest(cfg, today=today)["sent"] is False  # once per ISO week


def test_failed_crawl_only_runs_health(notif, insert):
    rec = make_record("hot", 2, days_ago(0))
    rec["rank_change_day"] = 30
    insert([rec])
    res = AlertEngine(notif).run_after_crawl(crawl_ok=False)
    assert set(res) == {"health"}
