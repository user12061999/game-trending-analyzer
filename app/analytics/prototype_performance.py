"""Compare prototype rounds, keeping missing measurements out of each denominator."""
from collections import defaultdict
from decimal import Decimal
import json


def hundredths(value):
    return None if value is None else int(Decimal(str(value)) * 100)


def _comparison(planned, actual):
    """Use fixed-point amounts until presentation, including when adding rounds."""
    delta = actual - planned if planned is not None and actual is not None else None
    return dict(planned=planned / 100 if planned is not None else None,
                actual=actual / 100 if actual is not None else None,
                delta=delta / 100 if delta is not None else None,
                delta_pct=round(100 * delta / planned, 1) if delta is not None and planned else None)


def rounds_for(conn, idea_id=None):
    # The event stream is append-only. Costs have their own revision history so
    # an adjustment to an earlier round never changes the current workflow stage.
    rows = conn.execute('''SELECT i.mechanic, e.idea_id, e.version, e.kind, e.detail_json,
            a.revision, a.day_hundredths, a.usd_cents
        FROM prototype_events e JOIN prototype_ideas i ON i.id=e.idea_id
        LEFT JOIN prototype_actuals a ON a.idea_id=e.idea_id AND a.plan_version=e.version
          AND a.revision=(SELECT MAX(revision) FROM prototype_actuals
                          WHERE idea_id=e.idea_id AND plan_version=e.version)
        WHERE e.kind IN ('prototype','playtest')'''
        + (' AND e.idea_id=?' if idea_id is not None else '') + ' ORDER BY e.idea_id, e.version',
        (idea_id,) if idea_id is not None else ())
    rounds = []
    for row in rows:
        data = json.loads(row['detail_json'])
        if row['kind'] == 'prototype':
            rounds.append(dict(idea_id=row['idea_id'], mechanic=row['mechanic'], plan_version=row['version'],
                               revision=row['revision'] or 0, measurements=0, runs=0, met=None,
                               effort=_comparison(100 * data['effort'], row['day_hundredths']),
                               cost=_comparison(hundredths(data.get('planned_cost')), row['usd_cents'])))
        else:
            current = rounds[-1]
            current['measurements'] += 1
            current['runs'] += data['runs']
            current['met'] = bool(current['met'] or data['met'])
    return rounds


def _paired(rounds, key):
    pairs = [r[key] for r in rounds if r[key]['delta'] is not None]
    planned = sum(hundredths(p['planned']) for p in pairs) if pairs else None
    actual = sum(hundredths(p['actual']) for p in pairs) if pairs else None
    return dict(paired=len(pairs), over=sum(p['delta'] > 0 for p in pairs), **_comparison(planned, actual))


def _summary(rounds):
    tested = sum(r['met'] is not None for r in rounds)
    met = sum(r['met'] is True for r in rounds)
    return dict(ideas=len({r['idea_id'] for r in rounds}), rounds=len(rounds), tested=tested, met=met,
                rate=round(100 * met / tested, 1) if tested else None, runs=sum(r['runs'] for r in rounds),
                effort=_paired(rounds, 'effort'), cost=_paired(rounds, 'cost'))


def performance(conn):
    rounds = rounds_for(conn)
    groups = defaultdict(list)
    for row in rounds:
        groups[row['mechanic']].append(row)
    items = [dict(mechanic=name, **_summary(group)) for name, group in groups.items()]
    # Order by the unrounded fraction. Groups without measurements come last.
    items.sort(key=lambda item: (-item['met'] / item['tested'] if item['tested'] else 1,
                                 -item['tested'], item['mechanic']))
    return dict(total=_summary(rounds), items=items)


MIN_TEAM_ROUNDS = 3


def tested_by_mechanic(conn):
    """Use the current journal across markets, including only rounds with a KPI result."""
    groups = defaultdict(list)
    for row in rounds_for(conn):
        if row['met'] is not None:
            groups[row['mechanic']].append(row)
    return groups


def _factor(hits, count, weight):
    # A 50% split is neutral. Soften the first few rounds before allowing
    # a factor to contribute its full weight in either direction.
    points = round(weight * (2 * hits - count) / max(5, count)) if count >= MIN_TEAM_ROUNDS else 0
    return dict(hits=hits, count=count, points=points)


def _within_budget(rounds, key, limit):
    amounts = [hundredths(r[key]['actual']) for r in rounds if r[key]['actual'] is not None]
    ceiling = hundredths(limit)
    factor = _factor(sum(amount <= ceiling for amount in amounts), len(amounts), 2)
    return dict(limit=ceiling / 100, **factor)


def team_fit(rounds, capacity, cost_limit):
    """Each factor has its own denominator. Missing amounts never mean free work."""
    kpi = _factor(sum(r['met'] for r in rounds), len(rounds), 6)
    effort = _within_budget(rounds, 'effort', capacity)
    cost = _within_budget(rounds, 'cost', cost_limit) if cost_limit is not None else None
    return dict(ideas=len({r['idea_id'] for r in rounds}), minimum=MIN_TEAM_ROUNDS,
                kpi=kpi, effort=effort, cost=cost,
                points=kpi['points'] + effort['points'] + (cost['points'] if cost else 0))
