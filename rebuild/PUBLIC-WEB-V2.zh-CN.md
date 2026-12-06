# 只读联网扩展 V2
最后更新：2026-12-06 (UTC+08:00)

基线：a364df1587338ea8a134750c31a00df60355a712。候选分支 feature/public-web-adapters-v2-20261206，尚未部署。
沿用每轮明确许可、千问查询判断、B路线末尾一次交流生成、固定公开端点、8秒查询预算、公开DNS固定连接、证据大小限制、无浏览器动作。无需数据库迁移。不改变用户权限及现有生产配置。

## 数据源与配置
- SYNORA_WEB_ENABLED=1；SYNORA_WEB_SOURCES=github,wikipedia,weather 可作为无需新凭据的非商业候选，先独立真实验收。默认 github。
- auto：原回环 SearXNG（SYNORA_SEARXNG_PORT，需自有合规搜索后端）或 Brave Search API（SYNORA_BRAVE_API_KEY）。
- news：Brave News API（同一服务密钥），默认近一周，来源日期以实际字段为准。
- wikipedia：MediaWiki REST search/page，返回搜索摘要而非全文；此前 Action API 生产服务器请求超时，REST 尚待真实验收。
- weather：Open-Meteo 地名匹配、当前模型天气及三日预报；非商业免费服务须遵守使用条款及署名要求。仅公开城市名，不传精确用户位置；重名地区提示确认。
- fflogs：SYNORA_FFLOGS_CLIENT_ID / SYNORA_FFLOGS_CLIENT_SECRET；客户端凭据流，固定只读 GraphQL 查询；仅用户提供公开16位报告代码。先检查 visibility，非 public 不读取详情；再次检查返回可见性。仅前8场战斗摘要，不读取角色身份、私人或未列出报告。
- stocks：SYNORA_ALPHA_VANTAGE_KEY，GLOBAL_QUOTE；仅股票代码，返回最近交易日和报价，不能视作实时行情。正式启用前核对数据授权及共享使用条款。
- 正文：可选 Trafilatura 和管理员显式允许的 HTTPS 主机 SYNORA_ARTICLE_HOSTS；仅 auto/news 中的搜索结果，遵循 robots、无重定向及账号操作。不含动态网页浏览器。没有独立的任意URL工具。

未配置的可选来源不出现在能力清单；其故障不改变现有聊天权限。API凭据由管理员通过私有配置提供，不写入仓库或模型提示。禁止以真实个人账号、私人数据、未授权网络路径代替。
上线顺序：先 CI 模拟回归，独立环境真实验证每个来源，配置适用的凭据和服务；只启用真实通过的来源，最后真实千问自主选择及 DeepSeek 一次最终答复验收。尚未通过真实外部源测试，不宣称上线。

参考：
- https://www.mediawiki.org/wiki/API:REST_API/Reference/en
- https://open-meteo.com/en/docs
- https://open-meteo.com/en/docs/geocoding-api
- https://api-dashboard.search.brave.com/documentation/services/web-search
- https://api-dashboard.search.brave.com/documentation/services/news-search
- https://www.fflogs.com/api/docs
- https://www.fflogs.com/v2-api-docs/ff/report.doc.html
- https://www.alphavantage.co/documentation/
