# 腾讯云 MA 配对实验预检

普通账户 ubuntu 在腾讯云建立临时目录。首次从 GitHub 检出研究分支时 TLS 连接中断（Git 退出 128）。在已搜索的本机 Git 副本中未找到指定提交，第二次限时检出超时（退出 124）。服务器未确认完成检出。

状态查询显示 synora-v1.service 和 synora-v1-mcp.service 正在运行。已安装的 synora-qwen-gateway.service、synora-chat-worker.service 和独立实例的 gateway/worker 均列为 disabled，运行清单中未见活动实例。按 provider.sock、gateway 及模型名称筛选本机 Unix 监听，仅发现浏览器读取套接字。当前普通账户命令处于腾讯云命令执行器独立服务组。研究版本的共享网关要求指定 worker 身份及有效授权，独立实例网关也检查本实例身份。业务 MCP 的聊天发送会写入正式消息。现有可见入口未提供可批准给本次独立实验的双模型调用路径。

未启动实验。没有逐题回复，无法评价 MA 的回答收益、无关记忆或更正遵从，也无 Token、缓存和响应时间数据。预检未发起模型请求。
