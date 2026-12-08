"""每周患者口碑：调用开源 google-maps-scraper，生成脱敏评分与关键词数据。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import yaml

ROOT = Path(__file__).resolve().parent.parent
UTC = timezone.utc
CST = timezone(timedelta(hours=8))
DATA_PATH = ROOT / "data" / "reputation.json"
CONFIG_PATH = ROOT / "config" / "targets.yaml"

THEMES = {
    "友好": ["friendly", "kind", "helpful", "welcoming", "caring", "友善", "友好", "热情", "亲切"],
    "服务": ["service", "staff", "nurse", "rude", "unprofessional", "服务", "护士", "态度"],
    "交通便利": ["parking", "transport", "traffic", "location", "accessible", "shuttle", "taxi", "mrt", "bts", "停车", "交通", "位置", "接驳", "打车"],
    "价格": ["price", "cost", "bill", "billing", "charge", "expensive", "affordable", "deposit", "价格", "费用", "收费", "账单", "押金"],
    "环境设施": ["clean", "dirty", "room", "facility", "toilet", "hygiene", "comfortable", "清洁", "干净", "环境", "设施", "病房"],
    "等候时间": ["wait", "waiting", "queue", "delay", "等候", "排队", "延误"],
    "医患沟通": ["explain", "communication", "information", "consult", "沟通", "解释"],
    "治疗体验": ["treatment", "surgery", "operation", "recovery", "diagnosis", "治疗", "手术", "康复"],
}


def norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).casefold()
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def atomic_write(path: Path, value: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_config() -> Dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def load_old() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {}
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def location_key(entity: str, location: Dict[str, Any]) -> str:
    return hashlib.sha256(f"{entity}|{location['name']}".encode("utf-8")).hexdigest()[:16]


def iter_locations(config: Dict[str, Any]) -> Iterable[Tuple[Dict[str, Any], Dict[str, Any]]]:
    for entity in config["entities"]:
        for location in entity.get("locations", []):
            yield entity, location


def parse_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed
    except ValueError:
        return None


def iso_from_micros(value: Any) -> Optional[str]:
    try:
        micros = int(value or 0)
        return datetime.fromtimestamp(micros / 1_000_000, UTC).isoformat() if micros > 0 else None
    except (ValueError, TypeError, OSError):
        return None


def theme_tags(text: str) -> List[str]:
    normalized = norm(text)
    return [label for label, words in THEMES.items() if any(norm(word) in normalized for word in words)]


def _review_text(review: Dict[str, Any]) -> str:
    return str(
        review.get("text_original") or review.get("TextOriginal")
        or review.get("Description") or review.get("description")
        or review.get("text_translated") or review.get("TextTranslated") or ""
    ).strip()


def _review_date(review: Dict[str, Any]) -> Optional[str]:
    return iso_from_micros(
        review.get("posted_at_unix_micros") or review.get("PostedAtUnixMicros")
    )


def review_fingerprint(key: str, published_at: Optional[str], text: str, rating: Any) -> str:
    if published_at:
        parsed = parse_date(published_at)
        normalized_date = parsed.astimezone(UTC).isoformat() if parsed else str(published_at)
        raw = f"{key}|{normalized_date}"
    else:
        raw = f"{key}|{norm(text)}|{rating}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def extract_reviews(entry: Dict[str, Any], entity: Dict[str, Any], location: Dict[str, Any]) -> List[Dict[str, Any]]:
    """只返回去重和主题分析所需字段，不保留作者、头像、个人主页或评论正文。"""
    key = location_key(entity["name"], location)
    raw = list(entry.get("user_reviews") or []) + list(entry.get("user_reviews_extended") or [])
    result: Dict[str, Dict[str, Any]] = {}
    for review in raw:
        if not isinstance(review, dict):
            continue
        text = _review_text(review)
        published = _review_date(review)
        rating = review.get("rating_float") or review.get("RatingFloat") or review.get("Rating") or review.get("rating")
        try:
            rating = float(rating) if rating is not None else None
        except (TypeError, ValueError):
            rating = None
        fingerprint = review_fingerprint(key, published, text, rating)
        review_id = str(review.get("review_id") or review.get("ReviewID") or f"anon-{fingerprint[:24]}")
        result[fingerprint] = {
            "id": f"{key}:{review_id}",
            "fingerprint": fingerprint,
            "locationKey": key,
            "entity": entity["name"],
            "location": location["name"],
            "publishedAt": published,
            "rating": rating,
            "themes": theme_tags(text),
        }
    return list(result.values())


def place_matches(entry: Dict[str, Any], location: Dict[str, Any]) -> bool:
    title = norm(entry.get("title"))
    address = norm(entry.get("address") or entry.get("complete_address"))
    expected_titles = [location.get("candidate_title")] if location.get("select_first") else str(location.get("title") or "").split("|")
    title_ok = any(norm(term) and norm(term) in title for term in expected_titles)
    address_ok = any(norm(term) in address for term in str(location.get("address") or "").split("|") if term)
    return title_ok and address_ok


def select_place(entries: Sequence[Dict[str, Any]], location: Dict[str, Any], cached: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [entry for entry in entries if place_matches(entry, location)]
    if not candidates:
        raise ValueError("没有通过名称和地址复核的院区结果")
    if cached.get("placeId"):
        exact = [entry for entry in candidates if entry.get("place_id") == cached["placeId"]]
        if exact:
            return exact[0]
    if location.get("select_first") or len(candidates) == 1:
        return candidates[0]
    raise ValueError(f"存在 {len(candidates)} 个匹配候选，未猜测院区")


def _run_command(command: List[str], timeout: int) -> Tuple[List[Dict[str, Any]], str]:
    """运行开源程序并读取 JSONL；日志不进入公开数据文件。"""
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=os.environ.copy())
    except subprocess.TimeoutExpired:
        return [], "运行超时"
    except FileNotFoundError:
        return [], "未找到开源采集器或安装未完成"
    except OSError:
        return [], "开源采集器无法启动"
    entries: List[Dict[str, Any]] = []
    result_path = Path(command[command.index("-results") + 1])
    if result_path.exists():
        for line in result_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    entries.append(value)
            except ValueError:
                continue
    if entries:
        return entries, ""
    tail = (completed.stderr or completed.stdout or "").strip().splitlines()
    detail = tail[-1][:240] if tail else f"退出码 {completed.returncode}"
    # 不公开可能很长的浏览器命令行，只保留可诊断的错误摘要。
    if "playwright:" in detail or "Browser logs:" in detail:
        detail = "浏览器未能启动或页面提前关闭"
    elif "handshake" in detail or "EOF" in detail:
        detail = "连接 Google Maps 时中断"
    return [], detail


def scrape(locations: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]], config: Dict[str, Any], ratings_only: bool) -> Tuple[Dict[str, List[Dict[str, Any]]], List[str]]:
    started = monotonic()
    binary = os.environ.get("SCRAPER_BIN", "google-maps-scraper")
    settings = config.get("settings", {})
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    diagnostics: List[str] = []
    if not locations:
        return grouped, diagnostics

    def invoke(items: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]], fast: bool) -> Tuple[List[Dict[str, Any]], str]:
        with tempfile.TemporaryDirectory(prefix="weekly-reputation-") as tmp:
            tmp_path = Path(tmp)
            query_file, result_file = tmp_path / "queries.txt", tmp_path / "results.jsonl"
            query_file.write_text("\n".join(location["query"] for _, location in items) + "\n", encoding="utf-8")
            command = [
                binary, "-input", str(query_file), "-results", str(result_file), "-json",
                "-depth", str(settings.get("depth", 1)), "-c", str(settings.get("concurrency", 4)),
                "-lang", settings.get("language", "en"), "-exit-on-inactivity", "2m",
            ]
            if fast:
                command += ["-fast-mode", "-geo", items[0][1]["geo"]]
            elif not ratings_only:
                command += ["-extra-reviews"]
            return _run_command(command, 240 if fast else 2400)

    def run_batches(batches: Sequence[Sequence[Tuple[Dict[str, Any], Dict[str, Any]]]], fast: bool) -> None:
        batches = [items for items in batches if items]
        if not batches:
            return
        workers = min(len(batches), int(settings.get("batch_concurrency", 6))) if fast else 1
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(invoke, items, fast) for items in batches]
            for future in futures:
                entries, error = future.result()
                for entry in entries:
                    grouped[str(entry.get("input_id") or "")].append(entry)
                if error:
                    diagnostics.append(("快速模式" if fast else "详细模式") + "：" + error)

    def geo_batches(items: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]]) -> List[List[Tuple[Dict[str, Any], Dict[str, Any]]]]:
        by_geo: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any]]]] = defaultdict(list)
        for item in items:
            by_geo[item[1]["geo"]].append(item)
        return list(by_geo.values())

    if ratings_only:
        run_batches(geo_batches(locations), fast=True)
        missing = [item for item in locations if not grouped.get(item[1]["query"])]
        run_batches([missing], fast=False)
    else:
        run_batches([locations], fast=False)
        missing = [item for item in locations if not grouped.get(item[1]["query"])]
        run_batches(geo_batches(missing), fast=True)
    diagnostics.append(f"采集耗时 {monotonic() - started:.1f} 秒；院内并发 {settings.get('concurrency', 4)}，城市批次并发 {settings.get('batch_concurrency', 6)}。")
    return grouped, diagnostics


def numeric(value: Any) -> Optional[float]:
    try:
        number = float(value)
        return number if 0 < number <= 5 else None
    except (TypeError, ValueError):
        return None


def integer(value: Any) -> Optional[int]:
    try:
        number = int(value)
        return number if number >= 0 else None
    except (TypeError, ValueError):
        return None


def rating_history(old: Dict[str, Any], rating: Optional[float], count: Optional[int], day: str) -> Tuple[List[Dict[str, Any]], Optional[float], Optional[int], Optional[str]]:
    history = [item for item in old.get("history", []) if item.get("date")]
    previous = sorted((item for item in history if item["date"] < day), key=lambda item: item["date"])
    previous = previous[-1] if previous else None
    rating_delta = round(rating - previous["rating"], 2) if rating is not None and previous and previous.get("rating") is not None else None
    count_delta = count - previous["reviewCount"] if count is not None and previous and previous.get("reviewCount") is not None else None
    current = {"date": day, "rating": rating, "reviewCount": count}
    merged = [item for item in history if item["date"] != day] + [current]
    merged.sort(key=lambda item: item["date"])
    return merged[-120:], rating_delta, count_delta, previous.get("date") if previous else None


def merge_reviews(incoming: List[Dict[str, Any]], old_reviews: List[Dict[str, Any]], now: datetime, settings: Dict[str, Any], enabled: bool) -> Tuple[List[Dict[str, Any]], Counter]:
    day = now.astimezone(CST).strftime("%Y-%m-%d")
    old_by_id = {review.get("id"): review for review in old_reviews if review.get("id")}
    old_by_fingerprint = {review.get("fingerprint"): review for review in old_reviews if review.get("fingerprint")}
    merged: Dict[str, Dict[str, Any]] = {}
    for review in old_reviews:
        if review.get("id"):
            # 同日的小范围补跑保留其他院区的新增状态；跨周运行则自动归零。
            first_seen = str(review.get("firstSeenAt") or "")
            still_new = not review.get("baseline") and first_seen.startswith(day)
            merged[review["id"]] = {**review, "isNew": still_new}
    if enabled:
        for review in incoming:
            previous = old_by_id.get(review["id"]) or old_by_fingerprint.get(review["fingerprint"]) or {}
            stable_id = previous.get("id") or review["id"]
            first_seen = previous.get("firstSeenAt") or now.isoformat()
            is_new = not previous or (not previous.get("baseline") and str(first_seen).startswith(day))
            current = {
                **review,
                "id": stable_id,
                "firstSeenAt": first_seen,
                "lastSeenAt": now.isoformat(),
                "baseline": bool(previous.get("baseline", False)),
                "isNew": is_new,
            }
            merged[stable_id] = current
    cutoff = now - timedelta(days=int(settings.get("review_retention_days", 180)))
    kept = []
    for review in merged.values():
        relevant = parse_date(review.get("publishedAt")) or parse_date(review.get("firstSeenAt"))
        if relevant and relevant >= cutoff:
            kept.append(review)
    kept.sort(key=lambda review: review.get("publishedAt") or review.get("firstSeenAt") or "", reverse=True)
    kept = kept[:int(settings.get("max_stored_reviews", 5000))]
    keywords: Counter = Counter()
    for review in kept:
        if review.get("isNew"):
            keywords.update(set(review.get("themes") or []))
    return kept, keywords


def summarize_entities(config: Dict[str, Any], locations: List[Dict[str, Any]], reviews: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    summaries = []
    for entity in config["entities"]:
        rows = [row for row in locations if row.get("entity") == entity["name"]]
        group_only = entity.get("mode") == "group_only"
        rated = [row for row in rows if row.get("rating") is not None]
        rated_count = sum(row.get("reviewCount") or 0 for row in rated)
        rating = None
        if len(rated) == 1:
            rating = rated[0]["rating"]
        elif rated and rated_count:
            rating = round(sum(row["rating"] * (row.get("reviewCount") or 0) for row in rated) / rated_count, 2)
        entity_reviews = [review for review in reviews if review.get("entity") == entity["name"] and review.get("isNew")]
        row_statuses = {row.get("status") for row in rows}
        if group_only:
            entity_status = "not_applicable"
        elif row_statuses & {"error", "stale", "partial"} or ("ok" in row_statuses and "baseline" in row_statuses):
            entity_status = "partial"
        elif row_statuses == {"baseline"}:
            entity_status = "baseline"
        else:
            entity_status = "ok"
        keywords: Counter = Counter()
        for review in entity_reviews:
            keywords.update(set(review.get("themes") or []))
        summaries.append({
            "entity": entity["name"], "country": entity["country"], "group": entity["group"],
            "mode": "group_only" if group_only else "locations", "note": entity.get("note") or "",
            "rating": rating, "reviewCount": sum(row.get("reviewCount") or 0 for row in rows) if rows else None,
            "ratingDelta": rows[0].get("ratingDelta") if len(rows) == 1 else None,
            "reviewCountDelta": sum(row["reviewCountDelta"] for row in rows if row.get("reviewCountDelta") is not None) if any(row.get("reviewCountDelta") is not None for row in rows) else None,
            "status": entity_status,
            "newReviewCount": len(entity_reviews), "keywords": dict(keywords),
            "locationCount": len(rows),
        })
    return summaries


def collect(config: Dict[str, Any], old: Dict[str, Any], results: Dict[str, List[Dict[str, Any]]], diagnostics: List[str], ratings_only: bool, now: datetime, selected_names: Optional[set] = None) -> Dict[str, Any]:
    day = now.astimezone(CST).strftime("%Y-%m-%d")
    old_locations = {row.get("key"): row for row in old.get("locations", []) if row.get("key")}
    output_locations: List[Dict[str, Any]] = []
    incoming_reviews: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    successful = 0
    attempted = 0

    for entity, location in iter_locations(config):
        key = location_key(entity["name"], location)
        cached = old_locations.get(key, {})
        if selected_names is not None and location["name"] not in selected_names:
            if cached:
                output_locations.append({**cached, "isNew": False})
            else:
                output_locations.append({
                    "key": key, "entity": entity["name"], "name": location["name"], "country": entity["country"],
                    "rating": None, "reviewCount": None, "ratingDelta": None, "reviewCountDelta": None,
                    "history": [], "status": "unconfigured", "error": "本轮未采集", "source": "尚未采集",
                })
            continue
        attempted += 1
        try:
            place = select_place(results.get(location["query"], []), location, cached)
            rating = numeric(place.get("review_rating"))
            count = integer(place.get("review_count"))
            if rating is None and count is None:
                raise ValueError("地点已匹配，但未返回评分或评论总数")
            history, rating_delta, count_delta, previous_date = rating_history(cached, rating, count, day)
            place_reviews = extract_reviews(place, entity, location)
            incoming_reviews.extend(place_reviews)
            row = {
                "key": key, "entity": entity["name"], "name": location["name"], "country": entity["country"],
                "title": place.get("title") or location["name"], "address": place.get("address") or "",
                "mapsUrl": place.get("link") or cached.get("mapsUrl") or "",
                "reviewsUrl": place.get("reviews_link") or cached.get("reviewsUrl") or "",
                "placeId": place.get("place_id") or cached.get("placeId"),
                "dataId": place.get("data_id") or cached.get("dataId"),
                "rating": rating, "reviewCount": count, "ratingDelta": rating_delta,
                "reviewCountDelta": count_delta, "previousDate": previous_date, "history": history,
                "lastCollectedAt": now.isoformat(), "source": "Google Maps · 开源页面采集",
                "reviewsReturned": len(place_reviews), "status": "partial" if rating is None else "ok",
                "error": "本次未返回评分" if rating is None else "",
            }
            output_locations.append(row)
            successful += 1
            if rating is None:
                errors.append({"entity": entity["name"], "location": location["name"], "error": row["error"]})
        except Exception as exc:
            message = str(exc)[:240]
            errors.append({"entity": entity["name"], "location": location["name"], "error": message})
            if cached:
                output_locations.append({**cached, "status": "stale", "error": "本周更新失败，显示上次真实值：" + message})
            else:
                output_locations.append({
                    "key": key, "entity": entity["name"], "name": location["name"], "country": entity["country"],
                    "rating": None, "reviewCount": None, "ratingDelta": None, "reviewCountDelta": None,
                    "history": [], "status": "error", "error": message, "source": "尚未采集",
                })

    reviews, keywords = merge_reviews(incoming_reviews, old.get("reviews", []), now, config.get("settings", {}), not ratings_only)
    # 关键词归属到具体院区；集团视图再按其院区汇总，不使用脱离医院的总关键词版块。
    location_counts: Counter = Counter()
    location_keywords: Dict[str, Counter] = defaultdict(Counter)
    for review in reviews:
        if review.get("isNew"):
            key = review.get("locationKey")
            location_counts[key] += 1
            location_keywords[key].update(set(review.get("themes") or []))
    for row in output_locations:
        key = row.get("key")
        row["newReviewCount"] = location_counts[key]
        row["keywords"] = dict(location_keywords[key])
    entities = summarize_entities(config, output_locations, reviews)
    status = "ok" if successful and not errors else "partial" if successful else "failed" if attempted else old.get("status", "unconfigured")
    payload = {
        "schemaVersion": 1,
        "provider": "gosom/google-maps-scraper",
        "providerVersion": config.get("settings", {}).get("scraper_version"),
        "source": "Google Maps · 开源页面采集" if successful else old.get("source") or "Google Maps · 等待首次开源采集",
        "isDemo": False,
        "status": status,
        "baseline": bool(old.get("baseline", False)) and not successful,
        "date": day if successful else old.get("date") or day,
        "lastAttemptAt": now.isoformat(),
        "lastSuccessfulAt": now.isoformat() if successful else old.get("lastSuccessfulAt"),
        "ratingsOnly": ratings_only,
        "keywordsStatus": "ratings_only" if ratings_only else "ok" if successful else old.get("keywordsStatus", "failed"),
        "locations": output_locations,
        "entities": entities,
        "reviews": reviews,
        "keywords": dict(keywords),
        "newReviewCount": sum(1 for review in reviews if review.get("isNew")),
        "errors": errors,
        "diagnostics": diagnostics[:10],
        "stats": {
            "entities": len(config["entities"]),
            "locations": sum(len(entity.get("locations", [])) for entity in config["entities"]),
            "ratedLocations": sum(row.get("rating") is not None for row in output_locations),
            "successfulThisRun": successful,
            "attemptedThisRun": attempted,
            "ratingIncreases": sum((row.get("ratingDelta") or 0) > 0 for row in output_locations),
            "ratingDecreases": sum((row.get("ratingDelta") or 0) < 0 for row in output_locations),
        },
    }
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="每周开源采集患者评分和新增评论关键词")
    parser.add_argument("--ratings-only", action="store_true", help="只采集评分和评论总数，不打开评论")
    parser.add_argument("--only", help="仅运行名称包含该文字的院区，用于小规模试跑")
    parser.add_argument("--write", action="store_true", help="写入正式数据；默认只打印试跑摘要")
    args = parser.parse_args()
    config = load_config()
    old = load_old()
    selected = list(iter_locations(config))
    selected_names = None
    if args.only:
        selected = [item for item in selected if args.only.casefold() in item[1]["name"].casefold()]
        selected_names = {location["name"] for _, location in selected}
        if not selected:
            raise SystemExit("没有符合 --only 的院区")
    now = datetime.now(UTC)
    results, diagnostics = scrape(selected, config, args.ratings_only)
    payload = collect(config, old, results, diagnostics, args.ratings_only, now, selected_names)
    if args.write:
        atomic_write(DATA_PATH, payload)
    print(json.dumps({
        "status": payload["status"], "date": payload["date"],
        "successful": payload["stats"]["successfulThisRun"], "attempted": payload["stats"]["attemptedThisRun"],
        "newReviews": payload["newReviewCount"], "keywords": payload["keywords"],
        "diagnostics": diagnostics, "written": args.write,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
