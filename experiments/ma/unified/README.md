# 联合运行入口

从仓库根目录安装 `pip install '.[rebuild,rebuild-ma]'`。准备 Node.js，以及
`Xenova/bge-small-zh-v1.5` 的 `tokenizer.json` 和 `onnx/model.onnx`，按原目录结构保存。
将 `SYNORA_MA_MODEL_CACHE` 指向该目录，在已有 rebuild host 设置 `SYNORA_MA_AVAILABLE=1`，并在账号设置中选择 shadow 或 consume。
运行时仅加载本地模型，首次加载校验两个文件的 SHA-256。检索、重排、拒绝门和意图识别均在本机执行。
shadow 记录候选和判断；consume 允许 ACE 使用这些结果。明确的工具命令继续走工具入口。

consume 使用最近五个已完成轮次，在上下文预算内保留连续后缀。认知任务按完成轮次迁移。
自动认知反馈已启用且认知模型可用时，每六轮形成一次批评窗口。显式事实评价通过候选卡片提交，
与“有帮助 / 不相关”的评价分别保存。认知模型只能评价有实际投影片段且来源仍可复核的轮次。

逐字核验在回复落库和中断恢复时重新读取来源版本；缺少可复核原文时返回无法确认。
直接路线的充分性判定覆盖“我以前说过‘某句话’吗”一类原话存在性问题，支持中文双引号和直角引号。
历史对话的角色和版本、可见性、槽位、时间冲突及上下文预算参与判断。候选被拒绝或需要解释时，
自动调度可选 B。C 保留独立复核。模型解释属于认知输出。原始候选的语义得分不代表事实可信度。

## 复现参数

原实验导出脚本另需 scikit-learn。从仓库根目录执行：

```sh
PYTHONPATH=. python experiments/ma/context_feedback/r1_r4/export_calibration.py "$SYNORA_MA_MODEL_CACHE"
PYTHONPATH=. python experiments/ma/context_feedback/r1_r4/export_intent.py
```

R1 使用已提交的四位小数重排权重，在原开发集拟合标准化拒绝门，测试集仅用于核对。
R3 使用原训练分区、五折折外概率和字符 SVM，导出数值参数。服务运行时无需训练。
