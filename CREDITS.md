# 开源与数据署名

## 采集器

- 项目：[gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper)
- 固定版本：[`v1.30.1`](https://github.com/gosom/google-maps-scraper/releases/tag/v1.30.1)
- 许可证：MIT，版权归该项目的作者及贡献者所有。
- 本项目通过命令行调用其发行二进制，不复制或修改其源代码。

## Python 依赖

- [PyYAML](https://pyyaml.org/)：读取监测配置，MIT 许可证。

## 页面资源

页面样式、交互、图标和 PWA 资源均为本项目生成。使用操作系统中文字体与等宽字体，不加载外部字体、图片、前端框架或分析脚本。

## 数据来源

- 新结果：公开 Google Maps 地点页面，由上述开源采集器读取；具体来源链接随院区展示。
- 初始历史基线：原项目已公开的真实评分与评论元数据，原采集来源为 SerpApi，页面逐行标注为“历史基线（SerpApi）”。

评分、评论及地点信息归相应权利人所有。医院名称仅用于识别监测对象，不表示任何隶属、合作或背书关系。
