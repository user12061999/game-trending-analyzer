"""Fetches and caches real gameplay screenshots from Steam, App Store, and Google Play."""

import json
import logging
import re
import urllib.parse
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx
from google_play_scraper import app as gp_app

from app.crawlers.google_play_crawler import COUNTRY_LANG_MAP
from app.database.db import get_db_connection

logger = logging.getLogger(__name__)

CACHE_TTL_DAYS = 7
STEAM_ASSET_CDN = "https://shared.fastly.steamstatic.com/store_item_assets/"


def _detect_store(game_id: str, platform: str = "", store_url: str = "") -> str:
    gid = (game_id or "").strip()
    plat = (platform or "").lower()
    url = (store_url or "").lower()
    if "appstore" in plat or gid.startswith("ios_") or "apps.apple.com" in url:
        return "appstore"
    if "googleplay" in plat or gid.startswith("gp_") or "play.google.com" in url:
        return "googleplay"
    if "steam" in plat or gid.isdigit() or "steampowered.com" in url:
        return "steam"
    return "unknown"


def _read_cache(game_id: str) -> Optional[Dict[str, Any]]:
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT platform, screenshots_json, source, updated_at FROM game_media_cache WHERE game_id = ?",
            (game_id,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    try:
        updated = datetime.strptime(row["updated_at"], "%Y-%m-%d %H:%M:%S")
        if datetime.now() - updated > timedelta(days=CACHE_TTL_DAYS):
            return None
        shots = json.loads(row["screenshots_json"] or "[]")
        if not shots:
            return None
        return {
            "game_id": game_id,
            "platform": row["platform"],
            "screenshots": shots,
            "source": row["source"] or "Store Cache",
            "cached": True,
        }
    except Exception:
        return None


def _write_cache(game_id: str, platform: str, screenshots: List[str], source: str) -> None:
    if not screenshots:
        return
    conn = get_db_connection()
    try:
        conn.execute(
            """
            INSERT INTO game_media_cache (game_id, platform, screenshots_json, source, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(game_id) DO UPDATE SET
                platform = excluded.platform,
                screenshots_json = excluded.screenshots_json,
                source = excluded.source,
                updated_at = excluded.updated_at
            """,
            (
                game_id,
                platform,
                json.dumps(screenshots),
                source,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        conn.commit()
    except Exception as e:
        logger.debug("Failed to cache screenshots for %s: %s", game_id, e)
    finally:
        conn.close()


def _dedupe(urls: List[str]) -> List[str]:
    seen = set()
    out = []
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def _fetch_appstore_screenshots(game_id: str, country: str, store_url: str) -> List[str]:
    m = re.search(r"id(\d+)", store_url or "")
    num_id = re.sub(r"[^\d]", "", game_id) or (m.group(1) if m else "")
    if not num_id:
        return []

    countries = []
    c = (country or "us").lower()
    if c != "global" and len(c) == 2:
        countries.append(c)
    if "us" not in countries:
        countries.append("us")

    with httpx.Client(timeout=8, headers={"User-Agent": "Mozilla/5.0"}) as client:
        for cc in countries:
            try:
                resp = client.get(f"https://itunes.apple.com/lookup?id={num_id}&country={cc}")
                if resp.status_code != 200:
                    continue
                results = resp.json().get("results", [])
                if not results:
                    continue
                item = results[0]
                shots = list(item.get("screenshotUrls") or [])
                if len(shots) < 3:
                    shots.extend(item.get("ipadScreenshotUrls") or [])
                shots = _dedupe(shots)
                if shots:
                    return shots
            except Exception as e:
                logger.debug("App Store screenshot lookup failed (%s/%s): %s", num_id, cc, e)
    return []


def _fetch_googleplay_screenshots(game_id: str, country: str, store_url: str) -> List[str]:
    pkg = game_id[3:] if game_id.startswith("gp_") else ""
    if not pkg and store_url:
        m = re.search(r"[?&]id=([A-Za-z0-9._]+)", store_url)
        if m:
            pkg = m.group(1)
    if not pkg:
        return []

    c = (country or "us").lower()
    attempts = []
    if c != "global" and len(c) == 2:
        attempts.append((COUNTRY_LANG_MAP.get(c, "en"), c))
    if ("en", "us") not in attempts:
        attempts.append(("en", "us"))

    for lang, cc in attempts:
        try:
            data = gp_app(pkg, lang=lang, country=cc)
            shots = _dedupe(list(data.get("screenshots") or []))
            if shots:
                return shots
        except Exception as e:
            logger.debug("Google Play screenshot fetch failed (%s/%s): %s", pkg, cc, e)
    return []


def _fetch_steam_screenshots(game_id: str) -> List[str]:
    num_id = re.sub(r"[^\d]", "", game_id)
    if not num_id:
        return []
    appid = int(num_id)

    payload = {
        "ids": [{"appid": appid}],
        "context": {"country_code": "US"},
        "data_request": {"include_screenshots": True},
    }
    browse_url = (
        "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json="
        + urllib.parse.quote(json.dumps(payload))
    )

    try:
        with httpx.Client(timeout=8, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = client.get(browse_url)
            if resp.status_code == 200:
                items = resp.json().get("response", {}).get("store_items", [])
                if items:
                    ss_obj = items[0].get("screenshots") or {}
                    entries = list(ss_obj.get("all_ages_screenshots") or [])
                    if not entries:
                        entries = list(ss_obj.get("mature_content_screenshots") or [])
                    urls = [
                        STEAM_ASSET_CDN + e["filename"]
                        for e in entries
                        if e.get("filename")
                    ]
                    urls = _dedupe(urls)
                    if urls:
                        return urls
    except Exception as e:
        logger.debug("Steam IStoreBrowseService screenshot fetch failed (%s): %s", appid, e)

    # Secondary fallback if store.steampowered.com is reachable
    try:
        with httpx.Client(timeout=4, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = client.get(f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=us&l=en")
            if resp.status_code == 200:
                app_data = resp.json().get(str(appid), {})
                if app_data.get("success"):
                    entries = app_data.get("data", {}).get("screenshots", [])
                    urls = _dedupe([e.get("path_full", "") for e in entries])
                    if urls:
                        return urls
    except Exception as e:
        logger.debug("Steam appdetails fallback failed (%s): %s", appid, e)

    return []


def fetch_game_screenshots(
    game_id: str,
    platform: str = "",
    country: str = "us",
    store_url: str = "",
    limit: int = 8,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Returns real store gameplay screenshots for a game, cached in SQLite."""
    cache_id = json.dumps([platform, country, game_id])
    if not force_refresh:
        cached = _read_cache(cache_id)
        if cached:
            cached['game_id'] = game_id
            cached["screenshots"] = cached["screenshots"][:limit]
            return cached

    store = _detect_store(game_id, platform, store_url)
    screenshots: List[str] = []
    source = ""

    if store == "appstore":
        screenshots = _fetch_appstore_screenshots(game_id, country, store_url)
        source = "Apple App Store"
    elif store == "googleplay":
        screenshots = _fetch_googleplay_screenshots(game_id, country, store_url)
        source = "Google Play Store"
    elif store == "steam":
        screenshots = _fetch_steam_screenshots(game_id)
        source = "Steam Store API"

    if screenshots:
        _write_cache(cache_id, platform or store, screenshots, source)

    return {
        "game_id": game_id,
        "platform": platform or store,
        "screenshots": screenshots[:limit],
        "source": source or store,
        "cached": False,
        "note": None if screenshots else "Không lấy được ảnh gameplay từ cửa hàng (kết nối bị chặn hoặc game chưa công khai ảnh).",
    }
