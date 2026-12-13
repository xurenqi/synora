# Synora Link 接手说明
最后更新 2026-12-13（新加坡时间）

以 docs/link-lab-goal.md 和 synora_link/README.md 为准。实验适配基于 ef6fe44，默认关闭。仅本地更新，服务器未同步。下一步核实生产检出版本、原星研接口、独立 probe 单元及授权主体，在 Linux 复测后按审批流程部署。不要给 MCP 增加模型密钥或信箱管理权限。

## 2026-12-13 统一入口修订
原星研位于腾讯云 synora-v1-mcp 的 lab-6161c74，五个工具挂载于 /lab/mcp。以 synora_link/README.md 的统一入口为准，上一版一次性探针方案已替换。生产入口使用独立服务覆盖文件，保留原星研监听和 Link 地址。详细回执见目标文档。
