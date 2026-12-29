"""Read-only design brief and Unity backlog for a saved idea or a single trial."""
from app.analytics.opportunity_radar import unity_scope, unity_scope_level
from app.analytics.prototype_text import SIGNAL_NAMES, markdown_text, reference_text
from app.analytics.unity_blueprints import BLUEPRINTS
from app.analytics.unity_project import unity_spec


def _number(value):
    # Don't round a threshold away from the value used by the journal.
    return str(value).removesuffix('.0')


def _amount(value, unit):
    return 'chưa ghi' if value is None else f'{_number(value)} {unit}'


def _evidence(idea):
    card = idea['snapshot']
    scope = [idea['target_date'], idea['country'].upper() or 'Mọi thị trường', SIGNAL_NAMES[idea['signal']],
             'Chỉ nhãn đã duyệt' if idea['curated_only'] else 'Gồm cả nhãn suy đoán']
    score = f"Điểm Radar {card['score']}/100 · Tin cậy {card['score_breakdown']['evidence']}/25"
    if 'priority_score' in card:
        score += f" · Ưu tiên theo đội {card['priority_score']}/100"
    return [' · '.join(scope), score,
            f"{card['count']}/{card['total']} game thuộc nhóm · {card['curated']} nhãn đã duyệt",
            f"{card['decision']}. {card['next_step']}",
            *[reference_text(game) for game in card['references']]]


def _budget(card, row):
    capacity = card['capacity']
    lines = [f'Hạn mức khi lưu · {capacity} ngày công']
    if row:
        effort = row['effort']['planned']
        for label, unit, key in [('Ngày công', 'ngày công', 'effort'), ('Chi phí', 'USD', 'cost')]:
            pair = row[key]
            lines.append(f"{label} · Dự kiến {_amount(pair['planned'], unit)} · Thực tế {_amount(pair['actual'], unit)}")
    else:
        effort = card['effort']
        lines.append('Ước tính Radar · ' + (_amount(effort, 'ngày công') if effort else 'chưa ước tính'))
        lines.append('Chưa có kế hoạch chi phí cho vòng thử.')
    if effort and effort > capacity:
        lines.append(f'Vượt hạn mức {_number(effort - capacity)} ngày công. Cần rà soát lại phạm vi.')
    limit = (card.get('team') or {}).get('cost')
    if limit:
        ceiling = limit['limit']
        lines.append(f'Trần chi phí khi lưu · {_number(ceiling)} USD')
        if row and row['cost']['planned'] is not None and row['cost']['planned'] > ceiling:
            lines.append('Chi phí dự kiến vượt trần khi lưu. Cần xác nhận lại ngân sách.')
    return lines


def _journal(events, row):
    lines = []
    if row and row['met'] is not None:
        status = 'Có phiên bản đạt ngưỡng' if row['met'] else 'Chưa có phiên bản đạt ngưỡng'
        lines.append(f"{row['runs']} ván · {status}")
        for test in events:
            if test['kind'] == 'playtest':
                result = 'Đạt' if test['met'] else 'Chưa đạt'
                line = f"{test['variant']} · {test['runs']} ván · {_number(test['value'])} · {result}"
                lines.append(line + (f" · {test['notes']}" if test['notes'] else ''))
    else:
        lines.append('Chưa ghi kết quả chơi thử.')
    decision = next((e for e in events if e['kind'] in ('stop', 'continue')), None)
    if decision:
        label = 'Dừng' if decision['kind'] == 'stop' else 'Tiếp tục'
        lines.append(f"Quyết định của đội · {label} · {decision['reason']}")
    else:
        lines.append('Đội chưa ghi quyết định.')
    return lines


def _tasks(blueprint, level, metric, setup, draft):
    def task(key, title, check, priority='P0'):
        return dict(key=key, priority=priority, title=title, check=check)

    tasks = []
    if draft:
        tasks.append(task('plan', 'Chốt vòng thử trong sổ',
                          'Xác nhận nhãn, giả thuyết, ngày công, đơn vị KPI, chiều so sánh và ngưỡng trước khi đo.'))
    tasks.extend([
        task('scene', 'Dựng Prototype.unity và RoundController.cs',
             'Bắt đầu → chơi → kết quả → chơi lại. Chơi lại đặt lại bộ đếm và trạng thái màn.'),
        task('input', f'Tạo prefab tương tác và nối {blueprint.component}.cs', blueprint.controls),
        task('rules', 'Kiểm tra luật chơi trong Play Mode', blueprint.check),
        task('hud', 'Làm HUD và màn kết quả', blueprint.finish + ' Khóa thao tác khi ván đã kết thúc.'),
    ])
    if setup:
        tasks.append(task('setup', 'Chuẩn bị màn chơi để đo KPI', setup))
    if level != 'single':
        tasks.append(task('variants', 'Tách hai cấu hình PrototypeConfig bằng ScriptableObject',
                          f'A · {blueprint.variant_a}. B · {blueprint.variant_b}. Chỉ đổi yếu tố đang thử giữa hai bản.'))
    tasks.extend([
        task('log', 'Ghi kết quả bằng TrialLog.cs',
             f'Mỗi ván ghi một dòng CSV gồm mã ván, cấu hình, trạng thái kết thúc và dữ liệu để tính “{metric}”. '
             'Ván bỏ dở có cờ riêng.'),
        task('qa', 'Chạy thử và đối chiếu sổ',
             'Chơi hết một ván, thử lại và thoát giữa ván. Đối chiếu số dòng với số ván. '
             'Ghi số ván và KPI riêng từng cấu hình vào đúng vòng trong sổ.'),
    ])
    if level == 'levels':
        tasks.append(task('levels', 'Thêm hướng dẫn và cân bằng ba mức khó',
                          'Chơi được cả ba màn từ đầu. Lưu mã màn để so sánh các lượt cùng độ khó.', 'P1'))
    return tasks


def _markdown(title, sections, tasks):
    lines = ['# ' + markdown_text(title)]
    for section in sections:
        lines.extend(['', '## ' + section['title'], ''])
        lines.extend('- ' + markdown_text(text) for text in section['lines'])
    lines.extend(['', '## Công việc Unity đề xuất', '',
                  'P0 cần cho bản chơi thử. P1 làm sau khi vòng chơi chính hoạt động.', ''])
    for task in tasks:
        lines.append(f"- [ ] **{task['priority']} · {markdown_text(task['title'])}** — {markdown_text(task['check'])}")
    return '\n'.join(lines) + '\n'


def build_gdd(idea, plan_version=None):
    """A version identifies the plan event, not a round number or a playtest."""
    card = idea['snapshot']
    rows = idea['rounds']
    history = idea['history']
    if plan_version is None and rows:
        plan_version = rows[-1]['plan_version']
    row = plan = number = None
    events = history
    if plan_version is not None:
        index = next((i for i, r in enumerate(rows) if r['plan_version'] == plan_version), None)
        if index is None:
            return None
        row = rows[index]
        number = index + 1
        until = rows[number]['plan_version'] if number < len(rows) else idea['version'] + 1
        plan, *events = [e for e in history if plan_version <= e['version'] < until]

    label = f'Vòng {number} · v{plan_version}' if plan else 'Bản nháp'
    title = f"GDD · {idea['mechanic']} · Ý tưởng {idea['id']} · {label}"
    blueprint = BLUEPRINTS[idea['mechanic']]
    hypothesis = plan['hypothesis'] if plan else card['experiment']
    brief = [hypothesis, 'Vòng chơi gốc · ' + card['loop']]
    if hypothesis != card['experiment']:
        brief.append('Ý tưởng Radar ban đầu · ' + card['experiment'])
        brief.append('Ưu tiên giả thuyết của đội khi điều chỉnh mẫu triển khai bên dưới.')

    # The saved capacity is a ceiling. A short approved plan can further reduce scope.
    effort = plan['effort'] if plan else card['effort']
    metric = plan['metric'] if plan else card['metric']
    setup = blueprint.setup if metric == card['metric'] else ''
    days = min(card['capacity'], effort) if plan else card['capacity']
    level = unity_scope_level(days, effort)
    scope = unity_scope(days, effort) if plan else card['scope']
    if setup and level == 'pair':
        scope = 'Hai cấu hình A/B bằng ScriptableObject. Ghi chỉ số từng lượt vào CSV.'
    variants = 'A · ' + blueprint.variant_a
    if level != 'single':
        variants += ' / B · ' + blueprint.variant_b
    design = [blueprint.controls, blueprint.finish, scope, variants]
    if setup:
        design.append(setup)
    design.append('Để sau vòng thử · Cửa hàng, dịch vụ mạng và đồ họa hoàn chỉnh.')

    if plan:
        operator = '≥' if plan['direction'] == 'gte' else '≤'
        criterion = f"{metric} {operator} {_number(plan['target'])}"
    else:
        criterion = f'{metric} · Chưa chốt ngưỡng'
    method = (blueprint.measurement if metric == card['metric'] else
              'Chốt cách tính, đơn vị và cách xử lý ván bỏ dở cho chỉ số đội đã chọn.')
    protocol = ('Thử bản A trước. Ghi lại điểm người chơi bị kẹt trước khi mở rộng phạm vi.' if level == 'single' else
                'Giữ cùng điều kiện ban đầu cho A và B. Ghi riêng số ván, giá trị KPI và lượt bỏ dở của từng bản.')
    sections = [dict(title='Giả thuyết đã chọn' if plan else 'Ý tưởng từ Radar', lines=brief),
                dict(title='Thiết kế Unity đề xuất', lines=design),
                dict(title='KPI của vòng' if plan else 'KPI đề xuất', lines=[criterion, method, protocol]),
                dict(title='Ngày công và chi phí', lines=_budget(card, row)),
                dict(title='Nhật ký của đội', lines=_journal(events, row)),
                dict(title='Căn cứ Radar khi lưu', lines=_evidence(idea))]
    tasks = _tasks(blueprint, level, metric, setup, plan is None)
    suffix = f'v{plan_version}' if plan else 'draft'
    return dict(title=title, idea_version=idea['version'], plan_version=plan_version, round_number=number,
                revision=row['revision'] if row else 0, sections=sections, tasks=tasks,
                filename=f"gdd-{idea['target_date']}-idea-{idea['id']}-{suffix}.md",
                markdown=_markdown(title, sections, tasks), unity=unity_spec(idea, plan, level, criterion))
