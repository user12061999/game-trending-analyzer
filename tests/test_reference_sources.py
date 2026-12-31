"""Methodology citations must never become invented market measurements."""

from datetime import date
import json
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.analytics.blue_ocean_finder import BlueOceanFinder
from app.analytics.creative_spy import CreativeSpy
from app.analytics import reference_sources


def test_catalog_has_reviewed_primary_sources_with_explicit_limits():
    catalog = json.loads(reference_sources.CATALOG_PATH.read_text(encoding='utf-8'))
    ids = [source['id'] for source in catalog['sources']]
    assert len(ids) == len(set(ids)) and len(ids) >= 4
    for source in catalog['sources']:
        parsed = urlparse(source['url'])
        assert parsed.scheme == 'https' and not parsed.username and not parsed.password
        assert parsed.hostname
        assert date.fromisoformat(source['reviewed_on']) <= date.today()
        assert source['supports'] and source['does_not_support']
        assert source['kind'] == 'official_methodology'


def test_catalog_updates_are_visible_without_unlocking_unverified_metrics(tmp_path, monkeypatch):
    path = tmp_path / 'sources.json'
    monkeypatch.setattr(reference_sources, 'CATALOG_PATH', path)
    sample = {'id': 'additional-source', 'tools': ['creative'], 'title': 'First review'}
    path.write_text(json.dumps({'sources': [sample]}), encoding='utf-8')
    assert reference_sources.reference_context('creative')['sources'][0]['title'] == 'First review'
    sample['title'] = 'Updated review'
    path.write_text(json.dumps({'sources': [sample]}), encoding='utf-8')
    result = reference_sources.reference_context('creative')
    assert result['sources'][0]['title'] == 'Updated review'
    assert result['measurement_verified_at'] is None and not result['benchmark_available']
    assert reference_sources.reference_context('blue_ocean')['sources'] == []
    with pytest.raises(ValueError):
        reference_sources.reference_context('unsupported')


def test_creative_templates_have_no_measured_campaign_claims():
    spy = CreativeSpy()
    for row in spy.get_all_archetypes():
        assert row['avg_ctr'] == row['avg_cvr'] == 'N/A'
        assert row['last_verified_at'] is None and row['source_url'] is None
        assert row['evidence_status'] == 'unverified_hypothesis'
    assert len(spy.get_reference_context()['sources']) >= 3
    assert not spy.get_reference_context()['benchmark_available']


@pytest.mark.parametrize('genre', ['Puzzle', 'Action', 'RPG'])
def test_draft_scripts_do_not_forecast_campaign_kpis(genre):
    result = CreativeSpy().generate_custom_ad_script('Sample', genre, 'Meta')
    assert result['estimated_kpis'] == {'expected_ctr': None, 'expected_cvr': None, 'cpi_saving': None}
    assert result['data_source'] == 'generated_template' and result['validation_note']
    assert result['reference_context']['measurement_verified_at'] is None
    assert 'Chuẩn TikTok' not in result['duration']


def test_reference_hypotheses_are_not_classified_as_market_opportunities():
    finder = BlueOceanFinder()
    rows = finder.get_market_niches('UNVERIFIED')
    assert len(rows) == 6
    assert not finder.get_market_niches('BLUE_OCEAN')
    assert not finder.get_market_niches('RED_OCEAN')
    assert finder.get_aging_monopolies() == []
    assert all(row['competition_index'] is None and row['revenue_potential'] is None for row in rows)
    stats = finder.get_market_overview_stats()
    assert stats['verified_niches_count'] == stats['total_niches_analyzed'] == 0
    assert stats['top_recommended_niche'] is None
    assert stats['blue_oceans_count'] == stats['golden_niches_count'] == stats['red_oceans_danger_count'] == 0
    rows[0]['classification'] = 'BLUE_OCEAN'
    assert finder.get_market_niches()[0]['classification'] == 'UNVERIFIED'


def test_public_apis_include_methodology_separately_from_unverified_outputs():
    from app.routers import mobile_growth, mobile_economy
    app = FastAPI()
    app.include_router(mobile_growth.router)
    app.include_router(mobile_economy.router)
    client = TestClient(app)
    for path in ('/api/mobile/creatives', '/api/mobile/blue-ocean'):
        response = client.get(path)
        assert response.status_code == 200
        context = response.json()['reference_context']
        assert context['sources'] and context['limitations']
        assert not context['benchmark_available']
    draft = client.post('/api/mobile/creatives/generate', json={'game_title': '<test>', 'genre': 'RPG'}).json()
    assert draft['game_title'] == '<test>' and draft['estimated_kpis']['expected_ctr'] is None
