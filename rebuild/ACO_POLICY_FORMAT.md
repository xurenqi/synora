# ACO 本地训练策略包 v1

ACO（自适应认知编排器，Adaptive Cognitive Orchestrator）沿用 ACE 内部模块、数据库表及原接口。网页入口：认知 → 管理认知 → 自适应认知编排（ACO）。

## JSON 文件

- schema: `synora.aco.policy.v1`
- feature_id: `blake2s32-be-char-1-3-casefold-whitespace-1600-l2-v1`
- dimension: 1024
- routes: 路线 ID 映射到 revision（整数）及 steps（字符串数组）；必须与服务器实际定义相符。
- parameters: 同一组路线 ID 对应 1025 个有限数值：前 1024 个特征权重，最后一个偏置。至少两条、最多 32 条路线。
- metrics（可选）：samples、holdout（非负整数）、agreement（0–1）。仅作为训练器报告展示，不作为本地评估证据。
- 文件最大 2 MiB；仅 JSON 数据，不包含可执行程序、模型密钥、训练文本或私有会话。

特征和参数计算应直接遵循 rebuild/ace.py 的 features、scores、fit，而不是仅凭维数猜测兼容。导入不会替换当前使用版本；网页可选择启用、评估、切回旧版本。外部指标不改变自动调度的现有本地评估条件，未经充分本地评估的导入版本仅提供旁路预测。评估只计算与已有标签的一致率，不证明聊天质量。原有自动训练设置仍生效，可能在后续训练时切换至新的候选版本。

本合同为服务器候选实现；待 Windows 训练器实际输出包联调确认。
