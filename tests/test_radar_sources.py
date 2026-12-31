"""Keep daily and exact-week Radar evidence bound to the selected provider."""

from datetime import timedelta
import json

import pytest

from app.analytics.design_radar import design_radar
from app.analytics.research_picks import research_picks
from app.services.chart_sources import import_android_csv, record_chart_run
from tests.conftest import make_record


def _csv(day, rank, provider='Private Name', url='https://example.test/chart?token=private-token'):
    rows = 'snapshot_date,country,ranking_type,rank,game_id,title\n' + ''.join(
        f'{day},us,top_free,{position},example.{"target" if position == rank else "other" + str(position)},Merge\n'
        for position in range(1, 11))
    args = (rows, provider, url, 10, True, True)
    digest = import_android_csv(*args)['digest']
    assert import_android_csv(*args, preview=False, expected_digest=digest)['status'] == 'imported'


@pytest.mark.parametrize('other', [{'provider': 'Other'}, {'url': 'https://example.test/second'}])
def test_csv_switch_resets_daily_weekly_and_streak_evidence(temp_db, today, other):
    for age, rank in [(7, 10), (2, 9), (1, 8), (0, 1)]:
        _csv(today - timedelta(days=age), rank, **(other if age >= 2 else {}))
    result = research_picks(today, include_opportunities=True)
    game, = result['games']
    assert game['week_rank'] is None and game['streak'] == 1
    assert game['ranks'] == [None] * 5 + [8, 1]
    assert not research_picks(today - timedelta(days=1))['games']
    assert not design_radar(today - timedelta(days=1))['ideas']
    radar = design_radar(today)
    assert radar['segments'][0]['week_compared'] == 0
    public = json.dumps([result, radar])
    assert 'Private Name' not in public and 'private-token' not in public and 'android_csv' not in public


def test_week_rank_is_separate_from_seven_displayed_days_and_matches_market(insert, today):
    insert([make_record('g', rank, today - timedelta(days=age), country=country)
            for country, age, rank in [('us', 0, 4), ('us', 1, 10), ('us', 6, 14), ('us', 7, 25),
                                       ('vn', 7, 31), ('jp', 0, 1), ('jp', 1, 20)]])
    us, = research_picks(today, 'us')['games']
    assert us['week_rank'] == 25 and us['ranks'] == [14, None, None, None, None, 10, 4]
    jp, = research_picks(today, 'jp')['games']
    assert jp['week_rank'] is None
    assert design_radar(today, 'us')['segments'][0]['members'][0]['week_gain'] == 21


def test_switch_rank_source_does_not_create_a_false_entry_or_gain(insert, today):
    yesterday = today - timedelta(days=1)
    rows = [make_record(str(rank), rank, yesterday) for rank in range(1, 51)]
    rows += [dict(make_record(name, rank, today), rank_source='external_chart', source_url='https://example.test')
             for rank, name in enumerate(['50', 'new'], 1)]
    insert(rows)
    result = research_picks(today, include_opportunities=True)
    assert not result['games'] and result['opportunities']['missing_previous'] == yesterday.isoformat()
    segment, = design_radar(today)['segments']
    assert segment['compared'] == 0


def test_templated_feed_url_preserves_dates_but_new_configuration_resets_history(insert, today):
    for age, rank in [(7, 9), (2, 8), (1, 7), (0, 1)]:
        day = today - timedelta(days=age)
        rows = [dict(make_record('target' if i == rank else f'other{i}', i, day,
                                 platform='mobile_googleplay', ranking_type='external_top_free'),
                     rank_source='external_chart', source_query='Private Feed', source_url=f'https://example.test/{day}')
                for i in range(1, 11)]
        insert(rows)
        record_chart_run(rows, 'mobile_googleplay', 'us', 'external_top_free', 10, source_name='android_feed',
                         config_hash='previous' if age == 2 else 'current')
    result = research_picks(today)
    target, = result['games']
    assert target['week_rank'] == 9 and target['ranks'][-3:] == [None, 7, 1]
    assert target['streak'] == 1 and target['top10_days'] == 2
    assert design_radar(today)['ideas'][0]['source']['week_gain'] == 8
    assert 'Private Feed' not in json.dumps(result)


@pytest.mark.parametrize('mismatch', ['missing_source', 'duplicate_rank', 'url', 'country'])
def test_manifest_must_still_match_the_entire_saved_chart(insert, today, mismatch):
    yesterday = today - timedelta(days=1)
    rows = [dict(make_record(str(i), i, yesterday), rank_source='official_chart',
                 source_url='https://example.test/daily') for i in range(1, 52)]
    insert(rows + [make_record('18', 1, today), make_record('new', 2, today)])
    record_chart_run(rows, 'mobile_appstore', 'us', 'top_grossing', 51)
    game, newcomer = research_picks(today)['games']
    assert game['gain'] == 17 and newcomer['entry']
    # Even damage below the displayed Top 50 invalidates that run's claim of completeness.
    changes = {'missing_source': {'rank_source': 'unknown'}, 'duplicate_rank': {'rank': 50},
               'url': {'source_url': 'https://example.test/other'}, 'country': {'source_country': 'vn'}}
    insert([dict(rows[-1], **changes[mismatch])])
    result = research_picks(today, include_opportunities=True)
    assert not result['games'] and result['opportunities']['missing_previous'] == yesterday.isoformat()
    assert not design_radar(today)['ideas']


def test_legacy_rank_conflicts_do_not_imply_a_complete_top_50_or_a_measured_gain(insert, today):
    yesterday = today - timedelta(days=1)
    insert([make_record(str(i), i, yesterday) for i in range(1, 51)] +
           [make_record('stale', 25, yesterday), make_record('new', 1, today),
            make_record('25', 2, today), make_record('30', 3, today)])
    game, = research_picks(today)['games']
    assert game['game_id'] == '30' and game['gain'] == 27
    segment, = design_radar(today)['segments']
    assert segment['compared'] == segment['rising'] == 1
    assert design_radar(yesterday)['total'] == 49


def test_multi_market_rises_require_the_same_provider(insert, today):
    rows = [dict(make_record('g', 1 + age * 8, today - timedelta(days=age), country=country,
                             platform='mobile_googleplay', ranking_type='external_top_free'),
                 rank_source='external_chart', source_query=name, source_url='https://example.test/daily')
            for country, name in [('us', 'A'), ('vn', 'B')] for age in (0, 1)]
    insert(rows)
    assert not research_picks(today, signal='multi')['games']
    insert([dict(row, source_query='A') for row in rows if row['country'] == 'vn'])
    game, = research_picks(today, 'vn', 'multi')['games']
    assert game['markets'] == ['us', 'vn']


def test_failed_retry_overrides_saved_rows_from_another_source(temp_db, today):
    yesterday = today - timedelta(days=1)
    _csv(yesterday, 10)
    _csv(today, 1)
    assert research_picks(today)['games'][0]['gain'] == 9
    record_chart_run([], 'mobile_googleplay', 'us', 'external_top_free', 10, source_name='android_feed',
                     status='failed', snapshot_date=yesterday.isoformat())
    result = research_picks(today, include_opportunities=True)
    assert not result['games'] and result['opportunities']['missing_previous'] == yesterday.isoformat()
    assert not design_radar(yesterday)['total']


def test_picks_and_density_share_one_observation_and_exclude_placeholder_studios(insert, today, monkeypatch):
    insert([dict(make_record(str(i), i + 12 * age, today - timedelta(days=age)), developer=studio)
            for i, studio in enumerate(['Unknown Developer', 'Steam Creator', 'Studio One', ' STUDIO  ONE '], 1)
            for age in (0, 1)])
    original = design_radar(today)['segments'][0]
    assert original['count'] == original['compared'] == original['rising'] == 4
    assert original['studios'] == 1 and 'icon_url' not in original['members'][0]

    def unexpected_read():
        pytest.fail('Opportunity groups must reuse the chart history and labels read for picks')

    monkeypatch.setattr('app.analytics.design_radar.get_db_connection', unexpected_read)
    result = research_picks(today, include_opportunities=True)
    card, = result['opportunities']['items']
    assert all(card[k] == original[k] for k in ('count', 'compared', 'rising', 'studios', 'share'))
    assert 'Xác định được dưới 2 studio' in card['density']['limits']
    assert 'developer' not in result['games'][0]
