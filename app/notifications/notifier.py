"""Notification system for Discord Webhook and Telegram Bot alerts."""

import html
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional
from datetime import datetime, date
import httpx

from app.config import DATA_DIR, PORT

DASHBOARD_URL = f"http://127.0.0.1:{PORT}"


def _e(value) -> str:
    """Escape text for Telegram HTML parse mode (titles with < or & would make Telegram reject the message)."""
    return html.escape(str(value if value is not None else ""), quote=False)

logger = logging.getLogger(__name__)

CONFIG_PATH = DATA_DIR / "alerts_config.json"

DEFAULT_CONFIG = {
    "discord_webhook_url": "",
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "enable_daily_digest": True,
    "enable_breakout_alerts": True,
    "digest_time": "08:00",
    "breakout_threshold": 15,
    # Do not re-alert the same game on the same chart within this many days
    "breakout_cooldown_days": 3,
    # Sustained breakout alerts (steady climb over several crawls)
    "enable_sustained_alerts": True,
    "sustained_window_days": 7,
    "sustained_min_gain": 10,
    # Crawl / data-source failure alerts
    "enable_health_alerts": True,
    "enable_watchlist_alerts": False,
    "enable_aso_alerts": True,
    "aso_rank_threshold": 3,
    # Weekly genre trend digest (0 = Monday ... 6 = Sunday)
    "enable_weekly_digest": True,
    "weekly_digest_weekday": 0
}

class AlertNotifier:
    def __init__(self):
        self._analyzer = None

    @property
    def analyzer(self):
        if self._analyzer is None:
            from app.analytics.trend_analyzer import TrendAnalyzer
            self._analyzer = TrendAnalyzer()
        return self._analyzer

    def get_config(self) -> Dict[str, Any]:
        """Loads alerts configuration or returns defaults."""
        if CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return {**DEFAULT_CONFIG, **data}
            except Exception as e:
                logger.error(f"Error reading alerts config: {e}")
        return DEFAULT_CONFIG.copy()

    def save_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """Persists alerts configuration.

        Merges into the existing file so keys saved elsewhere (e.g. gemini_api_key)
        are not wiped when the alert settings form is saved.
        """
        merged = {**self.get_config(), **config}
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2, ensure_ascii=False)
        return merged

    def send_discord_message(self, webhook_url: str, title: str, description: str, fields: list = None, color: int = 0x6366F1, thumbnail_url: str = None) -> bool:
        """Dispatches a rich embed to Discord Webhook."""
        if not webhook_url:
            return False

        embed = {
            "title": title,
            "description": description,
            "color": color,
            "timestamp": datetime.utcnow().isoformat(),
            "footer": {"text": "🎮 Game Market Radar Intelligence"}
        }

        if fields:
            embed["fields"] = fields
        if thumbnail_url:
            embed["thumbnail"] = {"url": thumbnail_url}

        payload = {
            "username": "Game Market Radar",
            "avatar_url": "https://cdn-icons-png.flaticon.com/512/686/686589.png",
            "embeds": [embed]
        }

        try:
            with httpx.Client(timeout=10) as client:
                resp = client.post(webhook_url, json=payload)
                return resp.status_code in [200, 204]
        except Exception as e:
            logger.error(f"Error sending Discord webhook: {e}")
            return False

    def send_telegram_message(self, bot_token: str, chat_id: str, text: str) -> bool:
        """Sends a markdown-formatted message via Telegram Bot API."""
        if not bot_token or not chat_id:
            return False

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False
        }

        try:
            with httpx.Client(timeout=10) as client:
                resp = client.post(url, json=payload)
                return resp.status_code == 200
        except Exception as e:
            logger.error(f"Error sending Telegram message: {e}")
            return False

    def has_channel(self, config: Optional[Dict[str, Any]] = None) -> bool:
        config = config or self.get_config()
        return bool(config.get("discord_webhook_url")
                    or (config.get("telegram_bot_token") and config.get("telegram_chat_id")))

    def broadcast(self, title: str, discord_description: str, telegram_html: str,
                  fields: list = None, color: int = 0x6366F1, thumbnail_url: str = None) -> Dict[str, bool]:
        """Sends one message to every configured channel. telegram_html must already be escaped."""
        config = self.get_config()
        result = {"discord": False, "telegram": False}
        if config.get("discord_webhook_url"):
            result["discord"] = self.send_discord_message(
                webhook_url=config["discord_webhook_url"], title=title, description=discord_description,
                fields=fields, color=color, thumbnail_url=thumbnail_url,
            )
        if config.get("telegram_bot_token") and config.get("telegram_chat_id"):
            result["telegram"] = self.send_telegram_message(
                bot_token=config["telegram_bot_token"], chat_id=config["telegram_chat_id"], text=telegram_html,
            )
        return result

    def send_test_alert(self) -> Dict[str, Any]:
        """Sends a verification test alert to all configured channels."""
        config = self.get_config()
        results = {}

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 1. Discord Test
        if config.get("discord_webhook_url"):
            success = self.send_discord_message(
                webhook_url=config["discord_webhook_url"],
                title="✅ KẾT NỐI THÀNH CÔNG: Game Market Radar",
                description=f"Hệ thống cảnh báo thị trường game đã được kích hoạt thành công lúc `{now_str}`.\nBạn sẽ nhận được các thông báo đột biến thị trường và tổng kết hàng ngày tại kênh này.",
                color=0x10B981,
                fields=[
                    {"name": "Trạng thái", "value": "🟢 Hoạt động tốt", "inline": True},
                    {"name": "Tần suất", "value": "Mỗi 8:00 AM & Cảnh báo tức thì", "inline": True}
                ]
            )
            results["discord"] = "Thành công" if success else "Thất bại (Vui lòng kiểm tra lại Webhook URL)"
        else:
            results["discord"] = "Chưa cấu hình Webhook URL"

        # 2. Telegram Test
        if config.get("telegram_bot_token") and config.get("telegram_chat_id"):
            text = (
                f"<b>🎮 GAME MARKET RADAR - KẾT NỐI THÀNH CÔNG</b>\n\n"
                f"Hệ thống cảnh báo thị trường game đã kết nối thành công lúc <code>{now_str}</code>!\n\n"
                f"• <b>Trạng thái:</b> 🟢 Hoạt động bình thường\n"
                f"• <b>Báo cáo:</b> Tự động cập nhật mỗi ngày"
            )
            success = self.send_telegram_message(
                bot_token=config["telegram_bot_token"],
                chat_id=config["telegram_chat_id"],
                text=text
            )
            results["telegram"] = "Thành công" if success else "Thất bại (Vui lòng kiểm tra lại Bot Token hoặc Chat ID)"
        else:
            results["telegram"] = "Chưa cấu hình Bot Token / Chat ID"

        return results

    def dispatch_daily_digest(self, target_date: Optional[str] = None) -> Dict[str, Any]:
        """Gathers market highlights and dispatches the morning executive summary."""
        config = self.get_config()
        if not config.get("enable_daily_digest"):
            return {"status": "skipped", "message": "Daily digest disabled in settings"}

        if not target_date:
            target_date = self.analyzer.get_latest_snapshot_date()

        overview = self.analyzer.get_market_overview(target_date)
        if not overview["chart_coverage"]["usable_entries"]:
            return {"status": "skipped", "message": f"Chưa có bảng xếp hạng đủ dữ liệu ngày {target_date}."}

        # Discord formatting
        discord_fields = []
        if overview.get("top_steam_ccu"):
            top_pc = overview["top_steam_ccu"][0]
            discord_fields.append({
                "name": "🖥️ Đỉnh Bảng PC (Steam CCU)",
                "value": f"**{top_pc.get('title')}**\n`{top_pc.get('player_count', 0):,} CCU` | Thể loại: {top_pc.get('genre', 'PC')}",
                "inline": False
            })

        if overview.get("rising_games"):
            top_riser = overview["rising_games"][0]
            discord_fields.append({
                "name": "🔥 Tăng Trưởng Nóng Nhất (Breakout)",
                "value": f"**{top_riser.get('title')}** (+{top_riser.get('rank_change_day')} bậc)\nRank hiện tại: `#{top_riser.get('rank')}` trên {top_riser.get('platform')}",
                "inline": False
            })

        if overview.get("top_mobile_grossing"):
            top_m = overview["top_mobile_grossing"][0]
            discord_fields.append({
                "name": "📱 Đỉnh Bảng Mobile Grossing",
                "value": f"**{top_m.get('title')}** (Rank #{top_m['rank']} {top_m.get('country', '').upper()})\nStudio: {top_m.get('developer', 'N/A')}",
                "inline": False
            })

        discord_sent = False
        if config.get("discord_webhook_url"):
            discord_sent = self.send_discord_message(
                webhook_url=config["discord_webhook_url"],
                title=f"📊 BẢN TIN THỊ TRƯỜNG GAME NGÀY {target_date}",
                description=f"Tổng số game theo dõi hôm nay: **{overview.get('total_tracked', 0):,}** tựa game.",
                fields=discord_fields,
                color=0x6366F1
            )

        # Telegram formatting
        telegram_sent = False
        if config.get("telegram_bot_token") and config.get("telegram_chat_id"):
            tg_text = [
                f"<b>📊 BẢN TIN THỊ TRƯỜNG GAME - {target_date}</b>",
                f"<i>Tổng số game theo dõi: {overview.get('total_tracked', 0):,} tựa game</i>\n"
            ]
            if overview.get("top_steam_ccu"):
                top_pc = overview["top_steam_ccu"][0]
                tg_text.append(f"🖥️ <b>PC Đỉnh CCU:</b> {_e(top_pc.get('title'))} (<code>{top_pc.get('player_count', 0):,} CCU</code>)")
            if overview.get("rising_games"):
                top_riser = overview["rising_games"][0]
                tg_text.append(f"🔥 <b>Bứt Phá:</b> {_e(top_riser.get('title'))} (<b>+{top_riser.get('rank_change_day')}</b> bậc)")
            if overview.get("top_mobile_grossing"):
                top_m = overview["top_mobile_grossing"][0]
                tg_text.append(f"📱 <b>Mobile Top Doanh Thu:</b> {_e(top_m.get('title'))}")

            tg_text.append(f"\n👉 <a href='{DASHBOARD_URL}'>Xem chi tiết trên Web Dashboard</a>")
            telegram_sent = self.send_telegram_message(
                bot_token=config["telegram_bot_token"],
                chat_id=config["telegram_chat_id"],
                text="\n".join(tg_text)
            )

        return {
            "status": "completed",
            "discord": discord_sent,
            "telegram": telegram_sent
        }

    def dispatch_breakout_alert(self, game: Dict[str, Any]) -> bool:
        """Sends an immediate alert when a game makes a sudden massive rank climb."""
        config = self.get_config()
        if not config.get("enable_breakout_alerts"):
            return False

        threshold = config.get("breakout_threshold", 15)
        delta = game.get("rank_change_day", 0) or 0
        if delta < threshold or not game.get('snapshot_date') or not game.get('previous_snapshot_date'):
            return False

        title = f"🚀 CẢNH BÁO BREAKOUT: {game.get('title')} (+{delta} bậc!)"
        desc = (
            f"Tựa game **{game.get('title')}** vừa có bước nhảy vọt thứ hạng dữ dội trên **{game.get('platform')}**!\n"
            f"• {game['previous_snapshot_date']} → {game['snapshot_date']} · +{delta} bậc, đạt **#{game.get('rank')}**\n"
            f"• Thể loại: **{game.get('genre', 'N/A')}**\n"
            f"• Studio: **{game.get('developer', 'N/A')}**"
        )

        discord_ok = False
        if config.get("discord_webhook_url"):
            discord_ok = self.send_discord_message(
                webhook_url=config["discord_webhook_url"],
                title=title,
                description=desc,
                color=0xEC4899,
                thumbnail_url=game.get("icon_url")
            )

        telegram_ok = False
        if config.get("telegram_bot_token") and config.get("telegram_chat_id"):
            tg_text = (
                f"🚀 <b>CẢNH BÁO HIỆN TƯỢNG BÙNG NỔ</b>\n\n"
                f"Tựa game <b>{_e(game.get('title'))}</b> vừa tăng vọt <b>+{delta}</b> bậc trên bảng xếp hạng!\n"
                f"• {_e(game['previous_snapshot_date'])} → {_e(game['snapshot_date'])} · <b>#{game.get('rank')}</b>\n"
                f"• Nền tảng: <code>{_e(game.get('platform'))} · {_e(game.get('country', ''))}</code>\n"
                f"• Thể loại: {_e(game.get('genre', 'N/A'))}\n\n"
                f"👉 <a href='{_e(game.get('store_url') or DASHBOARD_URL)}'>Mở trang Game</a>"
            )
            telegram_ok = self.send_telegram_message(
                bot_token=config["telegram_bot_token"],
                chat_id=config["telegram_chat_id"],
                text=tg_text
            )

        return discord_ok or telegram_ok

    def dispatch_radar_threat_alert(self, game: Dict[str, Any]) -> bool:
        """Sends an immediate alert when a high-threat mobile game is entering pre-registration / launch window."""
        config = self.get_config()
        threat = game.get("threat_level", "MEDIUM")
        if threat not in ["CRITICAL", "HIGH"]:
            return False

        color = 0xEF4444 if threat == "CRITICAL" else 0xF59E0B
        threat_emoji = "Biên tập: cạnh tranh rất cao" if threat == "CRITICAL" else "Biên tập: cạnh tranh cao"

        verified = game.get("is_verified", False)
        source_note = ("Nguồn: App Store ghi nhận." if game.get("data_source") == "app_store_live" else "Nguồn: thông tin do người dùng biên tập.")
        source_note += " Đã xác minh nguồn phát hành." if verified else " Ngày phát hành chưa xác minh."
        source_note += " Đánh giá cạnh tranh và khuyến nghị chưa được kiểm chứng."
        if game.get("source_url"):
            source_note += " " + game["source_url"]
        release = game.get("expected_release_date") or "Chưa công bố"
        countdown = game.get("countdown_days")
        release_note = f"{release} · còn {countdown} ngày" if verified and countdown is not None else f"{release} · không có countdown xác minh"
        if game.get("status") in ("POSTPONED", "CANCELLED", "RELEASED"):
            release_note = {"POSTPONED": "Đã hoãn", "CANCELLED": "Đã hủy", "RELEASED": "Đã ra mắt"}[game["status"]]
        prereg = game.get("pre_reg_count") or "Chưa có số liệu xác minh"
        title = f"🎯 RADAR MOBILE: {game.get('title')} [{threat_emoji}]"
        desc = (
            f"**Cảnh báo đối thủ Mobile sắp ra mắt:**\n"
            f"• Tựa game: **{game.get('title')}**\n"
            f"• NPH / Studio: **{game.get('publisher', game.get('developer', 'N/A'))}**\n"
            f"• Thể loại: **{game.get('genre', 'N/A')}**\n"
            f"• Dự kiến phát hành: **{release_note}**\n"
            f"• Đăng ký trước: **{prereg}**\n\n"
            f"⚠️ **Khuyến nghị cho Studio:** {game.get('tactical_advice')}\n\n"
            f"_{source_note}_"
        )

        discord_ok = False
        if config.get("discord_webhook_url"):
            discord_ok = self.send_discord_message(
                webhook_url=config["discord_webhook_url"],
                title=title,
                description=desc,
                color=color,
                thumbnail_url=game.get("icon_url")
            )

        telegram_ok = False
        if config.get("telegram_bot_token") and config.get("telegram_chat_id"):
            tg_text = (
                f"🎯 <b>RADAR MOBILE: THÔNG TIN THEO DÕI PHÁT HÀNH</b>\n\n"
                f"Tựa game: <b>{_e(game.get('title'))}</b> [{threat_emoji}]\n"
                f"• NPH / Studio: <b>{_e(game.get('publisher', game.get('developer', 'N/A')))}</b>\n"
                f"• Thể loại: <code>{_e(game.get('genre', 'N/A'))}</code>\n"
                f"• Ngày ra mắt: <b>{_e(release_note)}</b>\n"
                f"• Lượng Đăng Ký Trước: <b>{_e(prereg)}</b>\n\n"
                f"💡 <i>Khuyến nghị: {_e(game.get('tactical_advice'))}</i>\n\n"
                f"<i>{_e(source_note)}</i>\n"
                f"👉 <a href='{DASHBOARD_URL}'>Xem chi tiết trên Radar Dashboard</a>"
            )
            telegram_ok = self.send_telegram_message(
                bot_token=config["telegram_bot_token"],
                chat_id=config["telegram_chat_id"],
                text=tg_text
            )

        return discord_ok or telegram_ok
