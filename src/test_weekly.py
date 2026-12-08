"""完全离线测试：不访问 Google、不调用付费 API、不修改正式数据。"""

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import weekly

WEEK1 = datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc)
WEEK2 = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("✅", message)


def entry(location, rating=3.8, count=580, title=None):
    return {
        "input_id": location["query"], "title": title or location["title"],
        "address": location["address"].split("|")[0], "review_rating": rating, "review_count": count,
        "place_id": "fixture-place", "data_id": "fixture-data", "link": "https://maps.example/hospital",
        "reviews_link": "https://maps.example/reviews",
        "user_reviews_extended": [{
            "ReviewID": "fixture-new-1", "Rating": 5,
            "Description": "Friendly staff, helpful service, easy parking and affordable price",
            "PostedAtUnixMicros": int(datetime(2026, 12, 14, 12, tzinfo=timezone.utc).timestamp() * 1_000_000),
            "Name": "不应保存", "ProfilePicture": "不应保存", "AuthorURL": "不应保存",
        }, {
            "ReviewID": "fixture-new-2", "Rating": 3, "Description": "Long queue but clean room",
            "PostedAtUnixMicros": int(datetime(2026, 12, 15, 0, tzinfo=timezone.utc).timestamp() * 1_000_000),
        }],
    }


def main():
    config = weekly.load_config()
    baseline = json.loads((ROOT / "data" / "reputation.json").read_text(encoding="utf-8"))
    check(len(config["entities"]) == 26, "26 个实体全部保留")
    check(sum(len(e.get("locations", [])) for e in config["entities"]) == 32, "32 个具体院区全部保留")
    check(baseline["stats"]["ratedLocations"] == 19 and baseline["baseline"], "19 个真实历史评分作为基线，不冒充本周新采集")
    check(all(row["ratingDelta"] is None for row in baseline["locations"]), "基线没有虚假评分变化")
    check(all("text" not in r and "author" not in r for r in baseline["reviews"]), "基线评论不保存正文或作者字段")
    location_names = {location["name"] for _, location in weekly.iter_locations(config)}
    expected_candidates = {
        "Island Hospital Penang", "Fortis Escorts Heart Institute（New Delhi）",
        "Bangkok Hospital HQ（Bangkok）", "Bangkok Heart Hospital（Bangkok）",
        "Bangkok Cancer Hospital（Bangkok）", "Bangkok International Hospital（Bangkok）",
        "Sunway Medical Centre（Bandar Sunway）", "Damansara Specialist Hospital（Petaling Jaya）",
        "Ampang Puteri Specialist Hospital", "Mahkota Specialist Hospital Melaka",
        "Singapore General Hospital", "Apollo Hospital（Greams Road, Chennai）", "Aster Cmi Hospital（Bengaluru）",
    }
    check(expected_candidates <= location_names, "13 个原失败／无评分项均使用最接近的真实候选名称")

    entity, location = next(item for item in weekly.iter_locations(config) if item[1]["name"] == "Mount Elizabeth Hospital（Orchard）")
    results = {location["query"]: [entry(location)]}
    first = weekly.collect(config, baseline, results, [], False, WEEK1, {location["name"]})
    row = next(row for row in first["locations"] if row["key"] == weekly.location_key(entity["name"], location))
    check(row["rating"] == 3.8 and row["ratingDelta"] == 0.2, "下周评分与上个不同日期快照比较")
    check(row["reviewCountDelta"] == 10, "评论总数周变化正确")
    check(first["newReviewCount"] == 2, "两条新评论只计一次")
    check(row["newReviewCount"] == 2, "新增评论数归属到具体院区")
    check(all("keywords" in item and "newReviewCount" in item for item in first["locations"]), "每个院区都有独立关键词与新增评论字段")
    expected = {"友好", "服务", "交通便利", "价格", "等候时间", "环境设施"}
    check(expected <= set(row["keywords"]), "院区行内统计自己的评论关键词")
    check(expected <= set(first["keywords"]), "全局聚合仅用于概况，不替代院区关键词")
    check(all("text" not in r and not any("author" in key.lower() for key in r) for r in first["reviews"]), "新评论同样只存脱敏元数据和主题")

    same_day = weekly.collect(config, first, results, [], False, WEEK1.replace(hour=3), {location["name"]})
    check(same_day["newReviewCount"] == 2, "同日重跑不会重复增加或清空新评论")
    partial_day = weekly.collect(config, first, {}, ["另一院区连接失败"], True, WEEK1.replace(hour=4), {"Parkway East Hospital"})
    check(partial_day["newReviewCount"] == 2, "同日只补跑其他院区时保留已发现的新评论")

    cross_source = deepcopy(results)
    old_review = next(r for r in baseline["reviews"] if r["locationKey"] == row["key"] and r.get("publishedAt"))
    cross_source[location["query"]][0]["user_reviews_extended"].append({
        "ReviewID": "new-provider-different-id", "Rating": 4, "Description": "same public review",
        "PostedAtUnixMicros": int(weekly.parse_date(old_review["publishedAt"]).timestamp() * 1_000_000),
    })
    deduped = weekly.collect(config, baseline, cross_source, [], False, WEEK1, {location["name"]})
    check(deduped["newReviewCount"] == 2, "跨来源 ID 变化时按院区和发布时间去重，基线评论不重复记为新增")

    second = weekly.collect(config, first, results, [], False, WEEK2, {location["name"]})
    check(second["newReviewCount"] == 0, "下一周相同评论不再计为新增")
    second_key = weekly.location_key(entity["name"], location)
    second_row = next(row for row in second["locations"] if row["key"] == second_key)
    check(second_row["ratingDelta"] == 0 and second_row["reviewCountDelta"] == 0, "第二周无变化明确显示为 0")

    failed = weekly.collect(config, first, {location["query"]: []}, ["连接中断"], True, WEEK2, {location["name"]})
    failed_row = next(row for row in failed["locations"] if row["key"] == second_key)
    check(failed_row["rating"] == 3.8 and failed_row["status"] == "stale", "单院失败保留旧评分并标记过期")
    check(failed["status"] == "failed" and failed["ratingsOnly"], "整轮失败公开标记，不伪造 0 分或新评论")

    wrong = deepcopy(results)
    wrong[location["query"]][0]["title"] = "Unrelated Clinic"
    try:
        weekly.select_place(wrong[location["query"]], location, {})
    except ValueError:
        check(True, "错误地点不会通过名称复核")
    else:
        raise AssertionError("错误地点必须被拒绝")

    bangkok_entity = next(e for e in config["entities"] if e["name"] == "Bangkok Hospital Group")
    bangkok_results = {}
    bangkok_names = set()
    for index, loc in enumerate(bangkok_entity["locations"], 1):
        bangkok_results[loc["query"]] = [entry(loc, rating=4.0, count=100 * index)]
        bangkok_names.add(loc["name"])
    bangkok = weekly.collect(config, baseline, bangkok_results, [], True, WEEK1, bangkok_names)
    summary = next(e for e in bangkok["entities"] if e["entity"] == "Bangkok Hospital Group")
    check(summary["locationCount"] == 4 and summary["rating"] == 4.0, "Bangkok 曼谷 4 院区分别采集并汇总")

    print("\n每周患者口碑离线测试全部通过。")


if __name__ == "__main__":
    main()
