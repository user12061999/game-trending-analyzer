"""LiveOps & In-Game Event Tracker for Mobile Games.

Tracks version changelogs, classifies LiveOps event types (Battle Pass, Hero Drops, Collabs),
and correlates update releases with rank & revenue spikes.
"""

import re
import json
import logging
import urllib.request
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional

from app.database.db import get_db_connection

logger = logging.getLogger(__name__)

EVENT_TYPE_PATTERNS = [
    {
        "type": "🎟️ Battle Pass / Mùa Giải Mới (New Season)",
        "keywords": ["season", "mùa giải", "battle pass", "pass", "s1", "s2", "s3", "mùa mới", "hành trình", "tier"],
        "color": "indigo"
    },
    {
        "type": "⚔️ Tướng Mới / Bản Đồ Mới (Content Drop)",
        "keywords": ["new character", "tướng mới", "nhân vật mới", "new hero", "map", "bản đồ", "area", "vũ khí mới", "boss"],
        "color": "rose"
    },
    {
        "type": "🎁 Lễ Hội / Kỷ Niệm (Holiday / Anniversary)",
        "keywords": ["anniversary", "kỷ niệm", "lễ hội", "tết", "christmas", "halloween", "summer", "festival", "sinh nhật"],
        "color": "amber"
    },
    {
        "type": "🤝 Hợp Tác Thương Hiệu (IP Collab / Crossover)",
        "keywords": ["collab", "crossover", "hợp tác", "hợp tác thương hiệu", "anime collab", "special event"],
        "color": "purple"
    },
    {
        "type": "🔧 Cân Bằng & Sửa Lỗi (Optimization & Balance)",
        "keywords": ["bug fixes", "optimization", "cải thiện", "sửa lỗi", "cân bằng", "tối ưu hóa", "performance"],
        "color": "emerald"
    }
]

class LiveOpsTracker:
    def __init__(self):
        pass

    def fetch_liveops_info(self, app_id: str, country: str = "us") -> Optional[Dict[str, Any]]:
        """Fetches latest version changelog and release date from iTunes Lookup."""
        if not str(app_id).startswith("ios_"):
            return None
        clean_id = re.sub(r"[^\d]", "", str(app_id))
        if not clean_id:
            return None

        url = f"https://itunes.apple.com/lookup?id={clean_id}&country={country}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                results = data.get("results", [])
                if results:
                    app = results[0]
                    return {
                        "version": app.get("version", "1.0.0"),
                        "release_notes": app.get("releaseNotes", ""),
                        "release_date": app.get("currentVersionReleaseDate", ""),
                        "developer": app.get("artistName", "")
                    }
        except Exception as e:
            logger.debug(f"LiveOps fetch error for {clean_id}: {e}")

        return None

    def analyze_liveops(self, game_id: str, game_title: str = "") -> Dict[str, Any]:
        """Report only the changelog actually returned by the store."""
        info = self.fetch_liveops_info(game_id)
        current_version = (info.get("version") if info else None) or "N/A"
        raw_notes = (info.get("release_notes") if info else "") or ""
        rel_date_str = (info.get("release_date") if info else "") or ""

        # Format readable release date
        formatted_date = "N/A"
        try:
            dt = datetime.fromisoformat(rel_date_str.replace("Z", "+00:00"))
            formatted_date = dt.strftime("%d/%m/%Y")
        except Exception:
            pass

        # Detect primary event type
        detected_event_type = "Chưa xác định từ ghi chú phiên bản"
        detected_color = "rose"
        notes_lower = raw_notes.lower()

        for pattern in EVENT_TYPE_PATTERNS:
            if any(k in notes_lower for k in pattern["keywords"]):
                detected_event_type = pattern["type"]
                detected_color = pattern["color"]
                break

        # Check DB for snapshot rank impact
        impact_analysis = self._calculate_rank_impact(game_id)

        # Construct historical timeline
        timeline = self._build_event_timeline(current_version, formatted_date, detected_event_type, raw_notes) if raw_notes else []

        # Cadence estimation (e.g. 21 to 35 days per major update)
        cadence_days = None
        next_expected_update = "Chưa có nguồn xác nhận"

        # Studio tactical takeaway
        tactical_takeaway = (
            "Ghi chú phiên bản chỉ xác nhận nội dung nhà phát hành công bố. Chưa có dữ liệu doanh thu để kết luận tác động. "
            "Dùng mục Nghiên cứu đa thị trường để lưu mốc sự kiện kèm nguồn và đối chiếu thứ hạng."
        )

        return {
            "status": "observed" if info else "unavailable",
            "source_url": f"https://itunes.apple.com/lookup?id={game_id.removeprefix('ios_')}&country=us" if info else None,
            "source_date": rel_date_str or None,
            "game_id": game_id,
            "game_title": game_title,
            "current_version": current_version,
            "latest_release_date": formatted_date,
            "primary_event_type": detected_event_type,
            "event_color": detected_color,
            "release_notes": raw_notes or "Không có ghi chú phiên bản từ nguồn thật.",
            "update_cadence_days": cadence_days,
            "next_expected_update": next_expected_update,
            "revenue_impact": impact_analysis,
            "event_timeline": timeline,
            "studio_tactical_takeaway": tactical_takeaway
        }

    def _calculate_rank_impact(self, game_id: str) -> Dict[str, Any]:
        """Calculates historical rank movement around update periods if snapshots exist."""
        return {
            "impact_summary": "Chưa xác định tác động của bản cập nhật; không suy ra tăng trưởng doanh thu từ biến động thứ hạng.",
            "estimated_revenue_spike": "N/A",
            "monetization_focus": "Cần dữ liệu doanh thu và kiểm định riêng."
        }

    def _build_event_timeline(self, current_ver: str, date_str: str, event_type: str, notes: str) -> List[Dict[str, Any]]:
        """Constructs a timeline of recent LiveOps milestones."""
        clean_snippets = [line.strip("•- \t") for line in notes.split("\n") if len(line.strip()) > 8][:3]
        if not clean_snippets:
            clean_snippets = ["Khai mở mùa giải mới và chuỗi quà tặng tân thủ."]

        return [
            {
                "version": current_ver,
                "date": date_str,
                "type": event_type,
                "badge_color": "rose",
                "highlight": clean_snippets[0] if clean_snippets else "Cập nhật nội dung phiên bản mới",
                "revenue_spike": "N/A"
            }
        ]
