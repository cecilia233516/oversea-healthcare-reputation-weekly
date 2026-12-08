"""交付前静态自检；不联网、不修改数据。"""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import yaml

ROOT = Path(__file__).resolve().parent.parent


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("✅", message)


def main():
    config = yaml.safe_load((ROOT / "config/targets.yaml").read_text(encoding="utf-8"))
    data = json.loads((ROOT / "data/reputation.json").read_text(encoding="utf-8"))
    check(len(config["entities"]) == 26 and len(data["entities"]) == 26, "实体数均为 26")
    check(sum(len(e.get("locations", [])) for e in config["entities"]) == 32 and len(data["locations"]) == 32, "院区数均为 32")
    check(data.get("isDemo") is False, "数据明确标记为非演示")
    check(all("keywords" in row and "newReviewCount" in row for row in data["locations"]), "每个院区均有独立新增评论与关键词统计")
    selected = [location for entity in config["entities"] for location in entity.get("locations", []) if location.get("select_first")]
    check(all(location.get("candidate_title") for location in selected), "首候选匹配均固定完整真实候选名称")
    forbidden = {"text", "textzh", "author", "authorname", "profilepicture", "profileurl", "authorurl"}
    check(all(not any(key.casefold() in forbidden for key in review) for review in data.get("reviews", [])), "评论存储不含正文和作者资料")
    check(not any(row.get("rating") == 0 for row in data["locations"]), "没有以 0 分冒充采集失败")

    html = (ROOT / "index.html").read_text(encoding="utf-8")
    match = re.search(r'<script id="reputation-data" type="application/json">(.*?)</script>', html, re.S)
    check(bool(match), "静态页面包含内嵌数据")
    public = json.loads(match.group(1))
    check("reviews" not in public, "浏览器不下载评论去重记录")
    check('id="keywords"' not in html and 'id="keywordGrid"' not in html, "不存在独立的新增评论关键词版块")
    check('data-label="本周新增评论关键词"' in (ROOT / "assets/app.js").read_text(encoding="utf-8"), "关键词直接显示在每家医院表格行内")
    check("{{DATA}}" not in html and "src/main.js" not in html, "模板占位与初始脚手架均已移除")
    check(html == (ROOT / "site/index.html").read_text(encoding="utf-8"), "预览页与 GitHub Pages 页面一致")
    for name in ("assets/style.css", "assets/app.js", "assets/icon.svg", "manifest.webmanifest", "sw.js"):
        root_file, site_file = ROOT / name, ROOT / "site" / name
        check(root_file.exists() and site_file.exists(), f"{name} 已生成")
        check(hashlib.sha256(root_file.read_bytes()).digest() == hashlib.sha256(site_file.read_bytes()).digest(), f"{name} 两份文件一致")

    workflow = (ROOT / ".github/workflows/weekly.yml").read_text(encoding="utf-8")
    check('cron: "0 1 * * 1"' in workflow, "每周一 01:00 UTC 定时")
    check("RATINGS_ONLY" in workflow and "ONLY" in workflow, "支持手动仅评分与单院试跑")
    check("scripts/install_scraper.sh" in workflow and "test_weekly.py" in workflow, "工作流执行安装与离线测试")
    check("bootstrap_baseline.py" in workflow and "paths:" in workflow, "首次工作流重建基线且仅工作流变更触发试跑")
    bootstrap = (ROOT / "src/bootstrap_baseline.py").read_text(encoding="utf-8")
    check("6f7690afadec49741c20b4f5d369d4f9d864c49c" in bootstrap and "EXPECTED_SHA256" in bootstrap, "首次基线固定提交并校验源文件哈希")
    installer = (ROOT / "scripts/install_scraper.sh").read_text(encoding="utf-8")
    check("v1.30.1" in installer and "sha256sum --strict --check" in installer, "采集器固定版本并执行 SHA256 校验")
    check("checksums.txt" in installer, "校验值来自发布方 checksums.txt")

    sensitive = [path for path in ROOT.rglob("*") if path.is_file() and (path.name.startswith(".env") or path.suffix in {".key", ".pem"})]
    check(not sensitive, "仓库不含密钥文件")
    subprocess.run([sys.executable, str(ROOT / "src/test_weekly.py")], cwd=ROOT, check=True)
    print("\n仓库静态自检通过。")


if __name__ == "__main__":
    main()
