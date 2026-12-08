"""一次性迁移现有真实评分为新项目基线；不生成虚假周变化或新增评论。"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import weekly


def migrate(old: dict, config: dict, now: datetime) -> dict:
    old_locations = {row.get("key"): row for row in old.get("locations", []) if row.get("key")}
    rows = []
    for entity, location in weekly.iter_locations(config):
        key = weekly.location_key(entity["name"], location)
        cached = old_locations.get(key, {})
        rating = weekly.numeric(cached.get("rating"))
        count = weekly.integer(cached.get("reviewCount"))
        rows.append({
            "key": key, "entity": entity["name"], "name": location["name"], "country": entity["country"],
            "title": cached.get("title") or location["name"], "address": cached.get("address") or "",
            "mapsUrl": cached.get("mapsUrl") or "", "reviewsUrl": cached.get("mapsUrl") or "",
            "placeId": cached.get("place_id"), "dataId": cached.get("data_id"),
            "rating": rating, "reviewCount": count, "ratingDelta": None, "reviewCountDelta": None,
            "previousDate": None, "history": cached.get("snapshots") or [],
            "lastCollectedAt": old.get("fetched_at") if rating is not None or count is not None else None,
            "source": "Google Maps · 历史基线（SerpApi）" if rating is not None or count is not None else "尚未采集",
            "reviewsReturned": 0, "status": "baseline" if rating is not None or count is not None else "error",
            "newReviewCount": 0, "keywords": {},
            "error": "" if rating is not None or count is not None else "原项目未匹配成功，等待开源采集",
        })
    reviews = []
    for review in old.get("reviews", []):
        key = review.get("locationKey")
        if not key or not review.get("id"):
            continue
        published = review.get("publishedAt")
        text = review.get("text") or ""
        fingerprint = weekly.review_fingerprint(key, published, text, review.get("rating"))
        reviews.append({
            "id": review["id"], "fingerprint": fingerprint, "locationKey": key,
            "entity": review.get("entity"), "location": review.get("location"),
            "publishedAt": published, "rating": review.get("rating"),
            "themes": weekly.theme_tags(text), "firstSeenAt": review.get("firstSeenAt") or old.get("fetched_at"),
            "lastSeenAt": review.get("lastSeenAt") or old.get("fetched_at"),
            "baseline": True, "isNew": False,
        })
    entities = weekly.summarize_entities(config, rows, reviews)
    return {
        "schemaVersion": 1, "provider": "gosom/google-maps-scraper",
        "providerVersion": config.get("settings", {}).get("scraper_version"),
        "source": "Google Maps · 历史基线（SerpApi）；等待开源更新", "isDemo": False,
        "status": "baseline", "baseline": True, "date": old.get("date"),
        "lastAttemptAt": now.isoformat(), "lastSuccessfulAt": None,
        "ratingsOnly": True, "keywordsStatus": "awaiting_reviews",
        "locations": rows, "entities": entities, "reviews": reviews, "keywords": {}, "newReviewCount": 0,
        "errors": [],
        "diagnostics": [
            "2026-12-08 单院评分真实试跑：详细模式浏览器未能启动，未返回结果。",
            "同一院区快速模式连接 Google Maps 时中断，未返回结果；未把失败当成 0 分或 0 条评论。",
        ],
        "stats": {
            "entities": len(config["entities"]),
            "locations": sum(len(entity.get("locations", [])) for entity in config["entities"]),
            "ratedLocations": sum(row.get("rating") is not None for row in rows),
            "successfulThisRun": 0, "attemptedThisRun": 1, "ratingIncreases": 0, "ratingDecreases": 0,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    old = json.loads(args.source.read_text(encoding="utf-8"))
    payload = migrate(old, weekly.load_config(), datetime.now(timezone.utc))
    weekly.atomic_write(weekly.DATA_PATH, payload)
    print(json.dumps({"date": payload["date"], "locations": len(payload["locations"]), "rated": payload["stats"]["ratedLocations"], "reviews": len(payload["reviews"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
