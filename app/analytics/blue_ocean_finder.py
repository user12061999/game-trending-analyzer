"""Design hypotheses with explicit evidence gaps and reviewed methodology links."""

from copy import deepcopy
from typing import Any, Dict, List, Optional

from app.analytics.reference_sources import reference_context

# Editorial concepts only. No competition, revenue, CPI or demand measurements exist.
MARKET_NICHES_DATABASE = [
    {
        'id': 'cozy_farming_roguelike',
        'name': 'Cozy Farming Sim x Roguelike (Nông trại kết hợp hầm ngục)',
        'target_audience': 'Giả thuyết: người thích mô phỏng nông trại và khám phá nhẹ nhàng.',
        'recommended_studio_pitch': 'Thử prototype trồng trọt ban ngày, khám phá ban đêm; phỏng vấn và đo thử mức quan tâm trước khi chọn quy mô.',
    },
    {
        'id': 'southeast_asia_myth_rpg',
        'name': 'Southeast Asian Myth RPG (Nhập vai thần thoại Đông Nam Á)',
        'target_audience': 'Giả thuyết: người chơi quan tâm truyện dân gian và văn hóa địa phương.',
        'recommended_studio_pitch': 'Thử một màn nhập vai lấy cảm hứng từ truyện dân gian; kiểm tra mức hấp dẫn, độ chính xác văn hóa và chi phí nội dung.',
    },
    {
        'id': 'casual_party_pvp_1min',
        'name': 'Casual 1-Minute Party PvP (Đấu trường bạn bè một phút)',
        'target_audience': 'Giả thuyết: nhóm bạn muốn chơi các trận ngắn cùng nhau.',
        'recommended_studio_pitch': 'Thử trận đối kháng vui một phút; đo thời lượng phù hợp, khả năng mời bạn và chi phí mạng.',
    },
    {
        'id': 'idle_merge_tower_defense',
        'name': 'Idle Merge Tower Defense (Ghép vật phẩm và thủ thành)',
        'target_audience': 'Giả thuyết: người chơi thích thao tác ghép và quyết định chiến thuật.',
        'recommended_studio_pitch': 'Prototype kéo thả ghép trụ; đo khả năng hiểu luật, quay lại chơi và mức độ thú vị của lựa chọn chiến thuật.',
    },
    {
        'id': 'three_kingdoms_slg_4x',
        'name': 'Tam Quốc SLG 4X (Chiến thuật xây thành)',
        'target_audience': 'Giả thuyết: người yêu thích chiến thuật và bối cảnh Tam Quốc.',
        'recommended_studio_pitch': 'Lập tập đối thủ cùng thị trường, khảo sát điểm khác biệt và dự toán vận hành trước khi thử prototype.',
    },
    {
        'id': 'anime_open_world_gacha',
        'name': 'Anime Open-World Gacha (Thế giới mở anime)',
        'target_audience': 'Giả thuyết: người thích khám phá thế giới và sưu tầm nhân vật anime.',
        'recommended_studio_pitch': 'Thử một khu vực nhỏ để ước lượng công sức sản xuất và kiểm tra mức quan tâm; chưa kết luận khả năng cạnh tranh.',
    },
]


class BlueOceanFinder:
    """Expose an unverified concept library without inventing market conclusions."""

    def __init__(self):
        self.niches = [
            {**niche, 'classification': 'UNVERIFIED',
             'classification_label': 'Giả thuyết chưa kiểm chứng',
             'competition_index': None, 'revenue_potential': None, 'cpi_estimate': 'N/A',
             'development_effort': 'Cần lập dự toán riêng',
             'market_gap_analysis': 'Cần dữ liệu đối thủ, nhu cầu người chơi và thử nghiệm để đánh giá giả thuyết này.',
             'source_url': None, 'last_verified_at': None,
             'data_source': 'reference_template', 'evidence_status': 'unverified_hypothesis'}
            for niche in MARKET_NICHES_DATABASE
        ]
        self.aging_monopolies = []

    def get_reference_context(self):
        return reference_context('blue_ocean')

    def get_market_niches(self, classification: Optional[str] = None) -> List[Dict[str, Any]]:
        results = self.niches
        if classification and classification.lower() != 'all':
            results = [niche for niche in results if niche['classification'].lower() == classification.lower()]
        return deepcopy(results)

    def get_aging_monopolies(self) -> List[Dict[str, Any]]:
        return []

    def get_market_overview_stats(self) -> Dict[str, Any]:
        return {
            'total_niches_analyzed': 0,
            'total_hypotheses': len(self.niches),
            'unverified_count': len(self.niches),
            'verified_niches_count': 0,
            'blue_oceans_count': 0,
            'golden_niches_count': 0,
            'red_oceans_danger_count': 0,
            'aging_monopolies_count': 0,
            'top_recommended_niche': None,
            'data_source': 'reference_template',
        }
