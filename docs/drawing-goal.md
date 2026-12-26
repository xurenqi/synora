# Synora Link 绘画接入
目标：通过现有 Synora Link 让授权 GPT 用户调用本机 8198，无公网本机端口。仅绘画白名单，隔离账号、验证过期和离线、图片仅返回本任务。功能开关默认关闭，不影响语音信箱和实验。交付服务器插件、工作站出站客户端、测试与接入手册。验收包含本机实际生成取图、鉴权隔离与旧功能回归，生产仅经控制中心批准并核对线上版本后发布。

2026-12-22 Synora Link 绘画：本地测试 MCP + 真实 ComfyUI，6 项通过。WAI-XL 512x512，10 步，seed 712，CFG 5 改为 4.5 并指定 euler/normal，均返回 JPEG。验证越界拒绝、重复请求、权限隔离与旧功能回归。记录 F:/Anima/records/link-live.log。未验证线上鉴权、离线超时、其他模型和 GPT 端。生产未发布。



## 发布和使用
最后更新：2026-12-22（新加坡）
已部署至腾讯云 synora-link-mcp.service。备份和回滚说明在 /var/backups/synora-draw-20261222。仅增量合并，不用本地旧版覆盖线上。
先启动本机 8198 和 8199，双击 F:/Anima/link_draw.cmd，在浏览器确认 Synora Link Studio，保持窗口打开。失效后重启。旧 cloudflared 方式停用。OAuth 仅存内存，设备密钥位于本机 LocalAppData/SynoraDraw，服务器只存摘要。首次接单通过设备和原星研所有者检查。无新增公网端口。
刷新 GPT 工具列表。draw 传 prompt、唯一 request_key，可传 model、seed、cfg、steps、width、height、sampler、scheduler。draw_result 传 task_id 取预览。改参时指定 previous_task_id 和新请求键。预览保留 30 分钟，重启清空，原图在工作站。长任务期间可能暂时报离线。指定采样器或调度器时走本机 8199 固定模板。
最后更新：2026-12-22（新加坡）。腾讯云 Synora Link 任务 1828e211-a76a-45c1-88cc-0738957d4898 成功，线上 23 个工具含 draw、draw_result。首张原图 txt_00010_.png 已生成，初次回传解析失败，本地已修复，等待 OAuth 复测。恢复说明见 /var/backups/synora-draw-20261222，使用见 docs/drawing-goal.md。服务器发布说明已写，本地验收说明未同步。
最后更新：2026-12-22（新加坡）。Synora Link 线上 OAuth MCP 客户端已验证 23 个工具，draw 和 draw_result 实测成功。任务 822a7ad22cb4a5be60f11577885a8173、45751bf5d6d95cc69fa38635757d3cf4，WAI-XL 512×512，10 步，继承 seed 7412，CFG 5→4.5，euler_ancestral/sgm_uniform→euler/normal。PNG 元数据及两份 JPEG 回传均核验。未实测 ChatGPT 界面、其他模型及长时间续期。 发布记录同步成功 0a22379e-7e53-4572-9d3b-83e164954d61。
2026-12-22 补充目标：在 Synora Link 的 draw 与 draw_result 说明内提供默认用法、参数和调参规则；Windows 当前用户登录时自动启动本机工作站与连接器，避免重复进程，验证文案、启动方式和缓存保护，不改授权范围。
最后更新：2026-12-22。线上任务 22664a9f-d9d5-4770-a3e0-110553f91207 已更新 draw、draw_result 工具说明，哈希核对及 active 通过。本地 6 项回归通过。新增 F:/Anima/Synora-Start.cmd、link_startup.py 和 link_vault.py，当前用户 DPAPI 模拟缓存重载和已有进程复用通过。旧连接器仍在内存运行，下次启动新版连接器首次需 OAuth。系统拒绝自动写入启动文件夹，需用户将 Synora-Start.cmd 复制至 shell:startup，移除该副本可取消。实际重启、正式令牌续期、ChatGPT 刷新未验收。
最后更新：2026-12-22。按需启动取代之前的全站启动。Synora-Start.cmd 只启动连接器，不配置登录自启。收到有效绘画任务后 link_draw.py 调用 link_startup.ensure_station 启动 8199、8198，不自动关停。手动 stop.cmd 关闭本机绘画服务并保留连接器。真实冷启动测试 b867ce57-af80-4113-b7c3-b481201c0ca5，512×512 JPEG 47018 字节，任务期间拒绝关停，完成后两服务保持运行，手动关闭后仅连接器在。此轮从工作进程入口测试，未重新由 GPT 远端提交。仅本地变更。

## 2026-12-27：15 位种子与工作站提示词兼容（候选）
- MCP `draw` 显式 seed 接受整数 0–999999999999999，原先 0–2147483647 的种子保持合法。首次不传 seed 时，由服务端均匀生成 100000000000000–999999999999999（含端点）；重试、改图及切模型继承已有 seed，显式提供新 seed 则替换。均小于 JavaScript 安全整数上限。
- JSON Schema 与服务端范围校验同步。提示词使用英文逗号分隔标签、标准 `(tag:1.2)` 权重，不增加前端专用分类、锁定或禁用字段。模型、工作站轮询、授权、任务回执、队列及过期策略不变。
- 用户提供的 896×1152、28 步热态基准约 15–28 秒；不作为任务硬超时。
- 验收：新增 MCP schema、随机端点、历史种子、越界拒绝、重复请求、种子继承、工作站轮询和 JPEG 回传测试。本次隔离环境的 MCP SDK 为 1.29.0（仓库要求 >=1.29.1），原版无法直接加载；用仅测试环境的兼容适配（宿主入口及 ImageContent 构造参数差异）运行绘画、信箱 MCP、语音 7 项通过，不修改项目测试断言或 SDK 依赖；另有 11 项信箱/授权/客户端原生回归通过。待实际生产 SDK 与真实工作站验收。
- 发布须先核对线上 drawing.py 与候选基线差异，只增量更新、备份原文件，暂停绘画任务后经控制中心批准，仅重启 synora-link-mcp.service；不修改认证、配置和其他服务。未部署。


## 2026-12-27 · 15 位种子正式发布（新加坡时间）
腾讯云已按固定提交 d990b812 下载并核对三份源码/测试文件，确认生产 drawing.py 原哈希匹配、现有 mcp_host.py 另有线上差异且未覆盖。服务实际 Python `/opt/synora-link/mcp-venv/bin/python`，MCP SDK 2.3.0；首次隔离测试因命名空间包被已安装包遮挡而在导入阶段失败（任务 4f21820d-72dc-41fd-a47b-f0b1058cfbd2），未改生产。明确临时包边界及权限后，原生 4 项隔离回归全部通过（含种子范围/随机端点、幂等、继承、工作站回传、信箱认证）。任务 5a5092f2-0a26-47e2-a7d1-c9a91be392c6 成功发布，只替换 `/opt/synora-link/synora_link/drawing.py` 并重启 `synora-link-mcp.service`，新进程 active；最终 SHA256 `4cb6f3f784d093c672be0e1f5a944429c9ac21b75fba505b13db136ef1812a48`。原文件及发布记录在 `/var/backups/synora-draw-20261227-seed-d990b812`。其余生产代码、配置、授权和工作站文件未改。Synora Link 私有插件技能 1.1.1 已更新并回读，App 绑定保持不变。真实 ChatGPT 工作站验收首次调用获 OAuth invalid_grant，未提交生图，已发起重新连接；完成真实回传前不称端到端验收通过。PR #10 仍为候选分支源码记录，未合并。
