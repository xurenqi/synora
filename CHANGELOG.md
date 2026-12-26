# 变更记录
最后更新 2026-12-13（新加坡时间）

## 2026-12-13
为隔离通信与独立模型实验，在 synora_link/production.py 提取已验签主体，mcp_host.py 按授权提供 lab.py 的提交和读取工具，独立进程复用原一次性探针。新增 test_lab.py、目标与接手说明并更新模块 README。新增 6 项通过，全套 23/24 通过，余下 Windows os.fchmod 错误已在原版本复现。未推理、未部署，Linux 验收待完成。仅本地更新，服务器未同步。

## 2026-12-13 复用真实星研
rebuild/link_lab.py 和 synora_link/{lab,mcp_host}.py 以独立签名和所有者校验接入原实验服务，恢复原 production.py，替换模拟测试并加入跨服务测试。Linux 分组 11、19、2 项通过（有重叠），收件测试本地 5 项通过。同步更新目标、README 和接手说明。发布状态以目标文档最终回执为准。

## 2026-12-13 上线回执
最后更新：2026-12-13（新加坡时间）。腾讯云 87a6340 已于 23:27:25 上线，备份和 SHA256 比对通过。只重启两个 MCP 单元，原星研和信箱数据保持原位。ChatGPT 原应用刷新并更新说明，云端和直连均发现八个工具。未测试真实模型或发信。生产范围、测试和回滚见 docs/link-lab-goal.md 与 synora_link/README.md。

## 2026-12-14 实验额度
最后更新：2026-12-14（新加坡时间）。修改 synora_link/lab.py 与 test_lab.py 的单批限制及 MCP schema，新增 rebuild/patch_lab_quota.py 和 synora_link/test_quota.py 以对原服务执行限定版本的补丁及模拟边界测试。目标及模块说明已更新，本地 13 项通过。等待控制中心批准隔离测试，未部署。仅本地更新，服务器未同步。

## 2026-12-14 配额上线回执
最后更新：2026-12-14（新加坡时间）。此前待审批状态已结束。腾讯云 4a98a5a 已部署，rebuild/model_lab.py、synora_link/lab.py 和 99-lab-quota.conf 生效。Linux 25 项通过。实测 list_models 为每日 1000、单批 32、已使用或预留 94，两端 MCP 参数已同步，信箱与收件未重启。未发起付费实验。详见 docs/lab-quota.md。

## 2026-12-14 星澪语音
最后更新：2026-12-14（新加坡时间）。新增 voice/ 合成和套接字服务、synora_link/voice.py 与测试，mcp_host.py 支持按需语音及同账号播放。更新 README、目标及接手说明。本地 11 项测试和腾讯云 5 项通过。腾讯云短句实测 16.1 秒，峰值约 679 MiB。发布验收详见 docs/voice.md。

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
