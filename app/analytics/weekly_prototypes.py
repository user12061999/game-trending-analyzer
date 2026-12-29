"""Seven daily Radar observations per mechanic, using the current plan and labels."""
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta

from app import config
from app.analytics.prototype_performance import tested_by_mechanic
from app.analytics.prototype_text import SIGNAL_NAMES, markdown_text, reference_text
from app.analytics.research_picks import research_picks
from app.database.db import get_db_connection


def weekly_prototypes(end: date, *, country='', signal='all', mechanic='', curated_only=False,
                      capacity=5, estimates=None, mechanic_estimates=None, use_team_history=False, cost_limit=None):
    start = end - timedelta(days=6)
    team_rounds = None
    if use_team_history:
        with closing(get_db_connection()) as conn:
            team_rounds = tested_by_mechanic(conn)
    days = []
    groups = defaultdict(list)
    for offset in range(7):
        # Each day has its own lookback. Never bridge a gap or rank only the five
        # visible cards, which would hide consistent lower-placed mechanics.
        radar = research_picks(start + timedelta(days=offset), country=country, signal=signal, mechanic=mechanic,
                               curated_only=curated_only, capacity=capacity, estimates=estimates,
                               mechanic_estimates=mechanic_estimates, use_team_history=use_team_history,
                               team_rounds=team_rounds, cost_limit=cost_limit, include_opportunities=True,
                               opportunity_limit=None)['opportunities']
        days.append(dict(date=radar['date'], games=radar['total'], eligible=radar['eligible'],
                         missing_previous=radar.get('missing_previous')))
        for card in radar['items']:
            groups[card['mechanic']].append((radar['date'], card))

    items = []
    for name, observations in groups.items():
        latest, card = observations[-1]
        scores = [{'date': day, 'base': row['score'], 'points': row.get('priority_score', row['score'])}
                  for day, row in observations]
        items.append(dict(mechanic=name, points=sum(s['points'] for s in scores), scores=scores,
                          last_signal=latest, card=card))
    items.sort(key=lambda x: (-x['points'], -len(x['scores']), -date.fromisoformat(x['last_signal']).toordinal(),
                              x['mechanic']))
    report = dict(start=start.isoformat(), end=end.isoformat(), days=days, eligible=len(items), items=items[:3],
                  covered=sum(d['games'] > 0 for d in days),
                  comparable=sum(d['games'] > 0 and not d['missing_previous'] for d in days),
                  country=country, signal=signal, mechanic=mechanic, curated_only=curated_only, capacity=capacity,
                  use_team_history=use_team_history,
                  cost_limit=float(cost_limit) if use_team_history and cost_limit is not None else None)
    report['summary'] = _summary(report)
    report['markdown'] = _markdown(report)
    return report


def _summary(report):
    scope = [markdown_text(report['country'].upper()) or 'Mọi thị trường', SIGNAL_NAMES[report['signal']],
             markdown_text(report['mechanic']) or 'Mọi cơ chế',
             'Chỉ nhãn đã duyệt' if report['curated_only'] else 'Gồm cả nhãn suy đoán']
    budget = f"{report['capacity']} ngày công mỗi prototype"
    if report['cost_limit'] is not None:
        budget += f" · Trần chi phí {report['cost_limit']:,.2f} USD mỗi vòng"
    else:
        budget += ' · Chưa đặt giới hạn USD'
    lines = [' · '.join(scope),
             f"Có bảng xếp hạng trong {report['covered']}/7 ngày. Có bảng cùng phạm vi của ngày liền trước "
             f"để đối chiếu trong {report['comparable']}/7 ngày."]
    missing = [d['date'] for d in report['days'] if not d['games']]
    gaps = [d['date'] for d in report['days'] if d['missing_previous']]
    if missing:
        lines.append('Thiếu bảng dùng được vào ' + ', '.join(missing) + '.')
    if gaps:
        lines.append('Thiếu mốc hôm trước khi xét ngày ' + ', '.join(gaps) + '.')
    lines.extend([f'Ngân sách · {budget}.',
                  'Điểm tuần là tổng điểm Radar của những ngày có tín hiệu, mỗi ngày tối đa 100 điểm. '
                  'Khi bằng điểm, ưu tiên số ngày có tín hiệu, ngày gần nhất rồi tên cơ chế.',
                  'Dùng nhãn và kế hoạch hiện tại. Phạm vi Unity và KPI là đề xuất. Chốt ngưỡng KPI trước khi thử.'])
    if report['use_team_history']:
        lines.append('Điểm từng ngày đã xét sổ hiện tại của đội ở mọi thị trường. '
                     'Mỗi tiêu chí cần ít nhất 3 vòng có số liệu.')
    if not report['items']:
        lines.append('Chưa có cơ chế đủ tín hiệu trong tuần. Kiểm tra lại ngày và bộ lọc Radar.')
    return lines


def _markdown(report):
    lines = [f"# Đề xuất prototype Unity · {report['start']} → {report['end']}", '',
             *['- ' + line for line in report['summary']]]
    for rank, item in enumerate(report['items'], 1):
        card = item['card']
        lead = card['references'][0]
        effort = card['effort']
        if effort is None:
            estimate = 'Chưa ước tính ngày công'
        else:
            source = 'theo cơ chế' if card['effort_source'] == 'mechanic' else 'theo game dẫn đầu'
            estimate = f"Ước tính {effort}/{report['capacity']} ngày công ({source})"
            if effort > report['capacity']:
                estimate += f" · Vượt {effort - report['capacity']} ngày công"
        evidence = ' · '.join(f"{s['date']} ({s['points']})" for s in item['scores'])
        lines.extend(['', f"## {rank}. {item['mechanic']} · {item['points']} điểm tuần · {len(item['scores'])} ngày có tín hiệu",
                      f"- **Điểm theo ngày** · {evidence}",
                      f"- **Radar ngày {item['last_signal']}** · {card['decision']}. {card['next_step']}",
                      f"- **Game tham khảo** · {markdown_text(reference_text(lead))}",
                      f"- **Thử nghiệm** · {card['experiment']}",
                      f"- **Unity** · {card['loop']}. {card['scope']}",
                      f"- **Ngày công** · {estimate}", f"- **KPI cần đo** · {card['metric']}"])
        if team := card.get('team'):
            kpi = team['kpi']
            history = f"{kpi['hits']}/{kpi['count']} vòng đạt KPI" if kpi['count'] else 'Chưa đo KPI'
            for key, unit in [('effort', 'ngày công'), ('cost', 'USD')]:
                factor = team[key]
                if factor and factor['count']:
                    history += f" · {factor['hits']}/{factor['count']} vòng trong giới hạn {unit}"
            lines.append(f"- **Sổ của đội** · {history} · Điểm ngày gần nhất {card['score']} → {card['priority_score']}")
    return '\n'.join(lines) + '\n'


def save_weekly_prototypes(day):
    """Refresh the rolling seven-day digest alongside the daily post-crawl report."""
    report = weekly_prototypes(day)
    path = config.DB_PATH.parent / 'opportunities' / 'weekly-latest.md'
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(report['markdown'], encoding='utf-8')
    tmp.replace(path)
    return path
