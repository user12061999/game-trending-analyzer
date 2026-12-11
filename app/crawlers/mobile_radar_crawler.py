"""Mobile Radar Crawler - Tracks Upcoming & Pre-registration Mobile Games (iOS & Android)

Discovers upcoming mobile titles across Vietnam, US, Japan, Korea, and Global markets.
Evaluates competitive threat level and provides strategic market advice for studios.
"""

import json
import logging
import urllib.request
import urllib.parse
from datetime import datetime, date, timezone
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.database.db import save_upcoming_games, get_db_connection

logger = logging.getLogger(__name__)

# Hand-written list of upcoming mobile games. NOT verified data: release dates, hype scores,
# pre-registration counts, threat levels and images (stock photos) were typed in manually and
# may be outdated. Entries are stored with data_source="curated" and labelled in the UI;
# entries whose release date has passed are skipped.
CURATED_UPCOMING_MOBILE_GAMES: List[Dict[str, Any]] = [
    {
        "title": "Monster Hunter Outlanders",
        "developer": "TiMi Studio Group / Capcom",
        "publisher": "Garena / Capcom",
        "platform": "iOS / Android",
        "regions": "Global, VN, US, JP, KR",
        "genre": "Open-World Survival RPG",
        "expected_release_date": "2026-12-15",
        "countdown_days": 42,
        "hype_score": 96,
        "pre_reg_count": "10,000,000+",
        "threat_level": "CRITICAL",
        "target_audience": "Fan cứng săn quái vật Monster Hunter, game thủ yêu thích sinh tồn Co-op & hành động chặt chém AAA.",
        "threat_analysis": "CỰC KỲ NGUY HIỂM: Bom tấn toàn cầu kết hợp giữa Capcom và TiMi. Đồ họa chuẩn Unreal Engine, lối chơi thế giới mở tự do. Game sẽ tạo cơn bão truyền thông khổng lồ, đẩy CPI các kênh TikTok/Facebook Ads lên cao kỷ lục trong tháng phát hành.",
        "tactical_advice": "Tuyệt đối không lên lịch phát hành hoặc chạy chiến dịch User Acquisition (UA) lớn trong vòng 10 ngày quanh thời điểm ra mắt của game này. Nên ra mắt tính năng Co-op hoặc bản cập nhật lớn trước đó 2 tuần để giữ chân người chơi.",
        "icon_url": "https://images.unsplash.com/photo-1542751371-adc38448a05e?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1542751371-adc38448a05e?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://monsterhunteroutlanders.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Palworld Mobile",
        "developer": "Pocketpair / KRAFTON",
        "publisher": "Garena / KRAFTON",
        "platform": "iOS / Android",
        "regions": "Global, VN, US, JP, KR",
        "genre": "Open-World Survival & Monster Catching",
        "expected_release_date": "2027-01-20",
        "countdown_days": 78,
        "hype_score": 95,
        "pre_reg_count": "12,500,000+",
        "threat_level": "CRITICAL",
        "target_audience": "Người chơi yêu thích bắt thú (Pokémon style), xây dựng căn cứ, chế tạo sinh tồn và bắn súng hài hước.",
        "threat_analysis": "CỰC KỲ NGUY HIỂM: Kế thừa hiệu ứng mạng xã hội bùng nổ từ bản PC, bản Mobile do KRAFTON & Garena phát hành tại Đông Nam Á sẽ hút trọn lượng game thủ trẻ và fan sinh tồn thế giới mở.",
        "tactical_advice": "Các game thể loại nông trại, sinh tồn hoặc thẻ tướng bắt pet cần chuẩn bị kịch bản phòng thủ, cập nhật nội dung giải trí nhẹ nhàng, tạo sự kiện cộng đồng gắn kết trước khi Palworld Mobile phủ sóng.",
        "icon_url": "https://images.unsplash.com/photo-1579373903781-fd5c0c30c4cd?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1579373903781-fd5c0c30c4cd?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://www.krafton.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Azur Promilia",
        "developer": "Manjuu Games",
        "publisher": "Manjuu / Yostar",
        "platform": "iOS / Android / PC",
        "regions": "Global, US, JP, KR, VN",
        "genre": "Open-World Fantasy RPG",
        "expected_release_date": "2026-12-28",
        "countdown_days": 55,
        "hype_score": 92,
        "pre_reg_count": "8,000,000+",
        "threat_level": "CRITICAL",
        "target_audience": "Cộng đồng fan Anime/Gacha (Genshin, Honkai, Wuthering Waves) và người chơi thích sinh vật Kibo dễ thương.",
        "threat_analysis": "NGUY HIỂM CAO: Tác phẩm thế hệ mới từ nhà phát triển Azur Lane. Đồ họa anime xuất sắc kết hợp cơ chế nuôi thú, trồng trọt và khám phá bay lượn.",
        "tactical_advice": "Các studio đang vận hành game anime/gacha cần tổ chức banner nhân vật giới hạn hoặc sự kiện kỷ niệm trước tuần phát hành của Azur Promilia để bảo toàn doanh thu IAP.",
        "icon_url": "https://images.unsplash.com/photo-1563089145-599997674d42?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1563089145-599997674d42?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://azurpromilia.manjuu.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Valorant Mobile",
        "developer": "Riot Games",
        "publisher": "Riot Games / Tencent",
        "platform": "iOS / Android",
        "regions": "Global, VN, US, SEA, KR",
        "genre": "Tactical FPS 5v5",
        "expected_release_date": "2027-02-14",
        "countdown_days": 103,
        "hype_score": 98,
        "pre_reg_count": "20,000,000+",
        "threat_level": "CRITICAL",
        "target_audience": "Game thủ Esports bắn súng, fan FPS đối kháng (Free Fire, PUBG Mobile, Call of Duty: Mobile, Tốc Chiến).",
        "threat_analysis": "SIÊU ĐE DỌA TOÀN DIỆN: Đối thủ lớn nhất trong làng game bắn súng di động giai đoạn 2026-2027. Hệ sinh thái giải đấu eSports của Riot sẽ chuyển dịch mạnh sang bản Mobile.",
        "tactical_advice": "Các game bắn súng hiện tại phải tối ưu hóa bộ cài dung lượng thấp, tăng tốc độ ghép trận và củng cố giải đấu phong trào tại các trường đại học/cyber cafe để củng cố tệp người chơi trung thành.",
        "icon_url": "https://images.unsplash.com/photo-1542751110-97427bbecf20?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1542751110-97427bbecf20?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://playvalorant.com",
        "status": "CBT"
    },
    {
        "title": "Strinova Mobile (VNG)",
        "developer": "iDreamSky",
        "publisher": "VNGGames / iDreamSky",
        "platform": "iOS / Android",
        "regions": "VN, SEA, Global",
        "genre": "Anime Tactical Shooter (2D/3D Stringify)",
        "expected_release_date": "2026-11-25",
        "countdown_days": 22,
        "hype_score": 89,
        "pre_reg_count": "3,500,000+",
        "threat_level": "HIGH",
        "target_audience": "Cộng đồng Otaku, game thủ thích bắn súng phong cách Anime biến hình thành dạng giấy mỏng (Stringify).",
        "threat_analysis": "NGUY HIỂM CAO TẠI VIỆT NAM: VNG hậu thuẫn chiến dịch marketing rầm rộ tại thị trường nội địa. Cơ chế biến hình 2D/3D độc nhất vô nhị tạo sức hút truyền thông rất mạnh trên TikTok.",
        "tactical_advice": "Các tựa game bắn súng anime hoặc phong cách Nhật Bản cần chú ý thời điểm tuần phát hành cuối tháng 11, tránh đối đầu trực diện về chi phí quảng cáo hiển thị.",
        "icon_url": "https://images.unsplash.com/photo-1511512578047-dfb367046420?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1511512578047-dfb367046420?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://strinova.vnggames.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "BLEACH: Mirrors High",
        "developer": "Bandai Namco Entertainment",
        "publisher": "Bandai Namco",
        "platform": "iOS / Android",
        "regions": "Global, US, JP, VN",
        "genre": "Anime Action RPG",
        "expected_release_date": "2026-12-05",
        "countdown_days": 32,
        "hype_score": 88,
        "pre_reg_count": "4,200,000+",
        "threat_level": "HIGH",
        "target_audience": "Fan hâm mộ bộ truyện Bleach và thể loại nhập vai hành động chặt chém combo đã tay.",
        "threat_analysis": "Tác giả Tite Kubo trực tiếp tham gia chỉ đạo kịch bản và thiết kế nhân vật, bảo chứng cho chất lượng cốt truyện. Game sẽ chiếm lĩnh vị trí số 1 Top Tải Về tại thị trường Nhật Bản và nhóm fan Anime toàn cầu.",
        "tactical_advice": "Theo dõi phản hồi người chơi trong tuần đầu CBT để đánh giá hệ thống Monetization/Gacha, học hỏi cách tối ưu ASO từ thương hiệu IP Manga lớn.",
        "icon_url": "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://bleach-mh.bn-ent.net",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Free City (Garena)",
        "developer": "Garena Games Online",
        "publisher": "Garena",
        "platform": "iOS / Android",
        "regions": "VN, SEA, Global",
        "genre": "Open-World Action Sandbox (GTA-like)",
        "expected_release_date": "2027-01-08",
        "countdown_days": 66,
        "hype_score": 90,
        "pre_reg_count": "6,000,000+",
        "threat_level": "HIGH",
        "target_audience": "Người chơi yêu thích quậy phá thế giới mở, đua xe đường phố, bắn súng tự do và tương tác xã hội (Roleplay).",
        "threat_analysis": "Garena nhắm thẳng vào phân khúc thế giới mở phong cách GTA Mobile còn đang bỏ ngỏ trên điện thoại. Với năng lực phân phối của Garena tại Việt Nam, đây sẽ là đối thủ hút tệp người chơi Free Fire và GTA San Andreas.",
        "tactical_advice": "Các game nhập vai đô thị hoặc game casual party cần bổ sung thêm chế độ nhiều người chơi tương tác tự do để giữ chân thế hệ Gen Z.",
        "icon_url": "https://images.unsplash.com/photo-1518709268805-4e9042af9f23?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1518709268805-4e9042af9f23?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://garena.vn",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Arknights: Endfield",
        "developer": "Mountain Contour",
        "publisher": "Gryphline / Yostar",
        "platform": "iOS / Android / PC",
        "regions": "Global, US, JP, KR, VN",
        "genre": "3D Real-time Strategy RPG",
        "expected_release_date": "2027-03-01",
        "countdown_days": 118,
        "hype_score": 93,
        "pre_reg_count": "7,500,000+",
        "threat_level": "CRITICAL",
        "target_audience": "Người chơi chiến thuật có chiều sâu, cộng đồng Arknights, game thủ yêu thích cơ chế xây dựng nhà máy tự động hóa (Factorio) kết hợp nhập vai.",
        "threat_analysis": "Sản phẩm chiến lược của Gryphline với tham vọng cạnh tranh với HoYoverse. Lối chơi xây dựng dây chuyền khai khoáng kết hợp combat thời gian thực cực kỳ độc đáo và gây nghiện.",
        "tactical_advice": "Theo dõi sát đợt thử nghiệm kỹ thuật (Technical Test) để bóc tách cơ chế vòng lặp tài nguyên (Economy loop) nhằm ứng dụng vào các dự án SLG/Strategy thế hệ mới.",
        "icon_url": "https://images.unsplash.com/photo-1578632767115-351597cf2477?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1578632767115-351597cf2477?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://endfield.gryphline.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Ghost Soul M: Vùng Đất Linh Hồn",
        "developer": "Mgame Corporation",
        "publisher": "VTC Mobile",
        "platform": "iOS / Android",
        "regions": "VN, SEA",
        "genre": "Side-scrolling MMORPG Hoài Niệm",
        "expected_release_date": "2026-11-18",
        "countdown_days": 15,
        "hype_score": 82,
        "pre_reg_count": "800,000+",
        "threat_level": "MEDIUM",
        "target_audience": "Thế hệ game thủ 8x 9x yêu thích MapleStory, Ghost Online phong cách màn hình ngang 2D.",
        "threat_analysis": "Đe dọa tầm trung phân khúc game MMORPG hoài niệm tại thị trường Việt Nam. Khai thác sâu yếu tố cộng đồng bang hội và nostalgia.",
        "tactical_advice": "Tận dụng các kênh cộng đồng hoài niệm để kéo tệp người chơi MapleStory/Ghost Online nếu studio bạn có sản phẩm casual 2D tương đồng.",
        "icon_url": "https://images.unsplash.com/photo-1550745165-9bc0b252726f?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1550745165-9bc0b252726f?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://vtcmobile.vn",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Persona 5: The Phantom X",
        "developer": "Black Wings Game Studio",
        "publisher": "SEGA / Perfect World Games",
        "platform": "iOS / Android / PC",
        "regions": "Global, US, JP, KR, SEA",
        "genre": "Turn-based JRPG / High School Sim",
        "expected_release_date": "2026-12-10",
        "countdown_days": 37,
        "hype_score": 91,
        "pre_reg_count": "5,800,000+",
        "threat_level": "HIGH",
        "target_audience": "Cộng đồng fan series Persona, game thủ JRPG yêu thích nhạc Jazz thời thượng và cốt truyện phá án học đường Tokyo.",
        "threat_analysis": "Được giám sát trực tiếp bởi ATLUS. Lối chơi đánh theo lượt chuẩn mực kết hợp mô phỏng cuộc sống học sinh. Game sẽ thâu tóm dòng game Turn-based RPG trong quý 4.",
        "tactical_advice": "Các game thẻ tướng turn-based nên chuẩn bị bản update tối ưu UI/UX hiện đại hơn, tránh để phong cách nghệ thuật Acid Jazz của Persona làm lu mờ.",
        "icon_url": "https://images.unsplash.com/photo-1534423861386-85a16f5d13fd?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1534423861386-85a16f5d13fd?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://p5x.perfectworld.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "The Division Resurgence",
        "developer": "Ubisoft",
        "publisher": "Ubisoft / Level Infinite",
        "platform": "iOS / Android",
        "regions": "Global, US, VN, KR, JP",
        "genre": "Looter Shooter RPG Thế Giới Mở",
        "expected_release_date": "2027-01-15",
        "countdown_days": 73,
        "hype_score": 87,
        "pre_reg_count": "5,000,000+",
        "threat_level": "HIGH",
        "target_audience": "Người chơi yêu thích bắn súng bọc lót chiến thuật (Cover shooter), cày đồ nâng cấp trang bị (Looter shooter) bối cảnh New York đổ nát.",
        "threat_analysis": "Chất lượng đồ họa ngang ngửa console, cốt truyện mở rộng từ The Division 1 & 2. Cạnh tranh mạnh với các dòng game hành động bắn súng sinh tồn góc nhìn thứ 3.",
        "tactical_advice": "Tập trung khai thác yếu tố PvP nhanh, nhẹ máy cho game của bạn, vì Division Resurgence đòi hỏi cấu hình máy khá nặng.",
        "icon_url": "https://images.unsplash.com/photo-1509198397868-475647b2a1e5?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1509198397868-475647b2a1e5?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://thedivisionresurgence.com",
        "status": "PRE_REGISTRATION"
    },
    {
        "title": "Ananta (Project Mugen)",
        "developer": "Naked Rain",
        "publisher": "NetEase Games",
        "platform": "iOS / Android / PC",
        "regions": "Global, US, JP, KR, VN",
        "genre": "Urban Open-World Action RPG",
        "expected_release_date": "2027-02-28",
        "countdown_days": 117,
        "hype_score": 94,
        "pre_reg_count": "9,000,000+",
        "threat_level": "CRITICAL",
        "target_audience": "Game thủ yêu thích bối cảnh thành phố hiện đại anime, cơ chế đu dây tự do kiểu Spider-Man và tương tác lái xe thể thao.",
        "threat_analysis": "Dự án đầu tư trọng điểm của NetEase nhằm soán ngôi Zenless Zone Zero và Genshin Impact. Sức ép cạnh tranh rất lớn lên toàn bộ phân khúc game gacha nhập vai thế giới mở.",
        "tactical_advice": "Đẩy mạnh các bản cập nhật cốt truyện và phong cách gameplay mới lạ trước quý 1/2027 để phòng ngừa tệp người chơi bị hút sang Ananta.",
        "icon_url": "https://images.unsplash.com/photo-1514565131-fce0801e5785?w=200&auto=format&fit=crop&q=80",
        "banner_url": "https://images.unsplash.com/photo-1514565131-fce0801e5785?w=800&auto=format&fit=crop&q=80",
        "store_url": "https://ananta.neteasegames.com",
        "status": "PRE_REGISTRATION"
    }
]

class MobileRadarCrawler:
    """Manages mobile pre-registration and upcoming game radar intelligence."""

    def __init__(self):
        self.curated_games = CURATED_UPCOMING_MOBILE_GAMES

    @staticmethod
    def _release_date(value: Any) -> Optional[date]:
        """Parse a radar date without silently treating malformed data as current."""
        if not value:
            return None
        try:
            text = str(value).strip()
            if len(text) == 10:
                return date.fromisoformat(text)
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _normalized_url(value: Any) -> str:
        """Return a stable URL identity while ignoring tracking query parameters."""
        if not value:
            return ""
        try:
            parsed = urlsplit(str(value).strip())
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return ""
            query = urlencode(sorted(
                (key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True)
                if key.lower() not in {"fbclid", "gclid", "ref"} and not key.lower().startswith("utm_")
            ))
            return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), query, ""))
        except ValueError:
            return ""

    @classmethod
    def _identity_keys(cls, game: Dict[str, Any]) -> set[tuple[str, ...]]:
        """Build title and store identities used to deduplicate regional discoveries."""
        title = " ".join(str(game.get("title") or "").casefold().split())
        keys: set[tuple[str, ...]] = set()
        if title:
            # A single title can be returned for multiple regional/platform queries.
            # Keep one radar card and let the first source retain its provenance.
            keys.add(("title", title))
        store_url = cls._normalized_url(game.get("store_url"))
        if store_url:
            keys.add(("url", store_url))
        return keys

    @classmethod
    def _append_unique(cls, games: List[Dict[str, Any]], candidate: Dict[str, Any], seen: set[tuple[str, ...]]) -> bool:
        """Append a candidate only when neither its title nor source URL was seen."""
        keys = cls._identity_keys(candidate)
        if not keys or keys & seen:
            return False
        games.append(candidate)
        seen.update(keys)
        return True

    def crawl_app_store_preorders(self, countries: List[str] = None) -> List[Dict[str, Any]]:
        """Scrapes Apple App Store search for active pre-order games with future release dates."""
        if countries is None:
            countries = ["us", "vn", "jp", "kr"]

        discovered: List[Dict[str, Any]] = []
        now = datetime.now(timezone.utc)
        search_terms = ["pre order game", "preregister game", "rpg upcoming"]

        for country in countries:
            for term in search_terms:
                try:
                    url = f"https://itunes.apple.com/search?term={urllib.parse.quote(term)}&country={country}&media=software&entity=software&limit=25"
                    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        results = data.get("results", [])
                        for item in results:
                            rel_str = item.get("releaseDate")
                            if not rel_str:
                                continue
                            try:
                                rel_dt = datetime.fromisoformat(rel_str.replace("Z", "+00:00"))
                                if rel_dt > now:
                                    days_left = max(1, (rel_dt - now).days)
                                    title = item.get("trackName", "")
                                    dev = item.get("artistName", "")
                                    genre = item.get("primaryGenreName", "Games")
                                    icon = item.get("artworkUrl512") or item.get("artworkUrl100", "")
                                    store = item.get("trackViewUrl", "")

                                    discovered.append({
                                        "title": title,
                                        "developer": dev,
                                        "publisher": dev,
                                        "platform": "iOS",
                                        "regions": country.upper(),
                                        "genre": genre,
                                        "expected_release_date": rel_dt.strftime("%Y-%m-%d"),
                                        "countdown_days": days_left,
                                        # No hype / pre-reg numbers are available from the App Store API
                                        "hype_score": None,
                                        "pre_reg_count": "Đang mở Pre-Order (App Store)",
                                        "threat_level": "MEDIUM",
                                        "data_source": "app_store_live",
                                        "target_audience": f"Game thủ {genre} trên nền tảng iOS tại thị trường {country.upper()}.",
                                        "threat_analysis": f"Tựa game mới mở Pre-order chính thức trên Apple App Store. Ngày dự kiến ra mắt: {rel_dt.strftime('%d/%m/%Y')}.",
                                        "tactical_advice": "Theo dõi thứ hạng Pre-order trên App Store để đánh giá độ chịu chi UA của nhà phát hành.",
                                        "icon_url": icon,
                                        "banner_url": icon,
                                        "store_url": store,
                                        "status": "PRE_REGISTRATION"
                                    })
                            except Exception:
                                continue
                except Exception as e:
                    logger.debug(f"App store pre-order query error for {country} '{term}': {e}")

        return discovered

    def run_radar_update(self) -> Dict[str, Any]:
        """Collects curated radar titles + live App Store pre-orders and saves them into database."""
        all_games = []
        seen_keys: set[tuple[str, ...]] = set()

        # 1. Update countdowns for curated titles
        today = date.today()
        skipped_past = 0
        skipped_invalid = 0
        skipped_duplicates = 0
        for g in self.curated_games:
            item = dict(g)
            item["data_source"] = "curated"
            exp_date = self._release_date(item.get("expected_release_date"))
            if item.get("expected_release_date") and exp_date is None:
                skipped_invalid += 1
                logger.warning("Skipping radar entry with invalid release date: %s", item.get("title", "(untitled)"))
                continue
            try:
                if exp_date is not None:
                    days_left = (exp_date - today).days
                    if days_left < 0:
                        skipped_past += 1
                        continue
                    item["countdown_days"] = days_left
            except (TypeError, ValueError):
                skipped_invalid += 1
                continue
            if not item.get("title"):
                skipped_invalid += 1
                continue
            if not self._append_unique(all_games, item, seen_keys):
                skipped_duplicates += 1
            continue

        # 2. Append live discovered App Store pre-orders
        live_skipped_invalid = 0
        live_skipped_duplicates = 0
        try:
            live_preorders = self.crawl_app_store_preorders(countries=["us", "vn"])
            for live_g in live_preorders:
                exp_date = self._release_date(live_g.get("expected_release_date"))
                if not live_g.get("title") or exp_date is None or exp_date < today:
                    live_skipped_invalid += 1
                    continue
                live_g = dict(live_g)
                live_g["countdown_days"] = max(0, (exp_date - today).days)
                if not self._append_unique(all_games, live_g, seen_keys):
                    live_skipped_duplicates += 1
        except Exception as e:
            logger.warning(f"Error fetching live pre-orders: {e}")

        # 3. Save into SQLite
        save_upcoming_games(all_games)
        logger.info(f"Successfully synchronized {len(all_games)} upcoming mobile games to Radar database.")
        conn = get_db_connection()
        try:
            conn.execute("INSERT INTO radar_refresh_runs(finished_at,total_games) VALUES (?,?)",
                         (datetime.now().isoformat(timespec="seconds"), len(all_games)))
            conn.commit()
        finally:
            conn.close()

        return {
            "total_games": len(all_games),
            "critical_count": sum(1 for g in all_games if g.get("threat_level") == "CRITICAL"),
            "high_count": sum(1 for g in all_games if g.get("threat_level") == "HIGH"),
            "medium_count": sum(1 for g in all_games if g.get("threat_level") == "MEDIUM"),
            "curated_count": sum(1 for g in all_games if g.get("data_source") == "curated"),
            "live_count": sum(1 for g in all_games if g.get("data_source") == "app_store_live"),
            "curated_skipped_released": skipped_past,
            "curated_skipped_invalid": skipped_invalid,
            "curated_skipped_duplicates": skipped_duplicates,
            "live_skipped_invalid": live_skipped_invalid,
            "live_skipped_duplicates": live_skipped_duplicates,
            "status": "success"
        }
