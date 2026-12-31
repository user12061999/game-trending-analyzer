"""Reviewed methodology references; a citation never supplies missing measurements."""

from copy import deepcopy
import json
from pathlib import Path

CATALOG_PATH = Path(__file__).with_name('reference_sources.json')

GAPS = {
    'creative': [
        'Thiếu impressions, clicks, installs và spend theo creative, quốc gia, nền tảng, mạng quảng cáo và kỳ đo.',
        'Chưa có thử nghiệm đối chứng hoặc khoảng tin cậy để kết luận hiệu quả CTR/CVR/CPI của từng mẫu.',
        'Các mạng và thể loại trên thẻ là gợi ý biên tập; chưa xác nhận hiệu quả riêng trên từng mạng.',
    ],
    'blue_ocean': [
        'Chưa có tập đối thủ bao phủ thị trường, phân loại gameplay đã kiểm tra và chuỗi dữ liệu cùng kỳ.',
        'Thiếu nhu cầu người chơi, retention, chi phí UA và doanh thu có phạm vi/nguồn để kiểm định từng ngách.',
        'Ít game trong Top theo dõi hoặc tuổi game không đủ chứng minh thị trường bỏ ngỏ hay đối thủ dễ bị thay thế.',
    ],
}


def reference_context(tool):
    """Read on demand so a reviewed catalog update takes effect without a restart."""
    if tool not in GAPS:
        raise ValueError('Unknown reference tool')
    catalog = json.loads(CATALOG_PATH.read_text(encoding='utf-8'))
    return {
        'evidence_status': 'unverified_hypothesis',
        'benchmark_available': False,
        'measurement_verified_at': None,
        'sources': [deepcopy(source) for source in catalog['sources'] if tool in source['tools']],
        'limitations': list(GAPS[tool]),
        'note': 'Nguồn dưới đây hướng dẫn phương pháp; chưa xác minh hiệu quả từng mẫu hay cơ hội kinh doanh.',
    }
