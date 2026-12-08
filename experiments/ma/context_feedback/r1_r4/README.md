# Synora · MA 独立研究（R1–R4 批量实验套件）

- **基线提交**：`286d61b9b06c9077871bc0d6c42e9e86df6f5d07`（分支 `research/ma-context-feedback-20261208`）
- **独立研究分支**：`research/ma-r1-r4-20261208`
- **生产代码隔离声明**：本目录所有实验均通过 `common/ma_bridge.mjs` 逐字只读调用 `rebuild/ma_runtime/dsh_ma.mjs` 中的 `maCues`、`maSignals`、`remember`、`reinforce`、`retrievalInducedForgetting`、`retentionOf`、`sweep`，**零修改生产代码、数据库、模型配置或现有服务，零私人聊天数据，零付费 API 调用**。

## 目录结构

```text
experiments/ma/context_feedback/r1_r4/
├── README.md                 # 本索引与一键复现指南
├── SUMMARY_R1_R4.md          # R1–R4 总研究结论、统一前置认知架构建议与待解问题
├── R1_REPORT.md              # R1 联想算法优化与拒绝机制可靠性报告
├── R2_REPORT.md              # R2 双重权重机制（8小时半衰期 + 可信度隔离）报告
├── R3_REPORT.md              # R3 语义意图敏感机制（2-Factor 语气×接地门）报告
├── R4_REPORT.md              # R4 五维解耦反馈学习与 DSH 强化机制报告
├── common/
│   ├── ma_bridge.mjs         # Node 桥接：逐字调用 rebuild/ma_runtime/dsh_ma.mjs 并输出 SHA-256 指纹
│   └── embedder.py           # 本地 CPU ONNX BAAI/bge-small-zh-v1.5 编码器 + Okapi BM25 + 环境采集
├── r1_data.py / run_r1.py    # R1：36 领域非模板语料（主题+时间三向隔离）与 19 方法对照
├── r2_data.py / run_r2.py    # R2：30 领域双重权重语料与 0.5h–72h 衰减曲线实验
├── r3_data.py / run_r3.py    # R3：602 条 8 类意图语料（含零关键词与对抗陷阱）与 15 模型对照
├── r4_data.py / run_r4.py    # R4：16 领域 600 轮双波偏好漂移 + 5 项反馈压力测试 + DSH 实机回放
└── outputs/
    ├── r1_summary.json / r1_results_raw.json
    ├── r2_summary.json / r2_results_raw.json
    ├── r3_summary.json / r3_results_raw.json
    └── r4_summary.json / r4_results_raw.json
```

## 环境依赖与一键复现命令

所需运行环境：Node.js ≥ 22，Python 3.12（`numpy`, `scipy`, `scikit-learn`, `onnxruntime`, `tokenizers`, `huggingface_hub`）。首次运行会自动缓存 `Xenova/bge-small-zh-v1.5` 的 ONNX FP32 模型（~95 MB）到 `/home/antigravity/.cache/synora_ma_models/bge-small-zh-v1.5`（可通过 `SYNORA_MA_MODEL_CACHE` 覆盖）。

在仓库根目录执行：

```bash
# R1：联想算法优化与校准拒绝门控（~39s）
python3 experiments/ma/context_feedback/r1_r4/run_r1.py

# R2：双重权重机制与 8 小时半衰期扫描（~22s）
python3 experiments/ma/context_feedback/r1_r4/run_r2.py

# R3：轻量级语义意图敏感机制（~38s）
python3 experiments/ma/context_feedback/r1_r4/run_r3.py

# R4：五维独立反馈学习与 DSH 强化（~95s）
python3 experiments/ma/context_feedback/r1_r4/run_r4.py
```
