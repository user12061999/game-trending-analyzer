"""The daily experiment must match its source design and stay inside the planning window."""

import json

import pytest

from app.analytics.design_radar import DESIGNS
from app.analytics.radar_plan import build_plan
from app.analytics.unity_blueprints import BLUEPRINTS


def test_daily_plans_match_the_design_variants_and_kpi_across_the_catalog():
    titles = set()
    for name, design in DESIGNS.items():
        blueprint = BLUEPRINTS[name]
        plan = build_plan(name, capacity=5, effort=None)
        assert json.loads(json.dumps(plan)) == plan
        assert plan['title'] and plan['title'] not in titles
        titles.add(plan['title'])
        assert plan['difficulty'] in {'Thấp', 'Vừa', 'Cao'} and plan['reason']
        assert 'Chưa ước tính' in plan['constraint']
        assert [step['day'] for step in plan['days']] == [1, 2, 3, 4, 5]
        prepare, prototype, rules, play, review = plan['days']
        assert name in prepare['task'] and design[4] in prepare['task']
        assert blueprint.controls in prototype['task']
        assert blueprint.check in rules['task'] and blueprint.finish in rules['task']
        if blueprint.setup:
            assert blueprint.setup in rules['task']
        assert blueprint.variant_a in play['task'] and blueprint.variant_b in play['task']
        assert plan['measurement'] == blueprint.measurement
        assert 'bỏ dở' in review['task'] and 'ngưỡng' in review['task']


@pytest.mark.parametrize('capacity, effort', [(2, None), (1, 1), (3, 4), (5, 7), (10, 6)])
def test_reduced_scope_keeps_one_variant_and_distinguishes_unknown_effort(capacity, effort):
    plan = build_plan('Merge', capacity, effort)
    tasks = ' '.join(d['task'] for d in plan['days'])
    assert 'Bàn 4×4' in tasks and 'Bàn 5×5' not in tasks
    assert ('Giảm phạm vi' in plan['constraint']) == (effort is not None and effort > min(capacity, 5))
    assert ('Chưa ước tính' in plan['constraint']) == (effort is None)
    assert plan['difficulty'] == build_plan('Merge', 5, 5)['difficulty']


def test_reduced_scope_does_not_require_comparing_two_versions_for_a_single_variant():
    single = build_plan('Social Deduction', 5, 6)
    assert 'cả hai bản' not in single['measurement']
    assert 'câu hỏi đầu' in single['measurement']
    assert 'Hai câu hỏi' not in single['days'][3]['task']
