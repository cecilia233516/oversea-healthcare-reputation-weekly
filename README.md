# 海外医疗患者口碑周报

独立的患者口碑监测项目，只追踪 **26 个医疗实体、32 个具体院区**，不包含原项目的新闻、搜索热度或付费 API 配置。

- 开源页面采集：`gosom/google-maps-scraper`，固定 `v1.30.1`。
- 零 API 费用：不需要 SerpApi、Outscraper、Google Cloud 或其他数据 API 密钥。
- 每周更新：GitHub Actions 每周一 01:00 UTC（北京时间 09:00）运行。
- 并发采集：单进程院内并发 4，不同城市批次最多并行 6 组；页面公开本轮实际耗时，不宣称未经实测的提速倍数。
- 允许偶发失败：单院失败保留上一份真实值；从未成功的地点显示 `—`，不写成 0。
- 隐私最小化：浏览器只收到评分与聚合关键词，不接收评论正文或作者资料。

## 当前真实状态

2026-12-08 的初始页面包含原项目迁移的真实历史评分基线：32 个院区中 19 个有评分。基线的周变化全部为 `null`，页面显示“待对比”，不会伪造首周涨跌。

已在 Mount Elizabeth Hospital（Orchard）做过一次真实开源评分试跑：详细模式的浏览器提前关闭，快速模式连接 Google Maps 时中断，两种模式都没有返回结果。因此本次没有新增开源评分，失败已写入页面诊断。后续能否成功取决于 GitHub Actions 网络、公开页面结构和访问限制。

## 页面内容

1. **院区视图**：当前评分、周评分变化、评论总数、评论数变化、该院新增评论数与关键词、状态和 Google Maps 核验链接。
2. **集团视图**：26 个实体汇总。多院区评分按有评分院区的评论数加权，不是集团官方评分；新增评论关键词仅汇总所属院区；集团总部没有单一患者评分时明确标为“不适用”。
3. **院内关键词**：友好、服务、交通便利、价格、环境设施、等候时间、医患沟通、治疗体验，直接显示在每家医院／院区的表格行内，不设独立关键词版块。
4. **采集健康度**：本轮成功数、尝试数、最近成功时间、失败诊断和旧值保留说明。
5. 国家、状态、关键词筛选，评分与评论数排序，当前筛选结果 CSV 导出。

## 自动运行

工作流：`.github/workflows/weekly.yml`。

| 触发方式 | 评分与评论总数 | 评论主题 |
|---|---:|---:|
| 首次上传或修改工作流 | 是，仅 Mount Elizabeth 单院试跑 | 否 |
| 每周一定时 | 是 | 是 |
| 手动触发，默认“仅评分” | 是 | 否 |
| 手动触发并关闭“仅评分” | 是 | 是 |

只有 `main` 上 `.github/workflows/weekly.yml` 本身的新增或修改会触发上述单院试跑，数据提交不会形成循环。首次运行若没有 `data/reputation.json`，会从原公开仓库的固定提交 `6f7690a…` 下载历史基线，并核验源文件 SHA256；正式数据存在后绝不重复下载或覆盖。

手动触发时可填写 `only`，例如 `Mount Elizabeth`，先运行单院评分试跑。任务会把真实结果写入 `data/reputation.json`，重新生成 `index.html` 与 `site/`，提交到 `main`，再部署 GitHub Pages。

首次使用 GitHub Pages 时，在仓库 **Settings → Pages → Build and deployment → Source** 选择 **GitHub Actions**。本项目不需要配置任何 Secrets。

采集器安装步骤使用 `continue-on-error`，使下载、浏览器安装或页面访问的偶发失败能够进入统一失败处理；Python 离线测试或页面生成代码失败则不会部署。

## 本地运行

要求：Python 3.12、Linux x64、Bash、curl、sha256sum。采集器运行时会安装 Playwright/Chromium；某些 Linux 环境还需要浏览器系统库。

```bash
python -m pip install -r requirements.txt
python src/bootstrap_baseline.py  # 仅在 data/reputation.json 不存在时重建基线
bash scripts/install_scraper.sh
export SCRAPER_BIN="$PWD/.tools/google-maps-scraper"
```

安装脚本同时下载发行二进制和发布方 `checksums.txt`，只接受与目标文件名唯一匹配的 SHA256，校验失败即停止，不会运行未校验的二进制。

### 只打印单院评分试跑，不写正式数据

```bash
python src/weekly.py --ratings-only --only "Mount Elizabeth"
```

### 完整每周运行并写入正式数据

```bash
python src/run_weekly.py
```

### 手动仅评分运行

```bash
RATINGS_ONLY=1 ONLY="Mount Elizabeth" python src/run_weekly.py
```

### 只重新生成页面

```bash
python src/render_site.py
```

### 离线测试与仓库自检

```bash
python src/test_weekly.py
python src/selfcheck.py
```

测试不访问 Google，不调用付费 API，也不修改正式数据。覆盖评分变化、同日重跑、跨来源评论去重、基线评论不重复记为新增、关键词、失败保留旧值和脱敏字段。

## 数据口径

### 周变化

只与当前日期之前的最近成功快照比较。同日重复运行不会把当天较早快照当成“上周”；首次基线没有可比快照，所以显示 `—`。

### 评论去重与新增

优先使用评论 ID，同时使用“院区 + 规范化发布时间”指纹兼容不同来源的 ID 变化。没有发布时间时，使用“院区 + 规范化正文 + 星级”生成指纹，正文本身不保存。迁移基线评论全部带有 `baseline: true`，不会因切换来源再次成为新增评论。

评论记录默认保留 180 天、最多 5000 条，只包含去重标识、院区、发布时间、星级、主题与首次／末次见到时间。公开网页连这些内部去重记录也不下载，只使用聚合结果。

### 失败与地点复核

- 普通地点同时校验名称与地址关键词。
- 指定 `select_first` 的地点按 `candidate_title` 匹配完整候选名称，并继续校验城市／地址，不用模糊相似度直接写入评分。
- 原项目 13 个失败或无评分项均已按原诊断候选、已返回地点标题或最接近的官方院区名称修正；包括 Bangkok 曼谷 4 个医院实体、Fortis Escorts、Aster Cmi、Apollo Greams Road、Sunway、Singapore General、Island、Damansara、Ampang Puteri 和 Mahkota。
- 候选名称修正只提高匹配相关度，不能把网络失败、页面无评分或访问限制伪造成采集成功。
- 已缓存 `placeId` 时优先使用相同地点。
- 多个候选无法唯一确认时不猜测。
- 失败有旧值时标为 `stale`；没有旧值时标为 `error` 并显示 `—`。

## 文件结构

```text
assets/                    页面样式、交互和图标
config/targets.yaml        26 个实体、32 个院区与城市级搜索定位
data/reputation.json       真实评分历史与脱敏评论去重记录
src/weekly.py              开源采集、复核、历史、去重和主题统计
src/run_weekly.py          定时任务入口
src/render_site.py         静态页面生成器
src/test_weekly.py         完全离线测试
src/migrate_baseline.py    一次性历史基线迁移工具
src/bootstrap_baseline.py  首次任务下载固定基线并核验 SHA256
scripts/install_scraper.sh 固定版本下载、SHA256 校验与浏览器安装
templates/page.html        页面模板
site/                      生成后的 GitHub Pages 站点，请勿手改
```

## 限制与合规

公开页面结构、网络、验证码、访问限制或平台条款都可能变化，因此不承诺每周每个院区都有新结果。本项目不绕过验证码、登录、反爬或访问限制。使用者应自行确认其使用方式符合适用法律法规、Google Maps／Google 平台条款和 GitHub Actions 使用政策。

评分和评论版权归原作者或相关权利人所有；Google Maps 链接用于来源核验。本项目与所列医院、Google 或采集器作者没有隶属或背书关系，不构成医疗建议。
