# MA × ACE 真实配对实验运行记录

在提交 `3232ee0e` 上执行了 `python -m evals.ma_live_pair --live --out ma-live-results`。实际完成 0/4 组配对，使用 0/16 次模型 API 调用。

首次启动因缺少 filelock 而终止。在临时虚拟环境安装 rebuild/requirements.txt 后再次运行，live_providers() 因两家模型的配置均未提供而退出，退出码为 1。缺失变量名称见 [summary.json](summary.json)，最终运行的原始异常见 [stderr.txt](stderr.txt)。异常发生在脚本创建输出目录之前，本摘要依据退出记录编制。

P1（唱机修复）和 P2（风铃位置）均无开关组回复，因此无法判断联想是否改善回答。N1（拒绝回忆）和 N2（更正到门口）也均无回复，无法评估无关记忆侵入或当前更正的遵从情况。千问和 DeepSeek 均无调用回执，Token 用量、缓存命中率和响应时间均记为 null。
