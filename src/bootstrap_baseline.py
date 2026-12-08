"""首次 GitHub Actions 运行且尚无正式数据时，从原仓库固定提交重建真实基线。"""

import hashlib
import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen

import weekly
from migrate_baseline import migrate

BASELINE_URL = "https://cdn.jsdelivr.net/gh/cecilia233516/oversea-healthcare-monitor@6f7690afadec49741c20b4f5d369d4f9d864c49c/data/patient-reviews.json"
EXPECTED_SHA256 = "bd4deb7b453ca3f0d5b3f7dc17bf25f54cc35ee0b031b751a84017c3ff34e4fa"


def rebuild(raw: bytes) -> dict:
    digest = hashlib.sha256(raw).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError("历史基线 SHA256 不匹配，停止写入")
    old = json.loads(raw.decode("utf-8"))
    if old.get("is_demo") or not isinstance(old.get("locations"), list) or not isinstance(old.get("reviews"), list):
        raise ValueError("历史基线结构不正确或包含演示数据")
    payload = migrate(old, weekly.load_config(), datetime.now(timezone.utc))
    payload["diagnostics"].append("首次工作流从原公开仓库固定提交重建基线，并核验源文件 SHA256。")
    return payload


def main():
    if weekly.DATA_PATH.exists():
        print("正式数据已存在，不重复下载或覆盖基线。")
        return
    request = Request(BASELINE_URL, headers={"User-Agent": "oversea-healthcare-reputation-weekly/1.0"})
    with urlopen(request, timeout=90) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("历史基线文件异常大，停止读取")
    payload = rebuild(raw)
    weekly.atomic_write(weekly.DATA_PATH, payload)
    print(json.dumps({"baselineDate": payload["date"], "rated": payload["stats"]["ratedLocations"], "reviews": len(payload["reviews"]), "sha256": EXPECTED_SHA256}, ensure_ascii=False))


if __name__ == "__main__":
    main()
