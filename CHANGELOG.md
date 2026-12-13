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
