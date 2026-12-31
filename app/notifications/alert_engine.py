"""Decides which alerts to send after a crawl, and makes sure each one is sent only once.

Runs from both the web server and the scheduled Windows task (scripts/crawl_once.py),
so every alert is deduplicated through the alert_log table:

- daily digest        : once per day (first successful crawl of the day, or the 08:00 job)
- weekly genre digest : once per ISO week, on the first crawl on/after the configured weekday
- breakout (1-day)    : per game/chart, with a cooldown of N days
- sustained breakout  : per game/chart, at most once per window
- crawl health        : once per day per distinct set of configured source problems
"""

import hashlib
import logging
import html
from urllib.parse import urlparse
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from app.analytics.market_signals import MarketSignals
from app.database.db import get_db_connection
from app.database.rank_changes import RANKED_SNAPSHOTS
from app.notifications.notifier import DASHBOARD_URL, _e

logger = logging.getLogger(__name__)

MAX_ITEMS_PER_MESSAGE = 5


class AlertEngine:
    def __init__(self, notifier, analyzer=None):
        self.notifier = notifier
        self.analyzer = analyzer

    # ------------------------------------------------------------------ alert log
    @staticmethod
    def was_sent(key: str, within_days: Optional[float] = None) -> bool:
        conn = get_db_connection()
        try:
            if within_days is None:
                row = conn.execute("SELECT 1 FROM alert_log WHERE alert_key = ? LIMIT 1", (key,)).fetchone()
            else:
                since = (datetime.now() - timedelta(days=within_days)).strftime("%Y-%m-%d %H:%M:%S")
                row = conn.execute(
                    "SELECT 1 FROM alert_log WHERE alert_key = ? AND sent_at >= ? LIMIT 1", (key, since)
                ).fetchone()
            return row is not None
        finally:
            conn.close()

    @staticmethod
    def mark_sent(key: str, alert_type: str, summary: str = "") -> None:
        conn = get_db_connection()
        try:
            conn.execute(
                "INSERT INTO alert_log (alert_key, alert_type, sent_at, summary) VALUES (?, ?, ?, ?)",
                (key, alert_type, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), summary[:500]),
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def recent_alerts(limit: int = 30) -> List[Dict[str, Any]]:
        conn = get_db_connection()
        try:
            rows = conn.execute("SELECT * FROM alert_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    @staticmethod
    def _sent_ok(result: Dict[str, bool]) -> bool:
        return bool(result.get("discord") or result.get("telegram"))

    # ------------------------------------------------------------------ entry points
    def run_after_crawl(self, crawl_ok: bool = True, today: Optional[date] = None) -> Dict[str, Any]:
        """Called after every crawl attempt (successful or not)."""
        config = self.notifier.get_config()
        summary: Dict[str, Any] = {}
        if not self.notifier.has_channel(config):
            return {"skipped": "no Discord/Telegram channel configured"}

        steps = [("health", self.check_health)]
        if crawl_ok:
            steps += [
                ("daily_digest", self.send_daily_digest),
                ("breakouts", self.send_breakout_alerts),
                ("sustained", self.send_sustained_alerts),
                ("weekly_digest", self.send_weekly_digest),
                ("watchlist", self.send_watchlist_alerts),
                ("aso", self.send_aso_alerts),
            ]
        for name, fn in steps:
            try:
                summary[name] = fn(config, today=today)
            except Exception as e:  # one failing alert type must not block the others
                logger.warning("Alert step %s failed: %s", name, e)
                summary[name] = {"error": str(e)}
        return summary

    @staticmethod
    def _claim_watch_delivery(key):
        now = datetime.now()
        conn = get_db_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM watch_alert_deliveries WHERE delivery_key=?", (key,)).fetchone()
            if row and (row["status"] == "sent" or (row["lease_until"] and row["lease_until"] > now.isoformat())):
                return False
            conn.execute("""INSERT INTO watch_alert_deliveries(delivery_key,status,lease_until) VALUES (?,'sending',?)
                ON CONFLICT(delivery_key) DO UPDATE SET status='sending',lease_until=excluded.lease_until""",
                (key, (now + timedelta(minutes=2)).isoformat()))
            conn.commit()
            return True
        finally:
            conn.close()

    @staticmethod
    def _finish_watch_delivery(key, success):
        conn = get_db_connection()
        try:
            if success:
                conn.execute("UPDATE watch_alert_deliveries SET status='sent',sent_at=?,lease_until=NULL WHERE delivery_key=?",
                             (datetime.now().isoformat(), key))
            else:
                conn.execute("DELETE FROM watch_alert_deliveries WHERE delivery_key=? AND status='sending'", (key,))
            conn.commit()
        finally:
            conn.close()

    def send_watchlist_alerts(self, config, today=None):
        if not config.get("enable_watchlist_alerts", False):
            return {"skipped": "disabled"}
        today = today or date.today()
        conn = get_db_connection()
        try:
            changes = [dict(r) for r in conn.execute("""SELECT c.*,t.ranking_type FROM watch_changes c
                JOIN watch_targets t ON c.target_id=t.id WHERE t.active=1 AND t.notify=1
                AND substr(c.observed_at,1,10)=? AND CASE c.kind
                    WHEN 'update' THEN t.track_updates WHEN 'listing' THEN t.track_updates WHEN 'price' THEN t.track_price
                    WHEN 'rating' THEN t.track_rating ELSE t.track_rank END=1
                ORDER BY c.id DESC LIMIT 200""", (today.isoformat(),))]
        finally:
            conn.close()
        sent, attempted, seen = 0, 0, set()
        for change in changes:
            # A version/price change shared by Free/Grossing targets is one notification per market.
            identity = [change[k] for k in ("game_id", "platform", "country", "kind", "before_value", "after_value")]
            if change["kind"] in ("rank", "outside_top", "reentry"):
                identity.append(change["ranking_type"])
            identity.append(today.isoformat())
            digest = hashlib.sha256(repr(identity).encode()).hexdigest()[:24]
            if digest in seen:
                continue
            seen.add(digest)
            if attempted >= MAX_ITEMS_PER_MESSAGE:
                break
            title = f"🔔 WATCHLIST: {change['title']}"
            description = f"{change['platform']} / {change['country']} / {change['ranking_type']}\n{change['summary']}\nPhát hiện: {change['observed_at']}"
            url = change["source_url"]
            valid_url = urlparse(url).scheme in ("http", "https") and bool(urlparse(url).hostname)
            telegram = f"<b>{_e(title)}</b>\n\n{_e(description)}"
            if valid_url:
                description += "\nNguồn: " + url
                telegram += f'\n<a href="{html.escape(url, quote=True)}">Xem nguồn</a>'
            event_attempted = False
            for channel in ("discord", "telegram"):
                if channel == "discord" and not config.get("discord_webhook_url"):
                    continue
                if channel == "telegram" and not (config.get("telegram_bot_token") and config.get("telegram_chat_id")):
                    continue
                key = f"watchlist:{digest}:{channel}"
                if not self._claim_watch_delivery(key):
                    continue
                event_attempted = True
                success = False
                try:
                    if channel == "discord":
                        success = self.notifier.send_discord_message(webhook_url=config["discord_webhook_url"], title=title, description=description)
                    else:
                        success = self.notifier.send_telegram_message(config["telegram_bot_token"], config["telegram_chat_id"], telegram)
                except Exception:
                    logger.warning("Watchlist delivery failed for channel %s", channel)
                finally:
                    self._finish_watch_delivery(key, success)
                if success:
                    self.mark_sent(key, "watchlist", f"{change['title']}: {change['summary']} ({channel})")
                    sent += 1
            attempted += int(event_attempted)
        return {"sent": sent, "events_attempted": attempted}

    # ------------------------------------------------------------------ ASO keyword rank moves
    def send_aso_alerts(self, config: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
        if not config.get("enable_aso_alerts", True):
            return {"skipped": "disabled"}
        today = today or date.today()
        min_delta = max(1, int(config.get("aso_rank_threshold", 3)))
        from app.analytics.aso_keyword_tracker import get_aso_rank_changes
        changes = get_aso_rank_changes(today=today, min_delta=min_delta)
        if not changes:
            return {"sent": 0, "candidates": 0}

        sent = 0
        for ch in changes:
            key = f"aso:{today.isoformat()}:{ch['keyword_id']}:{ch['target_game_id']}"
            if self.was_sent(key):
                continue
            if sent >= MAX_ITEMS_PER_MESSAGE:
                break

            if ch["kind"] == "entered_top":
                move_txt = f"Mới lọt Top tìm kiếm ở #{ch['cur_rank']}"
                color = 0x10B981
            elif ch["kind"] == "dropped_out":
                move_txt = f"Rời khỏi Top kết quả tìm kiếm (trước đó #{ch['prev_rank']})"
                color = 0xEF4444
            else:
                delta = ch["rank_change"]
                sign = "+" if delta > 0 else ""
                move_txt = f"#{ch['prev_rank']} → #{ch['cur_rank']} ({sign}{delta} bậc)"
                color = 0x10B981 if delta > 0 else 0xF59E0B

            title = f"🔑 ASO KEYWORD: \"{ch['keyword']}\" ({ch['country'].upper()})"
            desc = (
                f"**{ch['title']}** (`{ch['target_game_id']}`)\n"
                f"Store: `{ch['platform']}` · Biến động: **{move_txt}**\n"
                f"So với lần đo trước: {ch['prev_date']}"
            )
            tg_html = (
                f"<b>{_e(title)}</b>\n\n"
                f"<b>{_e(ch['title'])}</b> (<code>{_e(ch['target_game_id'])}</code>)\n"
                f"Store: <code>{_e(ch['platform'])}</code> · Biến động: <b>{_e(move_txt)}</b>\n"
                f"So với: {_e(ch['prev_date'])}"
            )
            if ch.get("store_url"):
                desc += f"\n[Xem trên Store]({ch['store_url']})"
                tg_html += f'\n<a href="{html.escape(ch["store_url"], quote=True)}">Xem trên Store</a>'

            res = self.notifier.broadcast(
                title=title,
                discord_description=desc,
                telegram_html=tg_html,
                color=color,
                thumbnail_url=ch.get("icon_url") or None,
            )
            if self._sent_ok(res):
                self.mark_sent(key, "aso", f"{ch['keyword']}: {ch['title']} {move_txt}")
                sent += 1
        return {"sent": sent, "candidates": len(changes)}

    # ------------------------------------------------------------------ health
    def check_health(self, config: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
        if not config.get("enable_health_alerts", True):
            return {"skipped": "disabled"}
        health = MarketSignals.get_data_health()
        issues = {"failing": "LỖI", "stale": "CŨ", "partial": "THIẾU",
                  "missing": "THIẾU BẰNG CHỨNG", "unverified": "CHƯA KIỂM CHỨNG"}
        bad = [s for s in health["sources"] if s.get("configured") is not False and s["status"] in issues]
        if not bad:
            return {"sent": False, "reason": "all sources ok"}

        today = today or date.today()
        ids = sorted(f"{s['platform']}:{s['country']}:{s['ranking_type']}:{s['status']}" for s in bad)
        # stable across processes (built-in hash() of str is randomized per process)
        digest = hashlib.sha1("|".join(ids).encode("utf-8")).hexdigest()[:10]
        key = f"health:{today.isoformat()}:{digest}"
        if self.was_sent(key):
            return {"sent": False, "reason": "already alerted today"}

        lines_d, lines_t = [], []
        for s in bad[:10]:
            label = issues[s["status"]]
            when = (f"{s['hours_since_success']}h trước" if s["hours_since_success"] is not None
                    else "chưa có lần đạt yêu cầu được xác nhận")
            err = f" — {s['last_error']}" if s.get("last_error") else ""
            lines_d.append(f"• **{label}** `{s['platform']} / {s['country']} / {s['ranking_type']}` (lần OK cuối: {when}){err}")
            lines_t.append(f"• <b>{label}</b> <code>{_e(s['platform'])} / {_e(s['country'])} / {_e(s['ranking_type'])}</code> "
                           f"(lần OK cuối: {_e(when)}){_e(err)}")
        more = f"\n… và {len(bad) - 10} nguồn khác" if len(bad) > 10 else ""
        title = f"⚠️ Có {len(bad)} nguồn cần kiểm tra dữ liệu"
        res = self.notifier.broadcast(
            title=title,
            discord_description="\n".join(lines_d) + more + f"\n\nXem tab **Tín Hiệu Thị Trường → Sức Khỏe Dữ Liệu**.",
            telegram_html=f"<b>{_e(title)}</b>\n\n" + "\n".join(lines_t) + _e(more)
                          + f"\n\n👉 <a href='{DASHBOARD_URL}'>Mở Dashboard</a>",
            color=0xF59E0B,
        )
        if self._sent_ok(res):
            self.mark_sent(key, "health", title)
        return {"sent": self._sent_ok(res), "sources": len(bad)}

    # ------------------------------------------------------------------ daily digest
    def send_daily_digest(self, config: Dict[str, Any], today: Optional[date] = None,
                          force: bool = False) -> Dict[str, Any]:
        if not config.get("enable_daily_digest", True) and not force:
            return {"skipped": "disabled"}
        today = today or date.today()
        key = f"digest:{today.isoformat()}"
        if not force and self.was_sent(key):
            return {"sent": False, "reason": "already sent today"}
        res = self.notifier.dispatch_daily_digest(target_date=today.isoformat())
        if res.get('status') == 'skipped':
            return {"sent": False, "reason": res["message"]}
        ok = self._sent_ok(res)
        if ok:
            self.mark_sent(key, "daily_digest")
        return {"sent": ok}

    # ------------------------------------------------------------------ 1-day breakouts
    def send_breakout_alerts(self, config: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
        if not config.get("enable_breakout_alerts", True):
            return {"skipped": "disabled"}
        threshold = int(config.get("breakout_threshold", 15))
        cooldown = float(config.get("breakout_cooldown_days", 3))
        target_date = (today or date.today()).isoformat()
        conn = get_db_connection()
        try:
            rows = [dict(r) for r in conn.execute(f"""
                SELECT game_id, title, developer, platform, country, ranking_type, rank,
                       snapshot_date, previous_snapshot_date, rank_change_day, icon_url, genre, store_url
                FROM {RANKED_SNAPSHOTS}
                WHERE snapshot_date = ? AND period_type = 'daily' AND rank_change_day >= ?
                  AND rank_source IN ('official_chart','external_chart')
                ORDER BY rank_change_day DESC
            """, (target_date, threshold)).fetchall()]
        finally:
            conn.close()

        sent = 0
        for g in rows:
            key = f"breakout:{g['platform']}:{g['country']}:{g['ranking_type']}:{g['game_id']}"
            if self.was_sent(key, within_days=cooldown):
                continue
            if sent >= MAX_ITEMS_PER_MESSAGE:
                break
            if self.notifier.dispatch_breakout_alert(g):
                self.mark_sent(key, "breakout", f"{g['title']} +{g['rank_change_day']}")
                sent += 1
        return {"sent": sent, "candidates": len(rows)}

    # ------------------------------------------------------------------ sustained breakouts
    def send_sustained_alerts(self, config: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
        if not config.get("enable_sustained_alerts", True):
            return {"skipped": "disabled"}
        window = int(config.get("sustained_window_days", 7))
        min_gain = int(config.get("sustained_min_gain", 10))
        found = MarketSignals.get_sustained_breakouts(window_days=window, min_net_gain=min_gain, limit=50, today=today)
        found = [g for g in found if not g["is_single_spike"]]
        fresh = []
        for g in found:
            key = f"sustained:{g['platform']}:{g['country']}:{g['ranking_type']}:{g['game_id']}"
            if not self.was_sent(key, within_days=window):
                fresh.append((key, g))
        if not fresh:
            return {"sent": 0, "candidates": len(found)}

        fresh = fresh[:MAX_ITEMS_PER_MESSAGE]
        title = f"📈 BỨT PHÁ BỀN VỮNG: {len(fresh)} game tăng hạng đều trong {window} ngày"
        lines_d, lines_t = [], []
        for _, g in fresh:
            path = " → ".join(f"#{p['rank']}" for p in g["rank_series"][-6:])
            lines_d.append(f"• **{g['title']}** (+{g['net_gain']} bậc, ổn định {g['consistency_pct']}%) — "
                           f"`{g['platform']} / {g['country']} / {g['ranking_type']}`\n  {path}")
            lines_t.append(f"• <b>{_e(g['title'])}</b> (+{g['net_gain']} bậc, ổn định {g['consistency_pct']}%)\n"
                           f"  <code>{_e(g['platform'])} / {_e(g['country'])} / {_e(g['ranking_type'])}</code>  {_e(path)}")
        res = self.notifier.broadcast(
            title=title,
            discord_description="\n".join(lines_d),
            telegram_html=f"<b>{_e(title)}</b>\n\n" + "\n".join(lines_t) + f"\n\n👉 <a href='{DASHBOARD_URL}'>Mở Dashboard</a>",
            color=0x10B981,
            thumbnail_url=fresh[0][1].get("icon_url") or None,
        )
        if self._sent_ok(res):
            for key, g in fresh:
                self.mark_sent(key, "sustained", f"{g['title']} +{g['net_gain']}")
        return {"sent": len(fresh) if self._sent_ok(res) else 0, "candidates": len(found)}

    # ------------------------------------------------------------------ weekly genre digest
    def send_weekly_digest(self, config: Dict[str, Any], today: Optional[date] = None,
                           force: bool = False) -> Dict[str, Any]:
        if not config.get("enable_weekly_digest", True) and not force:
            return {"skipped": "disabled"}
        today = today or date.today()
        # Send on the first crawl on/after the configured weekday, so a week isn't lost
        # just because the PC was off on that exact day. The ISO-week key keeps it to once a week.
        if not force and today.weekday() < int(config.get("weekly_digest_weekday", 0)):
            return {"skipped": "before the configured weekday"}
        iso = today.isocalendar()
        key = f"weekly:{iso[0]}-W{iso[1]:02d}"
        if not force and self.was_sent(key):
            return {"sent": False, "reason": "already sent this week"}

        t = MarketSignals.get_genre_trends(today=today)
        if not t["has_comparison"]:
            return {"sent": False, "reason": "not enough data for two weeks"}

        def fmt(items, sign_ok):
            d, tg = [], []
            for g in items:
                titles = ", ".join(g["top_titles"][:2])
                d.append(f"• **{g['genre']}** {g['delta_pp']:+.1f} điểm % (nay {g['share_pct']:.1f}%)" + (f" — {titles}" if titles else ""))
                tg.append(f"• <b>{_e(g['genre'])}</b> {g['delta_pp']:+.1f} điểm % (nay {g['share_pct']:.1f}%)" + (f" — {_e(titles)}" if titles else ""))
            return d or ["• —"], tg or ["• —"]

        up_d, up_t = fmt(t["rising"], True)
        down_d, down_t = fmt(t["falling"], False)
        title = f"🗓️ XU HƯỚNG THỂ LOẠI TUẦN {iso[1]} ({t['this_week']['start']} → {t['this_week']['end']})"
        res = self.notifier.broadcast(
            title=title,
            discord_description="So với tuần trước, tỷ trọng có trọng số theo thứ hạng Top 50.",
            fields=[
                {"name": "▲ Đang lên", "value": "\n".join(up_d)[:1000], "inline": False},
                {"name": "▼ Đang xuống", "value": "\n".join(down_d)[:1000], "inline": False},
            ],
            telegram_html=f"<b>{_e(title)}</b>\n<i>So với tuần trước, tỷ trọng theo thứ hạng Top 50</i>\n\n"
                          f"<b>▲ Đang lên</b>\n" + "\n".join(up_t) + "\n\n<b>▼ Đang xuống</b>\n" + "\n".join(down_t)
                          + f"\n\n👉 <a href='{DASHBOARD_URL}'>Mở Dashboard</a>",
            color=0x6366F1,
        )
        ok = self._sent_ok(res)
        if ok:
            self.mark_sent(key, "weekly_digest", title)
        return {"sent": ok}
