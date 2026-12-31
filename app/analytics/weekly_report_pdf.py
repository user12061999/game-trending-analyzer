"""Portable weekly reports rendered entirely from stored, structured observations."""

from datetime import date
from html import escape
import io
from pathlib import Path
import threading
from urllib.parse import urlsplit

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (LongTable, PageBreak, Paragraph, SimpleDocTemplate,
                               Spacer, TableStyle)


FONT_PATH = Path(__file__).resolve().parents[1] / 'assets/fonts/RadarReportSans-Regular.ttf'
FONT_NAME = 'RadarReportSans'
_render_lock = threading.Lock()
INK = colors.HexColor('#17243b')
MUTED = colors.HexColor('#526176')
ACCENT = colors.HexColor('#334ac0')
WIDTH = A4[0] - 88
PLATFORMS = {'pc_steam': 'Steam', 'mobile_appstore': 'App Store', 'mobile_googleplay': 'Google Play'}
RANKINGS = {'top_free': 'Top Free', 'top_grossing': 'Top Grossing', 'most_played': 'Most Played',
            'external_top_free': 'Top Free (nguồn ngoài)', 'external_top_grossing': 'Top Grossing (nguồn ngoài)'}


def _scope(row):
    return ' / '.join((PLATFORMS.get(row['platform'], row['platform']), row['country'].upper(),
                       RANKINGS.get(row['ranking_type'], row['ranking_type'])))


def _date(stamp):
    if not stamp:
        return 'Chưa có'
    parsed = date.fromisoformat(stamp)
    return f'{parsed.day:02d}/{parsed.month:02d}/{parsed.year:04d}'


def render_weekly_pdf(report):
    """Return an embedded-font PDF; never fetch URLs, call AI, or change application data."""
    # ReportLab dynamic font subsets are shared globally. Serializing these short
    # renders avoids simultaneous font registration/subset mutation.
    with _render_lock:
        if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH)))
        return _render(report)


def _render(report):
    output = io.BytesIO()
    window = report['window']
    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=44, leftMargin=44,
                            topMargin=54, bottomMargin=48, pageCompression=1,
                            title=f"Báo cáo tuần {_date(window['start'])} - {_date(window['end'])}",
                            author='Game Market Radar', allowSplitting=1)
    styles = {
        'body': ParagraphStyle('body', fontName=FONT_NAME, fontSize=9.4, leading=14,
                               textColor=INK, spaceAfter=7, wordWrap='CJK'),
        'small': ParagraphStyle('small', fontName=FONT_NAME, fontSize=8, leading=11.5,
                                textColor=MUTED, spaceAfter=6, wordWrap='CJK'),
        'title': ParagraphStyle('title', fontName=FONT_NAME, fontSize=24, leading=31,
                                textColor=INK, spaceAfter=9),
        'heading': ParagraphStyle('heading', fontName=FONT_NAME, fontSize=14, leading=20,
                                  textColor=ACCENT, spaceBefore=13, spaceAfter=8, keepWithNext=True),
        'cell': ParagraphStyle('cell', fontName=FONT_NAME, fontSize=8, leading=11.5,
                               textColor=INK, wordWrap='CJK'),
        'headcell': ParagraphStyle('headcell', fontName=FONT_NAME, fontSize=8, leading=11,
                                   textColor=colors.white, wordWrap='CJK'),
    }
    glyphs = pdfmetrics.getFont(FONT_NAME).face.charToGlyph
    missing_glyphs = set()

    def text(value):
        value = str(value if value is not None else '')
        result = []
        for char in value:
            if ord(char) in (9, 10, 13):
                result.append(' ')
            elif ord(char) < 32:
                continue
            elif ord(char) in glyphs:
                result.append(char)
            else:
                missing_glyphs.add(ord(char))
                result.append(f'[U+{ord(char):04X}]')
        return escape(''.join(result), quote=True)

    def paragraph(value, style='body', keep=False):
        item = Paragraph(text(value), styles[style])
        if keep:
            item.keepWithNext = True
        return item

    def heading(value):
        return paragraph(value, 'heading')

    def table(headers, rows, widths):
        data = [[paragraph(label, 'headcell') for label in headers]]
        data += [[paragraph(cell, 'cell') for cell in row] for row in rows]
        grid = LongTable(data, colWidths=widths, repeatRows=1, hAlign='LEFT',
                         splitByRow=1, splitInRow=1)
        grid.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), ACCENT),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f3f6fb')]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ('LINEBELOW', (0, 0), (-1, 0), .7, ACCENT),
            ('LINEBELOW', (0, 1), (-1, -1), .3, colors.HexColor('#dce3ef')),
        ]))
        return grid

    story = [paragraph('GAME MARKET RADAR  /  NGHIÊN CỨU THỊ TRƯỜNG', 'small'),
             paragraph('Báo cáo tuần', 'title'),
             paragraph(f"{_date(window['start'])} - {_date(window['end'])}"),
             paragraph(f"Đối chiếu {_date(window['previous_start'])} - {_date(window['previous_end'])}", 'small'),
             paragraph(report['data_note'], 'small')]
    summary = report['summary']
    coverage = report['coverage']
    story += [table(['Game duy nhất kỳ này', 'Bản ghi BXH kỳ này / trước', 'Ngày có BXH kỳ này / trước'],
                    [[f"{summary['unique_games']:,}", f"{summary['current_records']:,} / {summary['previous_records']:,}",
                      f"{coverage['current_days']}/7  /  {coverage['previous_days']}/7"]],
                    [WIDTH * .31, WIDTH * .31, WIDTH * .38]),
              heading('01  Độ phủ dữ liệu theo ngày'),
              paragraph('Đối chiếu với cấu hình nguồn hiện tại. Có bản ghi chưa đồng nghĩa bảng đã đủ hạng. '
                        'Các số dưới đây đếm BXH, không đếm mẫu Search hoặc Steam activity.', 'small')]
    audit = report['coverage_audit']
    daily = audit['daily']
    day_rows = []
    for old, current in zip(daily[:7], daily[7:]):
        def state(row):
            pending = row['failed_charts'] + row['partial_charts'] + row['missing_charts'] + row['changed_config_charts']
            return f"{row['complete_charts']}/{audit['expected_charts']} | {row['unverified_charts']} | {pending}"
        day_rows.append([_date(old['date']), state(old), _date(current['date']), state(current)])
    story += [table(['Kỳ trước', 'Đủ / kỳ vọng | Chưa xác minh | Còn thiếu/lỗi',
                     'Kỳ này', 'Đủ / kỳ vọng | Chưa xác minh | Còn thiếu/lỗi'],
                    day_rows, [77, WIDTH / 2 - 77, 77, WIDTH / 2 - 77]),
              Spacer(1, 8)]
    for key, label in (('current', 'Kỳ này'), ('previous', 'Kỳ trước')):
        dates = ', '.join(_date(stamp) for stamp in report['missing_dates'][key])
        story.append(paragraph(f"{label} - ngày không có bản ghi BXH: {dates or 'Không có'}.", 'small'))
    story.append(paragraph('Ngày có bản ghi được tính trên các BXH đã quan sát. Audit dùng các nguồn đang cấu hình, '
                           'kể cả nguồn chưa từng thu thập, nên hai phạm vi có thể khác nhau.', 'small'))

    story += [PageBreak(), heading('02  Phạm vi so sánh từng bảng'),
              paragraph('So sánh vào/rời Top dùng lần thu thập cuối mỗi kỳ và chỉ thực hiện khi cả hai bảng đủ '
                        'cùng số hạng. Các ngày dùng để so sánh được ghi riêng; chúng có thể khác ngày cuối kỳ.', 'small')]
    chart_rows = []
    for chart in report['coverage_by_chart']:
        comparison = (f"Bỏ qua: {chart['skip_reason']}" if chart['skip_reason'] else
                      f"{_date(chart['previous_date'])} - {_date(chart['current_date'])}")
        chart_rows.append([_scope(chart), f"{chart['current_days']}/7 | {chart['previous_days']}/7", comparison])
    if chart_rows:
        story.append(table(['Bảng đã quan sát', 'Ngày có bản ghi kỳ này | trước', 'Vào/rời Top'],
                           chart_rows, [WIDTH * .35, WIDTH * .20, WIDTH * .45]))
    else:
        story.append(paragraph('Chưa có BXH để đối chiếu trong hai kỳ.'))

    story += [heading('03  Biến động trong mẫu theo dõi'),
              paragraph('Các vị trí ở thị trường hoặc loại bảng khác nhau được giữ riêng. Vào hoặc rời Top '
                        'không cho biết game vừa ra mắt hay đã ngừng hoạt động.', 'small')]
    comparable = any(not chart['skip_reason'] for chart in report['coverage_by_chart'])
    for label, key in (('Vào Top', 'entered'), ('Rời Top', 'exited')):
        games = sorted(report[key], key=lambda game: (game['title'], _scope(game)))
        story.append(heading(f'{label} so với kỳ trước'))
        if not comparable:
            story.append(paragraph('Chưa đủ dữ liệu để kết luận vào/rời Top.'))
        elif not games:
            story.append(paragraph('Không có thay đổi trên các bảng đủ điều kiện so sánh.'))
        else:
            story.append(paragraph(f'Hiển thị {min(len(games), 10)}/{len(games)} vị trí, xếp theo tên game.', 'small', keep=True))
            story.append(table(['Game', 'Bảng', 'Hạng / ngày quan sát'],
                               [[game['title'], _scope(game), f"#{game['rank']} / {_date(game['snapshot_date'])}"]
                                for game in games[:10]], [WIDTH * .39, WIDTH * .37, WIDTH * .24]))
    story.append(heading('Tăng trưởng bền vững'))
    if report['breakouts']:
        story.append(paragraph(f"Hiển thị tối đa 10/{len(report['breakouts'])} tín hiệu trong mẫu.", 'small', keep=True))
        story.append(table(['Game / bảng', 'Hạng đầu - cuối', 'Số lần quan sát'],
                           [[f"{game['title']} / {_scope(game)}", f"#{game['start_rank']} - #{game['current_rank']}",
                             game['observations']] for game in report['breakouts'][:10]],
                           [WIDTH * .6, WIDTH * .2, WIDTH * .2]))
    else:
        story.append(paragraph('Chưa đủ tín hiệu tăng trưởng bền vững. Thiếu dữ liệu không chứng minh không có biến động.'))
    trends = report['genre_trends']
    story.append(heading('Thay đổi thể loại trong mẫu'))
    if trends['has_comparison']:
        story += [paragraph('Tỷ trọng có trọng số thứ hạng trong mẫu Top 50, không đại diện thị phần toàn ngành. '
                            'Hiển thị tối đa 10 thể loại.', 'small', keep=True),
                  table(['Thể loại', 'Tỷ trọng kỳ này', 'Chênh lệch (điểm %)'],
                        [[genre['genre'], f"{genre['share_pct']:.1f}%", f"{genre['delta_pp']:+.1f}"]
                         for genre in trends['genres'][:10]], [WIDTH * .50, WIDTH * .25, WIDTH * .25])]
    else:
        story.append(paragraph('Chưa đủ dữ liệu cho cả hai kỳ.'))

    story += [PageBreak(), heading('04  Nguồn và giới hạn diễn giải'),
              paragraph('Nguồn bên dưới được ghi trên các snapshot BXH thuộc cả hai kỳ. Xuất PDF chỉ đọc '
                        'dữ liệu đã lưu, không truy cập lại hoặc xác minh độc lập nội dung nguồn.', 'small')]
    for number, url in enumerate(report['sources'], 1):
        # All visible text is escaped independently of active PDF link targets.
        parts = urlsplit(url)
        if parts.scheme in ('http', 'https') and parts.netloc and not parts.username and not parts.password:
            label = f'{number:02d}. {url}'
            story.append(Paragraph(f'<link href="{escape(url, quote=True)}" color="#334ac0">{text(label)}</link>',
                                   styles['small']))
    if not report['sources']:
        story.append(paragraph('Chưa có URL nguồn BXH được lưu trong hai kỳ.'))
    story += [heading('Cách đọc báo cáo'),
              paragraph('Doanh thu và lượt tải khi có hiển thị là ước tính theo kịch bản mô hình, '
                        'không phải số liệu thực tế. Báo cáo này không cộng doanh thu từ các ngày thiếu hoặc '
                        'quy đổi kết quả tìm kiếm thành doanh thu.', 'small')]
    for limitation in audit['limitations']:
        story.append(paragraph(f'- {limitation}', 'small'))
    story.append(paragraph('Các so sánh cũ có thể sử dụng lịch sử chính thức trước khi có manifest; '
                           'audit vẫn giữ riêng các ngày chưa xác minh. Nên đối chiếu nguồn và độ phủ trước khi dùng tín hiệu.', 'small'))
    if missing_glyphs:
        story.append(paragraph('Ký tự ngoài bộ font nhúng được ghi bằng mã [U+...], để giữ dấu vết tên gốc.', 'small'))
    story += [Spacer(1, 10), paragraph(f"Tạo từ dữ liệu đã lưu lúc {report['generated_at']} (giờ máy chạy ứng dụng).", 'small')]

    def page_frame(canvas, document):
        canvas.saveState()
        canvas.setFont(FONT_NAME, 7.5)
        canvas.setFillColor(MUTED)
        if document.page > 1:
            canvas.drawString(44, A4[1] - 32, 'GAME MARKET RADAR  /  BÁO CÁO TUẦN')
        canvas.setStrokeColor(colors.HexColor('#dce3ef'))
        canvas.line(44, 35, A4[0] - 44, 35)
        canvas.drawString(44, 23, f"{_date(window['start'])} - {_date(window['end'])} | Mẫu game được theo dõi")
        canvas.drawRightString(A4[0] - 44, 23, f'Trang {document.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=page_frame, onLaterPages=page_frame)
    return output.getvalue()
