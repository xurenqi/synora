# Synora Link 接手说明
最后更新 2026-12-13（新加坡时间）

以 docs/link-lab-goal.md 和 synora_link/README.md 为准。实验适配基于 ef6fe44，默认关闭。仅本地更新，服务器未同步。下一步核实生产检出版本、原星研接口、独立 probe 单元及授权主体，在 Linux 复测后按审批流程部署。不要给 MCP 增加模型密钥或信箱管理权限。

## 2026-12-13 统一入口修订
原星研位于腾讯云 synora-v1-mcp 的 lab-6161c74，五个工具挂载于 /lab/mcp。以 synora_link/README.md 的统一入口为准，上一版一次性探针方案已替换。生产入口使用独立服务覆盖文件，保留原星研监听和 Link 地址。详细回执见目标文档。

## 已部署（最后更新：2026-12-13，新加坡时间）
87a6340 已上线腾讯云。原星研与 Link 共用现有 Synora Link 插件入口，客户端重新发现均返回八项工具。生产恢复用 /var/backups/synora-link-87a6340 和两个 95-link-bridge.conf。以本节取代早期未部署状态。未运行真实模型，未推送 GitHub。

## 配额调整（最后更新：2026-12-14，新加坡时间）
见 docs/lab-quota.md。目标 1000/日、32/批。已获两个 MCP 的重启授权，须等待腾讯云控制中心任务回执。未发布前仍以线上 list_models 为准。仅本地更新，服务器未同步。

## 2026-12-14 配额上线回执
最后更新：2026-12-14（新加坡时间）。此前待审批状态已结束。腾讯云 4a98a5a 已部署，rebuild/model_lab.py、synora_link/lab.py 和 99-lab-quota.conf 生效。Linux 25 项通过。实测 list_models 为每日 1000、单批 32、已使用或预留 94，两端 MCP 参数已同步，信箱与收件未重启。未发起付费实验。详见 docs/lab-quota.md。

## 星澪语音（最后更新：2026-12-14，新加坡时间）
接手见 docs/voice.md，现有 Link 的独立语音功能。仅允许重启 synora-link-mcp，严禁连带重启其他业务。语音文件和参考片段不纳入仓库。

腾讯云已部署，仅重启 synora-link-mcp。ChatGPT 和直连均核验 10 个工具，浏览器加载 5.07 秒音频，手机实机待验。
