"""Frozen Radar evidence and append-only prototype trials and decisions."""
from contextlib import closing
import csv
from datetime import date
import json
from typing import Literal, Optional, Union

from fastapi import APIRouter, Body, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from app.analytics.prototype_gdd import build_gdd
from app.analytics.prototype_performance import hundredths, performance, rounds_for
from app.analytics.research_picks import research_picks
from app.analytics.unity_project import export_project, trial_results
from app.database.db import get_db_connection
from app.routers.market import Amount, PrototypePlan, ResearchSignal

router = APIRouter(prefix='/api/intelligence/ideas')


class SaveIdea(BaseModel):
    target_date: date = Field(ge=date(1, 1, 8))
    country: str = Field(default='', max_length=6)
    signal: ResearchSignal = 'all'
    curated_only: bool = False
    mechanic: str = Field(min_length=1, max_length=80)
    single_mechanic: bool = False
    plan: PrototypePlan = Field(default_factory=PrototypePlan)
    displayed: dict


class Change(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    version: int = Field(ge=0)


class Prototype(Change):
    kind: Literal['prototype']
    hypothesis: str = Field(min_length=1, max_length=1000)
    effort: int = Field(ge=1, le=3650)
    planned_cost: Optional[Amount] = None
    metric: str = Field(min_length=1, max_length=180)
    direction: Literal['gte', 'lte']
    target: FiniteFloat


class Playtest(Change):
    kind: Literal['playtest']
    variant: str = Field(min_length=1, max_length=80)
    runs: int = Field(ge=1, le=1000000)
    value: FiniteFloat
    notes: str = Field(default='', max_length=1500)


class Decision(Change):
    kind: Literal['continue', 'stop']
    reason: str = Field(min_length=1, max_length=1500)


class Actuals(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)
    actual_effort: Optional[Amount] = Field(le=999999)
    actual_cost: Optional[Amount]


class UnityResults(Change):
    plan_version: int = Field(ge=1)
    content: str = Field(min_length=1, max_length=1000000)
    save: bool = False


# The latest event is the current stage. A new prototype starts a fresh round
# without rewriting any previously agreed target, measurement or decision.
SUMMARY = '''SELECT i.id, i.target_date, i.country, i.signal, i.curated_only, i.mechanic, i.created_at,
    COALESCE(e.version, 0) AS version, COALESCE(e.kind, 'idea') AS stage,
    COALESCE(e.created_at, i.created_at) AS updated_at
    FROM prototype_ideas i LEFT JOIN prototype_events e ON e.idea_id=i.id
    AND e.version=(SELECT MAX(version) FROM prototype_events WHERE idea_id=i.id)'''


def _detail(conn, idea_id, *, include_run_ids=False):
    row = conn.execute('SELECT * FROM prototype_ideas WHERE id=?', (idea_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Không tìm thấy ý tưởng.')
    idea = dict(row)
    idea['snapshot'] = json.loads(idea.pop('snapshot_json'))
    history = [dict(kind=e['kind'], version=e['version'], created_at=e['created_at'], **json.loads(e['detail_json']))
               for e in conn.execute('SELECT * FROM prototype_events WHERE idea_id=? ORDER BY version', (idea_id,))]
    if not include_run_ids:
        for event in history:
            event.pop('unity_runs', None)
    return dict(idea, history=history, version=len(history), stage=history[-1]['kind'] if history else 'idea',
                rounds=rounds_for(conn, idea_id))


@router.get('')
def list_ideas():
    with closing(get_db_connection()) as conn:
        return [dict(row) for row in conn.execute(SUMMARY + ' ORDER BY updated_at DESC, i.id DESC')]


@router.get('/performance')
def prototype_performance():
    with closing(get_db_connection()) as conn:
        return performance(conn)


@router.get('/{idea_id}')
def get_idea(idea_id: int):
    with closing(get_db_connection()) as conn:
        conn.execute('BEGIN')
        return _detail(conn, idea_id)


@router.get('/{idea_id}/gdd')
def prototype_gdd(idea_id: int, plan_version: Optional[int] = Query(None, ge=1)):
    document = build_gdd(get_idea(idea_id), plan_version)
    if document is None:
        raise HTTPException(404, 'Không tìm thấy vòng thử này.')
    return document


@router.get('/{idea_id}/unity')
def unity_project(idea_id: int, plan_version: Optional[int] = Query(None, ge=1),
                  version: Optional[int] = Query(None, ge=0), revision: Optional[int] = Query(None, ge=0)):
    doc = prototype_gdd(idea_id, plan_version)
    if ((version is not None and doc['idea_version'] != version) or
            (revision is not None and doc['revision'] != revision)):
        raise HTTPException(409, 'Sổ đã thay đổi. Tải lại sổ trước khi xuất project.')
    if not doc['unity']:
        raise HTTPException(422, 'Chưa có mẫu Unity cho cơ chế này.')
    filename, content = export_project(doc)
    return Response(content, media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="{filename}"', 'Cache-Control': 'no-store'})


def _meets_target(value, plan):
    return value >= plan['target'] if plan['direction'] == 'gte' else value <= plan['target']


@router.post('/{idea_id}/unity/results')
def import_unity_results(idea_id: int, payload: UnityResults):
    # Preview and confirmation use the same parser. Check the version and all run IDs
    # again under the write lock before committing the whole file as one transaction.
    with closing(get_db_connection()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE' if payload.save else 'BEGIN')
        idea = _detail(conn, idea_id, include_run_ids=True)
        if (payload.version != idea['version'] or idea['stage'] not in ('prototype', 'playtest')
                or idea['rounds'][-1]['plan_version'] != payload.plan_version):
            raise HTTPException(409, 'Chỉ nhập kết quả vào vòng đang thử. Tải lại sổ để kiểm tra.')
        spec = build_gdd(idea)['unity']
        if not spec or not spec['matchesMetric']:
            raise HTTPException(422, 'KPI của vòng này cần nhập thủ công.')
        try:
            preview = trial_results(payload.content, spec, idea['history'])
        except csv.Error:
            raise HTTPException(422, 'Không đọc được định dạng CSV.')
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        plan = next(e for e in idea['history'] if e['version'] == payload.plan_version)
        for offset, item in enumerate(preview['items'], 1):
            item['met'] = _meets_target(item['value'], plan)
            if payload.save:
                conn.execute('INSERT INTO prototype_events (idea_id,version,kind,detail_json) VALUES (?,?,?,?)',
                             (idea_id, payload.version + offset, 'playtest', json.dumps(item, ensure_ascii=False)))
            else:
                item.pop('unity_runs')
        if not payload.save:
            return preview
        if not preview['items']:
            raise HTTPException(409, 'Không có ván hoàn thành mới để lưu.')
        return _detail(conn, idea_id)


def _snapshot(payload):
    plan = payload.plan
    radar = research_picks(payload.target_date, country=payload.country, signal=payload.signal, **plan.model_dump(),
                           mechanic=payload.mechanic if payload.single_mechanic else '',
                           include_opportunities=True, curated_only=payload.curated_only)['opportunities']
    card = next((item for item in radar['items'] if item['mechanic'] == payload.mechanic), None)
    if not card or card != payload.displayed:
        raise HTTPException(409, 'Dữ liệu Radar đã thay đổi. Tải lại bảng trước khi lưu ý tưởng.')
    # Retain evidence for the selected experiment, never the browser's full plan.
    fields = ('game_id', 'title', 'platform', 'country', 'ranking_type', 'rank', 'gain', 'entry',
              'ranks', 'week_rank', 'streak', 'markets', 'mechanics', 'origin', 'basis', 'evidence')
    refs = [{k: game[k] for k in fields} for game in card['references']]
    return dict(card, references=refs, capacity=plan.capacity, total=radar['total'], labeled=radar['labeled'])


@router.post('')
def save_idea(payload: SaveIdea):
    key = (payload.target_date.isoformat(), payload.country, payload.signal, payload.curated_only, payload.mechanic)
    lookup = '''SELECT id FROM prototype_ideas WHERE target_date=? AND country=? AND signal=?
                AND curated_only=? AND mechanic=?'''
    with closing(get_db_connection()) as conn, conn:
        existing = conn.execute(lookup, key).fetchone()
        if existing:
            return dict(created=False, idea=_detail(conn, existing['id']))
        snapshot = _snapshot(payload)
        result = conn.execute('''INSERT INTO prototype_ideas
            (target_date,country,signal,curated_only,mechanic,snapshot_json) VALUES (?,?,?,?,?,?)
            ON CONFLICT(target_date,country,signal,curated_only,mechanic) DO NOTHING''',
            (*key, json.dumps(snapshot, ensure_ascii=False)))
        idea_id = conn.execute(lookup, key).fetchone()['id']
        return dict(created=result.rowcount == 1, idea=_detail(conn, idea_id))


@router.post('/{idea_id}/events')
def add_event(idea_id: int, change: Union[Prototype, Playtest, Decision] = Body(discriminator='kind')):
    with closing(get_db_connection()) as conn, conn:
        # Check the client's version under the write lock so two open tabs cannot
        # apply a result to different revisions of a prototype.
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute(SUMMARY + ' WHERE i.id=?', (idea_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Không tìm thấy ý tưởng.')
        if change.version != row['version']:
            raise HTTPException(409, 'Ý tưởng đã được cập nhật. Tải lại sổ để xem phiên bản mới nhất.')
        stage = row['stage']
        detail = change.model_dump(mode='json', exclude={'kind', 'version'}, exclude_none=True)
        if change.kind == 'playtest':
            if stage not in ('prototype', 'playtest'):
                raise HTTPException(409, 'Hãy chọn prototype trước khi ghi kết quả.')
            plan = json.loads(conn.execute('''SELECT detail_json FROM prototype_events
                WHERE idea_id=? AND kind='prototype' ORDER BY version DESC LIMIT 1''', (idea_id,)).fetchone()[0])
            detail['met'] = _meets_target(change.value, plan)
        elif change.kind == 'continue' and stage != 'playtest':
            raise HTTPException(409, 'Cần kết quả chơi thử của vòng này trước khi quyết định tiếp tục.')
        elif change.kind == 'stop' and stage in ('continue', 'stop'):
            raise HTTPException(409, 'Vòng này đã có quyết định. Hãy bắt đầu vòng mới nếu muốn thử lại.')
        conn.execute('INSERT INTO prototype_events (idea_id,version,kind,detail_json) VALUES (?,?,?,?)',
                     (idea_id, change.version + 1, change.kind, json.dumps(detail, ensure_ascii=False)))
        return _detail(conn, idea_id)


@router.put('/{idea_id}/actuals/{plan_version}')
def save_actuals(idea_id: int, plan_version: int, payload: Actuals):
    """Record a whole round's totals. An explicit null clears a missing or erroneous amount."""
    key = (idea_id, plan_version)
    with closing(get_db_connection()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        if not conn.execute('''SELECT 1 FROM prototype_events
            WHERE idea_id=? AND version=? AND kind='prototype' ''', key).fetchone():
            raise HTTPException(404, 'Không tìm thấy vòng thử này.')
        revision = conn.execute('''SELECT COALESCE(MAX(revision),0) FROM prototype_actuals
            WHERE idea_id=? AND plan_version=?''', key).fetchone()[0]
        if revision != payload.revision:
            raise HTTPException(409, 'Chi phí vòng này đã thay đổi. Tải lại sổ trước khi cập nhật.')
        conn.execute('''INSERT INTO prototype_actuals
            (idea_id,plan_version,revision,day_hundredths,usd_cents) VALUES (?,?,?,?,?)''',
            (*key, revision + 1, hundredths(payload.actual_effort), hundredths(payload.actual_cost)))
        return next(r for r in rounds_for(conn, idea_id) if r['plan_version'] == plan_version)
