"""GitHub Actions 每周入口。页面访问失败是数据状态，不让任务伪造成功。"""

import json
import os
from datetime import datetime

import weekly
import render_site


def main():
    config = weekly.load_config()
    old = weekly.load_old()
    ratings_only = os.environ.get("RATINGS_ONLY", "0") == "1"
    only = os.environ.get("ONLY", "").strip()
    selected = list(weekly.iter_locations(config))
    selected_names = None
    if only:
        selected = [item for item in selected if only.casefold() in item[1]["name"].casefold()]
        selected_names = {location["name"] for _, location in selected}
        if not selected:
            raise SystemExit("ONLY 没有匹配任何院区")
    now = datetime.now(weekly.UTC)
    results, diagnostics = weekly.scrape(selected, config, ratings_only)
    payload = weekly.collect(config, old, results, diagnostics, ratings_only, now, selected_names)
    weekly.atomic_write(weekly.DATA_PATH, payload)
    render_site.main()
    print(json.dumps({
        "status": payload["status"], "successful": payload["stats"]["successfulThisRun"],
        "attempted": payload["stats"]["attemptedThisRun"], "newReviews": payload["newReviewCount"],
        "ratingsOnly": ratings_only, "diagnostics": diagnostics,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
