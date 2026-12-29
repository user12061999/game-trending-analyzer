"""Build standalone Unity projects from local source and read their offline trial logs."""
from collections import defaultdict
import csv
from io import BytesIO, StringIO
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile

from app.config import BASE_DIR
from app.analytics.design_radar import DESIGNS
from app.analytics.unity_blueprints import BLUEPRINTS


SUPPORTED = {'Merge', 'Sort', 'Block Puzzle'}
TEMPLATE = BASE_DIR / 'app' / 'unity' / 'prototype'
# Only tracked source files. Never bundle an editor cache, credentials or other local projects.
FILES = ('Packages/manifest.json', 'ProjectSettings/ProjectVersion.txt', 'README.md',
         'Assets/Editor/PrototypeSetup.cs', 'Assets/Scripts/PrototypeConfig.cs',
         'Assets/Scripts/Board.cs', 'Assets/Scripts/MergeBoard.cs', 'Assets/Scripts/ParcelSlots.cs',
         'Assets/Scripts/TileGrid.cs', 'Assets/Scripts/RoundController.cs', 'Assets/Scripts/TrialLog.cs')
CSV_HEADER = 'run_id,idea_id,plan_version,mechanic,variant,level,status,turns,value,seconds'.split(',')


def unity_spec(idea, plan, level, criterion):
    name = idea['mechanic']
    if name not in SUPPORTED:
        return None
    template = BLUEPRINTS[name]
    metric = DESIGNS[name][4]
    variants = [template.variant_a] if level == 'single' else [template.variant_a, template.variant_b]
    return dict(ideaId=idea['id'], planVersion=plan['version'] if plan else 0, mechanic=name,
                levels=3 if level == 'levels' else 1, variants=variants, metric=metric, criterion=criterion,
                matchesMetric=bool(plan and plan['metric'] == metric))


def export_project(document):
    spec = document['unity']
    if not spec or spec['mechanic'] not in SUPPORTED:
        raise ValueError('Cơ chế này chưa có mẫu Unity.')
    version = 'v' + str(spec['planVersion']) if spec['planVersion'] else 'draft'
    root = f"Radar-{spec['mechanic'].replace(' ', '')}-{spec['ideaId']}-{version}"
    stream = BytesIO()
    with ZipFile(stream, 'w', compression=ZIP_DEFLATED) as archive:
        for path in FILES:
            archive.write(TEMPLATE / path, root + '/' + path)
        archive.writestr(root + '/Assets/Trial.json', json.dumps(spec, ensure_ascii=False, indent=2))
        archive.writestr(root + '/GDD.md', document['markdown'])
    return root + '.zip', stream.getvalue()


def trial_results(text, spec, history):
    """Only complete, new runs matching this experiment enter the per-variant mean."""
    existing = {uid for event in history for uid in event.get('unity_runs', [])}
    rows = csv.reader(StringIO(text.removeprefix('\ufeff'), newline=''), strict=True)
    if next(rows, []) != CSV_HEADER:
        raise ValueError('Sai cột CSV. Chọn tệp runs-…csv trong thư mục Playtests của project.')
    groups = defaultdict(list)
    seen = set()
    skipped = aborted = 0
    for index, row in enumerate(rows, 2):
        if index > 5001 or len(row) != len(CSV_HEADER):
            raise ValueError('CSV cần đủ 10 cột và tối đa 5.000 ván.')
        uid, idea, version, name, variant, level, status, turns, value, seconds = row
        if (idea, version, name) != (str(spec['ideaId']), str(spec['planVersion']), spec['mechanic']):
            raise ValueError(f'Dòng {index} thuộc ý tưởng, cơ chế hoặc vòng thử khác.')
        if (variant not in ('A', 'B')[:len(spec['variants'])] or level not in ('1', '2', '3')[:spec['levels']]
                or status not in ('complete', 'aborted') or not re.fullmatch('[0-9a-f]{32}', uid)
                or not re.fullmatch('[0-9]{1,9}', turns) or not re.fullmatch('[0-9]{1,9}', value)
                or not re.fullmatch(r'[0-9]{1,10}(?:\.[0-9]{1,3})?', seconds)):
            raise ValueError(f'Dòng {index} có dữ liệu không hợp lệ.')
        if uid in seen:
            raise ValueError(f'Dòng {index} trùng mã ván trong tệp.')
        seen.add(uid)
        if status == 'aborted':
            aborted += 1
            continue
        if uid in existing:
            skipped += 1
            continue
        if (int(turns) == 0 or (name == 'Merge' and int(value) != int(turns)) or
                (name == 'Sort' and int(value) > int(turns)) or (name == 'Block Puzzle' and int(value) * 6 > int(turns) * 4 + 6)):
            raise ValueError(f'Dòng {index} có KPI không khớp số lượt chơi.')
        groups[variant, level].append((uid, int(value)))
    items = []
    for (variant, level), runs in sorted(groups.items()):
        label = variant if spec['levels'] == 1 else f'{variant} · Màn {level}'
        items.append(dict(variant=label, runs=len(runs), value=sum(v for _, v in runs) / len(runs),
                          notes='Unity · Trung bình các ván hoàn thành trong lần nhập này.',
                          unity_runs=[uid for uid, _ in runs]))
    return dict(items=items, aborted=aborted, skipped=skipped)
