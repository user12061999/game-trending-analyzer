"""Read-only, fixed store endpoints for monitored games and dated review samples."""

from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from app.crawlers.http_utils import get_with_retry, call_with_retry

LANGUAGES = {"vn": "vi", "jp": "ja", "kr": "ko", "de": "de", "br": "pt", "th": "th", "tw": "zh-TW"}


def iso_timestamp(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(value, timezone.utc)
    elif isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    # Store APIs without a timezone are kept as reported wall time; no local-time shift.
    return value.isoformat(timespec="seconds")


class StoreClient:
    def _json(self, url, params=None):
        with httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": "GameMarketRadar/1.2"}) as client:
            response = get_with_retry(client, url, params=params)
            response.raise_for_status()
            return response.json()

    def metadata(self, target):
        gid, platform, country = target["game_id"], target["platform"], target["country"]
        if platform == "mobile_appstore":
            source = f"https://itunes.apple.com/lookup?id={gid.removeprefix('ios_')}&country={country}"
            rows = self._json(source).get("results", [])
            if not rows:
                raise ValueError("Store không trả thông tin game tại thị trường này")
            item = rows[0]
            return {
                "title": item.get("trackName"),
                "description": (item.get("description") or "")[:5000],
                "version": item.get("version"),
                "price_amount": item.get("price"),
                "currency": item.get("currency"),
                "price_str": item.get("formattedPrice") or ("Free" if (item.get("price") or 0) == 0 else f"{item.get('price')} {item.get('currency') or ''}".strip()),
                "rating": item.get("averageUserRating"),
                "rating_count": item.get("userRatingCount"),
                "release_date": item.get("currentVersionReleaseDate"),
                "icon_url": item.get("artworkUrl512") or item.get("artworkUrl100") or "",
                "screenshot_urls": list(item.get("screenshotUrls") or []),
                "release_notes": (item.get("releaseNotes") or "")[:3000],
                "iap_summary": ", ".join(item.get("advisories") or []) or (item.get("formattedPrice") or ""),
                "source_url": source,
            }
        if platform == "mobile_googleplay":
            from google_play_scraper import app
            package = gid.removeprefix("gp_")
            item = call_with_retry(lambda: app(package, lang=LANGUAGES.get(country, "en"), country=country), label="Watchlist Google Play")
            iap_price = item.get("inAppProductPrice") or ""
            iap_summary = f"IAP: {iap_price}" if (item.get("offersIAP") and iap_price) else ("Có IAP" if item.get("offersIAP") else "Không báo IAP")
            return {
                "title": item.get("title"),
                "description": (item.get("description") or "")[:5000],
                "version": item.get("version"),
                "price_amount": item.get("price"),
                "currency": item.get("currency"),
                "price_str": "Free" if item.get("free", True) else f"{item.get('price')} {item.get('currency') or ''}".strip(),
                "rating": item.get("score"),
                "rating_count": item.get("ratings"),
                "release_date": iso_timestamp(item.get("updated")),
                "icon_url": item.get("icon") or "",
                "screenshot_urls": list(item.get("screenshots") or []),
                "release_notes": (item.get("recentChanges") or "")[:3000],
                "iap_summary": iap_summary,
                "source_url": f"https://play.google.com/store/apps/details?id={quote(package)}&gl={country}",
            }
        appid = gid
        source = f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=us"
        try:
            response = self._json(source).get(appid, {})
        except Exception:
            response = {}
        if response.get("success"):
            item = response["data"]
            price = item.get("price_overview") or {}
            shots = [s.get("path_full", "") for s in (item.get("screenshots") or []) if s.get("path_full")]
            return {
                "title": item.get("name"),
                "description": (item.get("short_description") or "")[:5000],
                "version": None,
                "price_amount": 0 if item.get("is_free") else (price["final"] / 100 if "final" in price else None),
                "currency": price.get("currency") or ("USD" if item.get("is_free") else None),
                "price_str": "Free" if item.get("is_free") else price.get("final_formatted", ""),
                "rating": None,
                "rating_count": None,
                "release_date": None,
                "icon_url": item.get("header_image") or "",
                "screenshot_urls": shots,
                "release_notes": self._steam_latest_news(appid),
                "iap_summary": ", ".join(p.get("name", "") for p in (item.get("package_groups") or [])[:3] if p.get("name")),
                "source_url": source,
            }
        return self._steam_browse_metadata(appid)

    def _steam_latest_news(self, appid: str) -> str:
        try:
            news = self._json(
                f"https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid={appid}&count=1&maxlength=400"
            ).get("appnews", {}).get("newsitems", [])
            if news:
                n = news[0]
                dt = iso_timestamp(n.get("date")) or ""
                return f"[{dt[:10]}] {n.get('title', '')}".strip()
        except Exception:
            pass
        return ""

    def _steam_browse_metadata(self, appid: str) -> dict:
        import json as _json
        payload = {
            "ids": [{"appid": int(appid)}],
            "context": {"country_code": "US"},
            "data_request": {"include_screenshots": True, "include_assets": True},
        }
        browse_url = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json=" + quote(_json.dumps(payload))
        items = self._json(browse_url).get("response", {}).get("store_items", [])
        if not items or not items[0].get("success"):
            raise ValueError("Steam không trả thông tin game")
        item = items[0]
        purchase = item.get("best_purchase_option") or {}
        cents = purchase.get("final_price_in_cents")
        is_free = bool(item.get("is_free"))
        price_amount = 0 if is_free else (int(cents) / 100.0 if cents is not None else None)
        ss = item.get("screenshots") or {}
        entries = list(ss.get("all_ages_screenshots") or []) or list(ss.get("mature_content_screenshots") or [])
        cdn = "https://shared.fastly.steamstatic.com/store_item_assets/"
        shots = [cdn + e["filename"] for e in entries if e.get("filename")]
        assets = item.get("assets") or {}
        header_fn = assets.get("header") or assets.get("main_capsule") or ""
        fmt = assets.get("asset_url_format") or f"steam/apps/{appid}/${{FILENAME}}"
        icon_url = cdn + fmt.replace("${FILENAME}", header_fn) if header_fn else ""
        return {
            "title": item.get("name"),
            "version": None,
            "price_amount": price_amount,
            "currency": "USD" if (is_free or price_amount is not None) else None,
            "price_str": "Free" if is_free else (purchase.get("formatted_final_price") or ""),
            "rating": None,
            "rating_count": None,
            "release_date": iso_timestamp((item.get("release") or {}).get("steam_release_date")),
            "icon_url": icon_url,
            "screenshot_urls": shots,
            "release_notes": self._steam_latest_news(appid),
            "iap_summary": "",
            "source_url": f"https://store.steampowered.com/app/{appid}",
        }

    def reviews(self, target, limit=100):
        gid, platform, country = target["game_id"], target["platform"], target["country"]
        if platform == "mobile_googleplay":
            from google_play_scraper import reviews, Sort
            package = gid.removeprefix("gp_")
            rows, _ = call_with_retry(lambda: reviews(package, lang=LANGUAGES.get(country, "en"), country=country,
                sort=Sort.NEWEST, count=limit), label="Watchlist reviews")
            return [{"review_id": r.get("reviewId"), "published_at": iso_timestamp(r.get("at")),
                     "rating": r.get("score"), "content": r.get("content") or "", "version": r.get("reviewCreatedVersion"),
                     "source_url": f"https://play.google.com/store/apps/details?id={quote(package)}&reviewId={quote(r.get('reviewId') or '')}&gl={country}"} for r in rows]
        if platform == "pc_steam":
            rows = self._json(f"https://store.steampowered.com/appreviews/{gid}", params={"json": 1, "language": "all", "filter": "recent", "num_per_page": limit}).get("reviews", [])
            return [{"review_id": r.get("recommendationid"), "published_at": iso_timestamp(r.get("timestamp_created")),
                     "rating": 5 if r.get("voted_up") else 1, "content": r.get("review") or "", "version": None,
                     "source_url": f"https://steamcommunity.com/profiles/{r.get('author', {}).get('steamid', '')}/recommended/{gid}/"} for r in rows]
        source = f"https://itunes.apple.com/{country}/rss/customerreviews/id={gid.removeprefix('ios_')}/sortBy=mostRecent/json"
        entries = self._json(source).get("feed", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        return [{"review_id": r.get("id", {}).get("label"), "published_at": iso_timestamp(r.get("updated", {}).get("label")),
                 "rating": int(r["im:rating"]["label"]), "title": r.get("title", {}).get("label", ""),
                 "content": r.get("content", {}).get("label", ""), "version": r.get("im:version", {}).get("label"),
                 "source_url": source} for r in entries if r.get("im:rating")][:limit]
