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
            return {"title": item.get("trackName"), "version": item.get("version"), "price_amount": item.get("price"),
                    "currency": item.get("currency"), "rating": item.get("averageUserRating"),
                    "rating_count": item.get("userRatingCount"), "release_date": item.get("currentVersionReleaseDate"),
                    "source_url": source}
        if platform == "mobile_googleplay":
            from google_play_scraper import app
            package = gid.removeprefix("gp_")
            item = call_with_retry(lambda: app(package, lang=LANGUAGES.get(country, "en"), country=country), label="Watchlist Google Play")
            return {"title": item.get("title"), "version": item.get("version"), "price_amount": item.get("price"),
                    "currency": item.get("currency"), "rating": item.get("score"), "rating_count": item.get("ratings"),
                    "release_date": iso_timestamp(item.get("updated")),
                    "source_url": f"https://play.google.com/store/apps/details?id={quote(package)}&gl={country}"}
        appid = gid
        source = f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=us"
        response = self._json(source).get(appid, {})
        if not response.get("success"):
            raise ValueError("Steam không trả thông tin game")
        item = response["data"]
        # An appdetails response has no build version or rating. Never substitute a baseline.
        price = item.get("price_overview") or {}
        return {"title": item.get("name"), "version": None,
                "price_amount": 0 if item.get("is_free") else (price["final"] / 100 if "final" in price else None),
                "currency": price.get("currency") or ("USD" if item.get("is_free") else None),
                "rating": None, "rating_count": None, "release_date": None, "source_url": source}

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
