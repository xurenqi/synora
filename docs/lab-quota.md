# Synora Link 实验配额
最后更新：2026-12-14（新加坡时间）

调整原星研和 Link 单批上限至 32，UTC 每日配额 1000。保留原权限、计费、并发串行、大小和历史记录约束。验收 32/33、1000/1001 边界，检查通信回归和线上 list_models，不触发真实付费推理。

## 2026-12-14 本地验收
原服务哈希已核对。上线前 list_models 实测 daily_limit 100、max_trials 8、daily_reserved_or_used 94。原队列上限 16，需同步调整到 32，保留单工作线程与原有请求体保护。已用本地模拟供应商执行 13 项 Link、签名与收件测试，全部通过。rebuild/patch_lab_quota.py 仅适用于哈希匹配的 lab-6161c74 测试副本。待控制中心批准隔离目录任务后执行 Linux 配额边界测试、备份、发布及生产回读。仅本地更新，服务器未同步。

## 正式验收（最后更新：2026-12-14，新加坡时间）
本地代码 4a98a5a 已部署。腾讯云隔离测试 25 项通过，包含 32/33、1000/1001、取消释放额度和权限回归。发布前未完成实验为零。两份生产源码哈希与测试一致，只重启两个 MCP 服务，信箱与收件服务仍从 12 月 9 日持续运行。未迁移、删除或重置实验记录，未发起真实推理。线上 Synora Link list_models 实测 daily_limit=1000、max_trials=32、daily_reserved_or_used=94。刷新后 ChatGPT 云端与 Codex 直连均返回 run_experiment 的 trials 上限 32。按 UTC 日计算，队列含执行中任务最多 32，仍为串行。
回滚需核对无活动任务、恢复 /var/backups/synora-quota-20261214 内两个 .orig 文件并撤下 99-lab-quota.conf，重载后按授权重启两个 MCP 单元。新发布档案位于 /opt/synora-link/releases/4a98a5a。未推送 GitHub。
