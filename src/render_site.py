"""将脱敏口碑数据内嵌到静态页面；同时生成 GitHub Pages 的 site/ 目录。"""

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "reputation.json"
TEMPLATE = ROOT / "templates" / "page.html"


def main():
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    # 页面只需要聚合结果；评论去重记录留在任务数据中，不下发到浏览器。
    public = {key: value for key, value in payload.items() if key != "reviews"}
    public["pageGeneratedAt"] = datetime.now(timezone.utc).isoformat()
    encoded = json.dumps(public, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = TEMPLATE.read_text(encoding="utf-8").replace("{{DATA}}", encoded)
    (ROOT / "index.html").write_text(html, encoding="utf-8")
    site = ROOT / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text(html, encoding="utf-8")
    site_assets = site / "assets"
    site_assets.mkdir(exist_ok=True)
    for asset in (ROOT / "assets").iterdir():
        if asset.is_file():
            shutil.copy2(asset, site_assets / asset.name)
    for name in ("manifest.webmanifest", "sw.js"):
        source = ROOT / name
        if source.exists():
            shutil.copy2(source, site / name)
    print(json.dumps({"page": "index.html", "locations": len(public.get("locations", [])), "entities": len(public.get("entities", [])), "reviewRecordsSentToBrowser": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
