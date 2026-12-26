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

2026-12-22 Synora Link 绘画：本地测试 MCP + 真实 ComfyUI，6 项通过。WAI-XL 512x512，10 步，seed 712，CFG 5 改为 4.5 并指定 euler/normal，均返回 JPEG。验证越界拒绝、重复请求、权限隔离与旧功能回归。记录 F:/Anima/records/link-live.log。未验证线上鉴权、离线超时、其他模型和 GPT 端。生产未发布。
最后更新：2026-12-22（新加坡）。腾讯云 Synora Link 任务 1828e211-a76a-45c1-88cc-0738957d4898 成功，线上 23 个工具含 draw、draw_result。首张原图 txt_00010_.png 已生成，初次回传解析失败，本地已修复，等待 OAuth 复测。恢复说明见 /var/backups/synora-draw-20261222，使用见 docs/drawing-goal.md。服务器发布说明已写，本地验收说明未同步。
最后更新：2026-12-22（新加坡）。Synora Link 线上 OAuth MCP 客户端已验证 23 个工具，draw 和 draw_result 实测成功。任务 822a7ad22cb4a5be60f11577885a8173、45751bf5d6d95cc69fa38635757d3cf4，WAI-XL 512×512，10 步，继承 seed 7412，CFG 5→4.5，euler_ancestral/sgm_uniform→euler/normal。PNG 元数据及两份 JPEG 回传均核验。未实测 ChatGPT 界面、其他模型及长时间续期。 发布记录同步成功 0a22379e-7e53-4572-9d3b-83e164954d61。
最后更新：2026-12-22。线上任务 22664a9f-d9d5-4770-a3e0-110553f91207 已更新 draw、draw_result 工具说明，哈希核对及 active 通过。本地 6 项回归通过。新增 F:/Anima/Synora-Start.cmd、link_startup.py 和 link_vault.py，当前用户 DPAPI 模拟缓存重载和已有进程复用通过。旧连接器仍在内存运行，下次启动新版连接器首次需 OAuth。系统拒绝自动写入启动文件夹，需用户将 Synora-Start.cmd 复制至 shell:startup，移除该副本可取消。实际重启、正式令牌续期、ChatGPT 刷新未验收。
最后更新：2026-12-22。按需启动取代之前的全站启动。Synora-Start.cmd 只启动连接器，不配置登录自启。收到有效绘画任务后 link_draw.py 调用 link_startup.ensure_station 启动 8199、8198，不自动关停。手动 stop.cmd 关闭本机绘画服务并保留连接器。真实冷启动测试 b867ce57-af80-4113-b7c3-b481201c0ca5，512×512 JPEG 47018 字节，任务期间拒绝关停，完成后两服务保持运行，手动关闭后仅连接器在。此轮从工作进程入口测试，未重新由 GPT 远端提交。仅本地变更。


## 2026-12-27 · 绘画 MCP 15 位种子候选（新加坡时间）
以 `docs/drawing-goal.md` 末节为准。基线 d24caff；新随机种子 100000000000000–999999999999999，显式 0–999999999999999，原任务继承及幂等保留；工具 schema、范围检查、提示词说明同步。候选变更 `synora_link/drawing.py`、`synora_link/test_drawing.py`；11 项原生非 MCP 回归、7 项使用本地 1.29.0 兼容测试适配的 MCP/语音回归通过，目标 SDK 原生测试及真实工作站生图待验。PR #10 指向 codex/link-lab，未合并，未部署。后续经控制中心核对线上基线、备份、审批，仅重启 synora-link-mcp.service；不得覆盖其他生产变更。


## 2026-12-27 · 15 位种子正式发布（新加坡时间）
腾讯云已按固定提交 d990b812 下载并核对三份源码/测试文件，确认生产 drawing.py 原哈希匹配、现有 mcp_host.py 另有线上差异且未覆盖。服务实际 Python `/opt/synora-link/mcp-venv/bin/python`，MCP SDK 2.3.0；首次隔离测试因命名空间包被已安装包遮挡而在导入阶段失败（任务 4f21820d-72dc-41fd-a47b-f0b1058cfbd2），未改生产。明确临时包边界及权限后，原生 4 项隔离回归全部通过（含种子范围/随机端点、幂等、继承、工作站回传、信箱认证）。任务 5a5092f2-0a26-47e2-a7d1-c9a91be392c6 成功发布，只替换 `/opt/synora-link/synora_link/drawing.py` 并重启 `synora-link-mcp.service`，新进程 active；最终 SHA256 `4cb6f3f784d093c672be0e1f5a944429c9ac21b75fba505b13db136ef1812a48`。原文件及发布记录在 `/var/backups/synora-draw-20261227-seed-d990b812`。其余生产代码、配置、授权和工作站文件未改。Synora Link 私有插件技能 1.1.1 已更新并回读，App 绑定保持不变。真实 ChatGPT 工作站验收首次调用获 OAuth invalid_grant，未提交生图，已发起重新连接；完成真实回传前不称端到端验收通过。PR #10 仍为候选分支源码记录，未合并。
