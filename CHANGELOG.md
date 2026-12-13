# 变更记录
最后更新 2026-12-13（新加坡时间）

## 2026-12-13
为隔离通信与独立模型实验，在 synora_link/production.py 提取已验签主体，mcp_host.py 按授权提供 lab.py 的提交和读取工具，独立进程复用原一次性探针。新增 test_lab.py、目标与接手说明并更新模块 README。新增 6 项通过，全套 23/24 通过，余下 Windows os.fchmod 错误已在原版本复现。未推理、未部署，Linux 验收待完成。仅本地更新，服务器未同步。

## 2026-12-13 复用真实星研
rebuild/link_lab.py 和 synora_link/{lab,mcp_host}.py 以独立签名和所有者校验接入原实验服务，恢复原 production.py，替换模拟测试并加入跨服务测试。Linux 分组 11、19、2 项通过（有重叠），收件测试本地 5 项通过。同步更新目标、README 和接手说明。发布状态以目标文档最终回执为准。
