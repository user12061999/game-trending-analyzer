"""Daily Radar text is a rendering of one filtered observation, not a fresh query."""

from codecs import BOM_UTF8
from datetime import timedelta

from app.analytics.opportunity_radar import daily_brief, save_morning_report
from app.analytics.research_picks import research_picks
from app.analytics.segments import set_segments
from app.services.chart_sources import record_chart_run
from tests.conftest import make_record


def _radar(day, **options):
    return research_picks(day, include_opportunities=True, **options)['opportunities']


def test_brief_keeps_the_filtered_observation_and_its_plan(insert, today):
    insert([make_record('a', rank, today - timedelta(days=age), country='vn', title='Tên\r\ntrò chơi')
            for age, rank in [(7, 30), (6, 20), (1, 14), (0, 2)]] +
           [make_record('b', 3, today, country='vn', title='Merge'), make_record('c', 5, today)])
    set_segments('a', ['Merge'], [])
    filters = dict(country='vn', signal='surge', mechanic='Merge')
    radar = _radar(today, **filters, curated_only=True, capacity=3, estimates={'mobile_appstore:a': 4})
    card, = radar['items']
    plan = card['five_day_plan']
    # A subsequent edit must not change an open report or the evidence being downloaded.
    set_segments('a', ['Sort'], [])
    report = daily_brief(radar, **filters)
    assert 'VN · Tăng mạnh · Merge · Chỉ nhãn đã duyệt' in report
    assert '1/2 game Top 50' in report and '1/1 tăng' in report
    assert 'Tên trò chơi · iOS / VN / Doanh thu · hạng 2, tăng 12 bậc · Nhãn đã lưu' in report
    assert '30 → 20 → — → — → — → — → 14 → 2' in report
    assert f"Hạng từ {today - timedelta(days=7)} đến {today}" in report
    assert '3/7 lượt ghi nhận' in report and '4/3 ngày công theo game dẫn đầu' in report
    assert 'Cần giảm phạm vi' in report and 'Chỉ thử bản A' in report
    assert all(card[key] in report for key in ('metric', 'scope', 'next_step', 'experiment'))
    assert all(plan[key] in report for key in ('title', 'reason', 'difficulty', 'constraint', 'measurement'))
    assert all(f"Ngày {s['day']} · {s['title']} — {s['task']}" in report for s in plan['days'])
    assert all(limit in report for limit in card['density']['limits'])


def test_daily_file_uses_default_scope_and_displays_the_reference_limit(insert, today, temp_db):
    insert([make_record(str(i), i + 8 * age, today - timedelta(days=age), title=f'Merge {i}')
            for i in range(1, 6) for age in ([0, 1] if i < 5 else [0])])
    path = save_morning_report(today)
    assert path == temp_db.parent / 'opportunities' / f'{today}.txt'
    assert path.read_bytes().startswith(BOM_UTF8)
    report = path.read_text(encoding='utf-8-sig')
    assert report == daily_brief(_radar(today))
    assert 'Mọi thị trường · Mọi tín hiệu · Mọi cơ chế · Gồm cả nhãn suy đoán' in report
    assert 'Cả nhóm · 5 game' in report and '4 game khớp bộ lọc · 8/28' in report
    assert '3 game tham khảo' in report and report.count('Suy đoán từ tên') == 3
    assert '5 ngày công mỗi prototype' in report and 'khả thi tạm tính 12/25' in report
    assert 'Điều chỉnh theo đội' not in report


def test_empty_brief_distinguishes_absent_charts_previous_day_and_unreviewed_labels(insert, today):
    empty = daily_brief(_radar(today))
    assert 'Chưa có bảng xếp hạng' in empty and '0/0' not in empty
    yesterday = today - timedelta(days=1)
    insert([make_record('a', 2, today)])
    missing = daily_brief(_radar(today))
    assert f'Thiếu bảng ngày {yesterday}' in missing and 'Chưa đủ tín hiệu' in missing
    insert([make_record('a', 20, yesterday)])
    strict = daily_brief(_radar(today, curated_only=True))
    assert 'Chỉ nhãn đã duyệt' in strict and '0/1 game Top 50' in strict
    assert 'Thiếu bảng ngày' not in strict and 'Ngày 1 ·' not in strict


def test_team_adjustments_show_actual_denominators_and_minimum(insert, today):
    insert([make_record('a', 1 + 8 * age, today - timedelta(days=age)) for age in (0, 1)])
    rounds = [dict(idea_id=i, met=True, effort=dict(actual=1), cost=dict(actual=10 if i == 1 else None))
              for i in range(3)]
    radar = _radar(today, use_team_history=True, team_rounds={'Puzzle': rounds}, cost_limit=9.50,
                   mechanic_estimates={'Puzzle': 4, 'unrelated_private_estimate': 9999})
    card, = radar['items']
    report = daily_brief(radar)
    assert f"1. Puzzle · {card['priority_score']}/100" in report
    assert f"Điểm gốc {card['score']} · Điều chỉnh theo đội +5 điểm" in report
    assert 'Đạt KPI · 3/3 vòng · +4 điểm' in report and 'ít nhất 3 vòng' in report
    assert '9.50 USD · 0/1 vòng · chưa đủ mẫu' in report and '4/5 ngày công theo cơ chế' in report
    assert 'unrelated_private_estimate' not in report and '9999' not in report
    assert 'Điều chỉnh theo đội' not in save_morning_report(today).read_text(encoding='utf-8-sig')


def test_provider_change_omits_stale_ranks_and_internal_feed_details(insert, today):
    for age, rank in [(7, 9), (2, 8), (1, 7), (0, 1)]:
        rows = [dict(make_record('g' if i == rank else f'other{i}', i, today - timedelta(days=age),
                                 platform='mobile_googleplay', ranking_type='external_top_free', title='Merge'),
                     rank_source='external_chart', source_query='internal-name',
                     source_url='https://example.test?token=private') for i in range(1, 11)]
        insert(rows)
        record_chart_run(rows, 'mobile_googleplay', 'us', 'external_top_free', 10, source_name='android_feed',
                         config_hash='old-config' if age >= 2 else 'current-config')
    report = daily_brief(_radar(today))
    assert 'So với 7 ngày trước thiếu mốc' in report
    assert '— → — → — → — → — → — → 7 → 1' in report
    assert all(value not in report for value in ('internal-name', 'private', 'android_feed', 'current-config'))


def test_new_entry_has_no_measured_daily_gain_or_implied_team_results(insert, today):
    insert([make_record(str(i), i, today - timedelta(days=1)) for i in range(1, 51)] +
           [make_record('new', 1, today, title='Sort')])
    radar = _radar(today, signal='entry', use_team_history=True, capacity=8, mechanic_estimates={'Sort': 6})
    report = daily_brief(radar, signal='entry')
    assert 'hạng 1, vào Top 50' in report and 'So với hôm trước thiếu mốc' in report
    assert 'Đạt KPI · chưa ghi nhận' in report and 'USD' not in report
    assert 'Phạm vi Unity với 8 ngày công' in report and '6 ngày công vượt mức 5' in report
    assert 'Kho hàng ký hiệu' in report and 'Chỉ thử bản A' in report
