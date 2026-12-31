"""The dashboard's frontend dependencies must work without a CDN connection."""

import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import pytest

from app.config import BASE_DIR


VENDOR_DIR = BASE_DIR / "app" / "static" / "vendor"
VENDOR_ASSETS = {
    "tailwind.min.css": {"text/css"},
    "chart.umd.min.js": {"application/javascript", "text/javascript"},
    "lucide.min.js": {"application/javascript", "text/javascript"},
}


@pytest.fixture()
def frontend_client(temp_db):
    from app.main import app

    # No lifespan context: static/page requests must not schedule crawls.
    return TestClient(app)


def test_dashboard_loads_scripts_and_styles_from_local_static_files(frontend_client):
    response = frontend_client.get("/")
    assert response.status_code == 200
    soup = BeautifulSoup(response.text, "html.parser")
    assets = [tag["src"] for tag in soup.select("script[src]")]
    assets += [tag["href"] for tag in soup.select('link[rel~="stylesheet"][href]')]
    assert assets
    for asset in assets:
        parsed = urlsplit(asset)
        assert not parsed.scheme and not parsed.netloc, asset
        assert parsed.path.startswith("/static/"), asset
        assert (BASE_DIR / "app" / parsed.path.lstrip("/")).is_file(), asset

    required = {f"/static/vendor/{name}" for name in VENDOR_ASSETS}
    assert required <= {urlsplit(asset).path for asset in assets}
    assert "tailwind.config" not in response.text
    assert "cdn.tailwindcss.com" not in response.text


@pytest.mark.parametrize("name,mime_types", VENDOR_ASSETS.items())
def test_vendor_assets_are_served_with_browser_usable_mime(frontend_client, name, mime_types):
    response = frontend_client.get(f"/static/vendor/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"].split(";", 1)[0] in mime_types
    assert response.content == (VENDOR_DIR / name).read_bytes()
    assert response.content


def test_vendor_manifest_checksums_and_license_files_match_committed_assets():
    manifest = json.loads((VENDOR_DIR / "manifest.json").read_text(encoding="utf-8"))
    packages = manifest["packages"]
    assert {"tailwindcss", "chart.js", "lucide"} <= {item["name"] for item in packages}
    recorded_paths = set()
    vendor_root = VENDOR_DIR.resolve()
    for package in packages:
        assert package["version"], package["name"]
        assert package["files"], package["name"]
        assert any("LICENSE" in Path(item["path"]).name.upper() for item in package["files"]), package["name"]
        for item in package["files"]:
            relative_path = item["path"]
            asset_path = (VENDOR_DIR / relative_path).resolve()
            assert asset_path.is_relative_to(vendor_root), relative_path
            actual_sha256 = hashlib.sha256(asset_path.read_bytes()).hexdigest()
            assert actual_sha256 == item["sha256"], relative_path
            recorded_paths.add(relative_path)
    assert set(VENDOR_ASSETS) <= recorded_paths


def test_exported_pitch_deck_contains_its_styles_for_offline_use():
    from app.analytics.pitch_deck_generator import PitchDeckGenerator

    html = PitchDeckGenerator().generate_deck_html(game_title="Offline Pitch")
    soup = BeautifulSoup(html, "html.parser")
    assert soup.title.get_text() == "Offline Pitch - Executive Studio Pitch Deck"
    assert not soup.select("script[src]")
    assert not soup.select('link[rel~="stylesheet"][href]')
    styles = "\n".join(tag.get_text() for tag in soup.find_all("style"))
    assert ".space-y-12" in styles, "Tailwind must also scan pitch-specific utilities"
    assert "cdn.tailwindcss.com" not in html


def test_local_image_placeholder_is_served_as_valid_svg(frontend_client):
    response = frontend_client.get("/static/radar.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].split(";", 1)[0] == "image/svg+xml"
    assert ElementTree.fromstring(response.content).tag == "{http://www.w3.org/2000/svg}svg"
