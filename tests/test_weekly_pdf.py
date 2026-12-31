"""Weekly PDFs use stored evidence, embedded Unicode fonts and safe public links."""

import io
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from pypdf import PdfReader
import pytest

from app.analytics.report_generator import ReportGenerator
from app.analytics.weekly_report_pdf import render_weekly_pdf
from app.database.db import get_db_connection
from app.routers.market import router
from app.services.chart_sources import record_chart_run
from tests.conftest import make_record


@pytest.fixture()
def pdf_client(temp_db, monkeypatch):
    def unexpected_network(*args, **kwargs):
        raise AssertionError("PDF exports must not make network requests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", unexpected_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", unexpected_network)
    app = FastAPI()
    app.include_router(router)
    # This isolated router has no application lifespan, scheduler or startup crawl.
    client = TestClient(app)
    yield client
    client.close()


def _table_counts():
    conn = get_db_connection()
    try:
        return {name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                for name in ("market_reports", "snapshots", "chart_runs")}
    finally:
        conn.close()


def _text(reader):
    return "\n".join(page.extract_text() for page in reader.pages)


def _embedded_font_streams(reader):
    streams = []
    for page in reader.pages:
        resources = page["/Resources"].get_object()
        for font_ref in resources.get("/Font", {}).get_object().values():
            font = font_ref.get_object()
            fonts = [font] + [child.get_object() for child in font.get("/DescendantFonts", [])]
            for candidate in fonts:
                if "/FontDescriptor" in candidate:
                    descriptor = candidate["/FontDescriptor"].get_object()
                    if "/FontFile2" in descriptor:
                        streams.append(descriptor["/FontFile2"].get_object().get_data())
    return streams


def _links(reader):
    links = []
    for page in reader.pages:
        for annotation_ref in page.get("/Annots", []):
            annotation = annotation_ref.get_object()
            action = annotation.get("/A")
            if action and action.get_object().get("/S") == "/URI":
                links.append(str(action.get_object()["/URI"]))
    return links


def test_pdf_download_preserves_unicode_sources_and_observation_gaps_without_writing(pdf_client, insert, today):
    end = today - timedelta(days=2)
    previous = end - timedelta(days=7)
    current_source = "https://charts.example/current?country=us&token=private-bearer#private-fragment"
    old_source = "http://charts.example/previous?country=us"
    titles = ["Trò chơi Việt", "星の物語", "한국 모험", "中国游戏", "A <b>literal</b> & friends"]
    for day, source, games in ((previous, old_source, [f"Old {i}" for i in range(len(titles))]),
                               (end, current_source, titles)):
        rows = [{**make_record(f"{day}-{rank}", rank, day, title=title),
                 "rank_source": "official_chart", "source_url": source}
                for rank, title in enumerate(games, 1)]
        insert(rows)
        record_chart_run(rows, "mobile_appstore", "us", "top_grossing", len(rows))
    sample_day = end - timedelta(days=1)
    insert([{**make_record("search-only", 1, sample_day, platform="mobile_googleplay",
                          ranking_type="search_free", title="SAMPLE MUST NOT APPEAR"),
             "source_url": "https://charts.example/search"}])
    before = _table_counts()

    # Default date comes from the latest stored observation, not the system date.
    response = pdf_client.get("/api/report/weekly.pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == f'attachment; filename="game_market_weekly_{end.isoformat()}.pdf"'
    assert response.headers["cache-control"] == "no-store"
    assert response.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(response.content), strict=True)
    text = _text(reader)
    assert len(reader.pages) >= 3
    for title in titles:
        assert title in text
    assert "không phải số liệu thực tế" in text
    assert "cấu hình nguồn hiện tại" in text
    missing_section = text.split("Kỳ này - ngày không có bản ghi BXH:", 1)[1].split("Kỳ trước -", 1)[0]
    assert f"{sample_day:%d/%m/%Y}" in missing_section
    assert "SAMPLE MUST NOT APPEAR" not in text
    assert "private-" not in text
    assert set(_links(reader)) == {"https://charts.example/current?country=us", old_source}
    for number, page in enumerate(reader.pages, 1):
        assert f"Trang {number}" in page.extract_text()
    streams = _embedded_font_streams(reader)
    assert streams and all(len(stream) > 1000 for stream in streams)
    assert _table_counts() == before

    report = ReportGenerator().generate_market_report(end.isoformat(), period="weekly", persist=False)
    assert sample_day.isoformat() in report["missing_dates"]["current"]
    assert end.isoformat() not in report["missing_dates"]["current"]
    assert _table_counts() == before


def test_empty_database_pdf_explains_missing_evidence_without_writes(pdf_client, today):
    before = _table_counts()
    response = pdf_client.get("/api/report/weekly.pdf", params={"target_date": today.isoformat()})
    assert response.status_code == 200
    reader = PdfReader(io.BytesIO(response.content))
    text = _text(reader)
    assert "Chưa có BXH để đối chiếu trong hai kỳ" in text
    assert "Chưa đủ dữ liệu để kết luận vào/rời Top" in text
    assert "Chưa có URL nguồn BXH" in text
    assert "Thiếu dữ liệu không chứng minh không có biến động" in text
    assert "không phải số liệu thực tế" in text
    assert not _links(reader)
    assert _table_counts() == before == {"market_reports": 0, "snapshots": 0, "chart_runs": 0}


@pytest.mark.parametrize("invalid", ["not-a-date", "2026-02-30", "0001-01-01", "0001-01-13",
                                     (date.today() + timedelta(days=1)).isoformat()])
def test_pdf_invalid_windows_return_422_without_persisting(pdf_client, invalid):
    before = _table_counts()
    response = pdf_client.get("/api/report/weekly.pdf", params={"target_date": invalid})
    assert response.status_code == 422
    assert _table_counts() == before


def test_pdf_wraps_very_long_game_names_sources_and_many_chart_rows(pdf_client, today):
    report = ReportGenerator().generate_market_report(today.isoformat(), period="weekly", persist=False)
    chart = {"platform": "mobile_appstore", "country": "us", "ranking_type": "top_grossing",
             "current_days": 1, "previous_days": 1, "current_date": today.isoformat(),
             "previous_date": (today - timedelta(days=7)).isoformat(), "skip_reason": None}
    report["coverage_by_chart"] = [{**chart, "country": f"scope-{i}"} for i in range(55)]
    long_title = "Trò chơi 日本語 한국어 中文 <literal> & " + "longname" * 500
    report["entered"] = [{**chart, "title": long_title, "rank": 1, "snapshot_date": today.isoformat()}]
    report["sources"] = ["https://source.example/" + "segment" * 400 + "?country=us"]
    before = _table_counts()

    content = render_weekly_pdf(report)

    reader = PdfReader(io.BytesIO(content), strict=True)
    text = _text(reader)
    assert len(reader.pages) > 4
    assert "Trò chơi 日本語 한국어 中文 <literal> &" in text
    assert "scope-54".upper() in text
    # Wrapped link lines each receive an annotation with the same safe target.
    assert set(_links(reader)) == set(report["sources"])
    assert "Cách đọc báo cáo" in text
    assert _table_counts() == before


def test_pdf_marks_characters_outside_embedded_font_instead_of_silent_missing_glyph(pdf_client, today):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from app.analytics.weekly_report_pdf import FONT_NAME, FONT_PATH

    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH)))
    codepoint = 0x10FFFF
    assert codepoint not in pdfmetrics.getFont(FONT_NAME).face.charToGlyph
    report = ReportGenerator().generate_market_report(today.isoformat(), period="weekly", persist=False)
    report["data_note"] += f" Tên gốc chứa ký tự {chr(codepoint)}."

    reader = PdfReader(io.BytesIO(render_weekly_pdf(report)))
    text = _text(reader)
    assert "[U+10FFFF]" in text
    assert "Ký tự ngoài bộ font nhúng được ghi bằng mã [U+...]" in text
