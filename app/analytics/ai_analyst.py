"""AI Game Deconstructor & Market Analyst integrating Google Gemini and Expert Knowledge."""

import json
import logging
from urllib.parse import urlparse
from typing import Dict, Any, Optional
from app.notifications.notifier import AlertNotifier
from app.analytics import gemini_client

logger = logging.getLogger(__name__)


class AIAnalyst:
    def __init__(self):
        self.notifier = AlertNotifier()

    def get_api_key(self) -> str:
        """Retrieves Gemini API Key from config if set."""
        return gemini_client.resolve_gemini_key()

    def save_api_key(self, api_key: str) -> bool:
        """Saves Gemini API Key to config."""
        cfg = self.notifier.get_config()
        cfg["gemini_api_key"] = api_key.strip()
        self.notifier.save_config(cfg)
        return True

    def analyze_game(self, game_data: Dict[str, Any], custom_api_key: Optional[str] = None) -> Dict[str, Any]:
        """
        Deconstructs a game's design, monetization, and market positioning.
        Uses Gemini API if key is present; otherwise falls back to the Expert Heuristic Engine.
        """
        api_key = gemini_client.resolve_gemini_key(custom_api_key)

        if api_key:
            try:
                gemini_result = self._call_gemini_api(game_data, api_key)
                if gemini_result:
                    return {
                        "source": "gemini",
                        "model": gemini_client.model_label(),
                        "status": "success",
                        "analysis": gemini_result,
                        **self._evidence_notes(game_data, gemini_result)
                    }
            except Exception as e:
                logger.warning(f"Gemini API call failed, falling back to heuristic analyst: {e}")

        # Fallback to Expert Heuristic Engine
        heuristic_result = self._generate_heuristic_deconstruction(game_data)
        return {
            "source": "expert-heuristic-engine",
            "status": "success",
            "note": "Phân tích tự động bằng Hệ tri thức Game Market Radar (Nhập Gemini API Key trong Cài đặt để kích hoạt phân tích LLM sâu hơn).",
            "analysis": heuristic_result,
            **self._evidence_notes(game_data, heuristic_result)
        }

    @staticmethod
    def _evidence_notes(game_data, analysis):
        url = game_data.get("source_url") or game_data.get("store_url") or ""
        if urlparse(url).scheme not in ("https", "http"):
            url = ""
        evidence = [{"id": "snapshot", "classification": "observation",
                     "text": f"{game_data.get('title', '')} · {game_data.get('platform', '')}/{game_data.get('country', '')}/{game_data.get('ranking_type', '')} · vị trí {game_data.get('rank', 'N/A')} · ngày {game_data.get('snapshot_date', 'N/A')} · nguồn {game_data.get('rank_source', 'unknown')}",
                     "source_url": url}]
        return {"evidence": evidence, "claims": [
            {"section": key, "text": value, "classification": "hypothesis", "context_evidence_ids": ["snapshot"],
             "note": "Snapshot xác minh bối cảnh dữ liệu; chưa chứng minh gameplay, chân dung người chơi hay nguyên nhân thành công."}
            for key, value in analysis.items()],
            "evidence_note": "Các nhận định thiết kế là giả thuyết. Kiểm chứng bằng gameplay, tài liệu nhà phát hành và nghiên cứu người chơi trước khi quyết định."}

    def _call_gemini_api(self, game_data: Dict[str, Any], api_key: str) -> Optional[Dict[str, Any]]:
        """Calls Google Gemini API for custom deep game analysis."""
        title = game_data.get("title", "Game")
        developer = game_data.get("developer", "Studio")
        genre = game_data.get("genre", "Game")
        platform = game_data.get("platform", "Mobile / PC")
        rank = game_data.get("rank", 1)
        price = game_data.get("price", "Free")
        est_rev = game_data.get("estimated_revenue_monthly_formatted", "N/A")
        downloads = game_data.get("estimated_downloads_formatted", game_data.get("estimated_downloads", "N/A"))

        prompt = f"""
Bạn là một Giám Đốc Sản Phẩm Game (Game Product Director) và Chuyên Gia Phân Tích Kinh Tế Game (Game Monetization Expert) dày dạn kinh nghiệm.
Hãy bóc tách và phân tích chuyên sâu tựa game sau:
- Tên Game: {title}
- Nhà phát triển: {developer}
- Thể loại: {genre}
- Nền tảng: {platform}
- Vị trí ghi nhận: #{rank} · Nguồn: {game_data.get('rank_source', 'unknown')} · {game_data.get('country', '')}/{game_data.get('ranking_type', '')}
- Giá bán / Mô hình: {price}
- Doanh thu tháng ước tính: {est_rev}
- Lượt tải / Người chơi: {downloads}

Hãy trả về kết quả dưới định dạng JSON với các trường sau (viết bằng Tiếng Việt súc tích, chuyên nghiệp):
Chỉ có dữ liệu bối cảnh nêu trên. Mọi nhận định gameplay, kiếm tiền, người chơi và nguyên nhân tăng trưởng phải được diễn đạt là giả thuyết cần kiểm chứng. Không tự tạo nguồn, số liệu hoặc khẳng định đã khảo sát gameplay.
{{
  "core_loop": "Mô tả vòng lặp trải nghiệm cốt lõi (Core Gameplay Loop: Hành động -> Phần thưởng -> Nâng cấp -> Thử thách mới) và cơ chế Retention giữ chân người chơi.",
  "monetization": "Bóc tách chi tiết mô hình kinh doanh & cơ chế kiếm tiền (Gacha, Battle Pass, IAP gói nạp giới hạn giờ, Rewarded Ads, Cosmetic skins, hoặc Pity system).",
  "player_persona": "Chân dung người chơi mục tiêu (Target Audience, độ tuổi, tâm lý: Thích tranh đấu Hardcore, Casual thư giãn hay Thích sưu tập).",
  "competitive_edge": "Điểm khác biệt cốt lõi hoặc cải tiến giúp tựa game này vượt trội hơn các đối thủ cùng phân khúc.",
  "actionable_takeaways": "3 bài học đắt giá nhất dành cho Game Developer / Studio Việt Nam hoặc Indie Dev có thể học hỏi và áp dụng vào game của mình."
}}
Chỉ trả về JSON thuần túy, không kèm markdown code block (không cần ```json).
"""
        return gemini_client.generate_json(prompt, api_key, timeout=20, temperature=0.4)

    def _generate_heuristic_deconstruction(self, game_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generates domain-expert teardown based on genre, platform and economics."""
        title = game_data.get("title", "Game")
        genre = (game_data.get("genre") or "").lower()
        platform = (game_data.get("platform") or "").lower()
        is_pc = "pc" in platform
        price = game_data.get("price", "Free")
        is_f2p = price.lower() == "free"

        # 1. Core loop breakdown
        if "rpg" in genre or "role playing" in genre:
            core_loop = (
                "Vòng lặp cốt lõi: Vượt ải / Hoàn thành nhiệm vụ cốt truyện ➔ Thu thập tài nguyên & phôi tướng ➔ "
                "Cường hóa chỉ số (Trang bị, Thức tỉnh, Tẩy luyện) ➔ Thử thách Boss hầm ngục và leo Top PvP xếp hạng. "
                "Cơ chế giữ chân dựa trên FOMO (sự kiện giới hạn ngày), phần thưởng tích lũy AFK và bang hội guild chiến."
            )
            monetization = (
                "Hệ thống Kiếm tiền: Mô hình Gacha kết hợp Gói nạp định kỳ. Doanh thu chính đến từ Banner tướng giới hạn (Limited Banner) "
                "với cơ chế bảo hiểm (Pity System), Thẻ tháng (Monthly Card với ROI cao), Battle Pass theo mùa và gói nạp tăng tốc tiến trình."
            )
            player_persona = "Người chơi Mid-core đến Hardcore, độ tuổi 18-35. Thích cảm giác thăng tiến sức mạnh, sưu tập nhân vật và ganh đua thứ hạng PvP."
        elif "strategy" in genre or "chiến thuật" in genre:
            core_loop = (
                "Vòng lặp cốt lõi: Khai thác tài nguyên nội thành ➔ Chiêu mộ quân đội & Nghiên cứu công nghệ ➔ "
                "Mở rộng bản đồ thế giới (Map Control) ➔ Tham gia Liên minh liên chiến giành lãnh thổ trung tâm. "
                "Tính năng mạng xã hội và tình anh em bang hội là động lực giữ chân mạnh mẽ nhất."
            )
            monetization = (
                "Hệ thống Kiếm tiền: Doanh thu dựa vào nhóm người chơi bạo chi (Whales). Bán gói nạp tăng tốc xây dựng/huấn luyện lính, "
                "bảo hiểm hòa bình (Peace Shield), tài nguyên khẩn cấp và các sự kiện đua top liên server với giải thưởng độc quyền."
            )
            player_persona = "Người chơi từ 22-45 tuổi, có thu nhập ổn định và thời gian online rải rác. Thích tư duy lãnh đạo, quản trị tài nguyên và sức mạnh chính trị liên minh."
        elif "action" in genre or "shooter" in genre or "moba" in genre or "battle royale" in genre:
            core_loop = (
                "Vòng lặp cốt lõi: Tham gia trận đấu đối kháng (10-25 phút) ➔ Thể hiện kỹ năng cá nhân & phối hợp đồng đội ➔ "
                "Nhận điểm xếp hạng Rank & Tiền tệ sự kiện ➔ Mở khóa ngoại trang biểu cảm và nâng bậc mùa giải."
            )
            monetization = (
                "Hệ thống Kiếm tiền: Công bằng tuyệt đối (Fair-play F2P), không bán chỉ số sức mạnh (Pay-to-Win). Doanh thu bùng nổ từ Battle Pass mùa, "
                "Trang phục nhân vật/vũ khí độ hiếm cao (Legendary/Mythic skins) kết hợp vòng quay may mắn (Lucky Wheel/Gacha skins)."
            )
            player_persona = "Thế hệ Gen Z & Millennials (15-28 tuổi). Đòi hỏi tính cạnh tranh cao, thích thể hiện phong cách cá nhân và chơi cùng bạn bè."
        elif "casual" in genre or "puzzle" in genre:
            core_loop = (
                "Vòng lặp cốt lõi: Giải đố màn chơi ngắn (1-3 phút) ➔ Tích lũy sao/điểm tiến trình ➔ "
                "Trang trí không gian / Nâng cấp cốt truyện phụ ➔ Nhận chuỗi thắng (Win Streak) và leo bảng xếp hạng bạn bè."
            )
            monetization = (
                "Hệ thống Kiếm tiền: Hybrid-Monetization (Kết hợp IAP và Quảng cáo). Bán thêm lượt đi (+5 Moves) khi suýt thua, "
                "Bình máu/Lượt chơi (Lives), và Quảng cáo nhận thưởng (Rewarded Video) để nhận trợ giúp."
            )
            player_persona = "Đại chúng (Casual Gamers), tỷ lệ nữ giới cao (25-50 tuổi). Chơi để giải tỏa căng thẳng trong các khoảng thời gian trống."
        else:
            core_loop = (
                f"Vòng lặp cốt lõi của {title}: Khởi động thử thách ➔ Thu thập kinh nghiệm & mở khóa vật phẩm ➔ Tùy biến lối chơi ➔ Đạt thành tựu mới. "
                "Game tạo nhịp độ cuốn hút nhờ cơ chế khen thưởng vi mô (micro-rewards) liên tục."
            )
            monetization = (
                "Hệ thống Kiếm tiền: " + ("Bán bản quyền một lần (Buy-to-Play) kèm DLC/Gói nội dung mở rộng." if not is_f2p else "Mô hình Free-to-Play hỗ trợ IAP vật phẩm tiện ích và trang phục làm đẹp.")
            )
            player_persona = "Cộng đồng đam mê trải nghiệm sáng tạo, thích khám phá cơ chế gameplay mới lạ và lối chơi giàu chiều sâu."

        competitive_edge = (
            f"Lợi thế cạnh tranh: {title} thành công nhờ tối ưu hóa trải nghiệm người dùng (UX) mượt mà, "
            f"tần suất cập nhật Live-Ops sự kiện đều đặn và cân bằng tốt giữa trải nghiệm người chơi miễn phí với người nạp tiền."
        )

        actionable_takeaways = [
            "1. Tối ưu First-Time User Experience (FTUE): Đưa người chơi vào 'vùng khoái cảm' (Flow State) ngay trong 60 giây đầu tiên.",
            "2. Thiết kế Battle Pass có giá trị cảm nhận cao: Tạo lộ trình nhận quà liên tục để biến người chơi F2P thành người nạp gói đầu tiên (First-time Conversion).",
            "3. Live-Ops linh hoạt: Duy trì chu kỳ sự kiện hàng tuần với các nhiệm vụ gắn liền cộng đồng để chống tụt giảm Retention D7 và D30."
        ]

        return {
            "core_loop": core_loop,
            "monetization": monetization,
            "player_persona": player_persona,
            "competitive_edge": competitive_edge,
            "actionable_takeaways": "\n".join(actionable_takeaways)
        }
