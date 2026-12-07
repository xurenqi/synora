# MA T4：证据准入与效用竞争分离

基于 T3 1a3ab555，独立实验。Codex 完整核心 model.py 仍未提供或同步，未声称复用其实现。T4 不改变 T3 证据计算：只处理外部已经准入的候选，不是完整激活流水线，也不是动力学侧抑制。

显式标注有用/无用的样本训练带 L2 正则的逻辑回归。五项特征（当前目标匹配、新信息、具体性、重复当前话语、情境冲突）均为外部提供的[0,1]数值，当前未实现自动提取。学习与推理分离。默认效用阈值0.5；候选预算边界分差不超过0.02时放弃模糊竞争组，不用编号决定语义胜负。关联证据门槛不能被效用覆盖。不将使用、输出或激活当作训练标签。

## 实际 Python 执行
新增10项测试通过（0.345秒，非性能基准）。源码 blob 748bc8f421ff4beb9315092308712548f719763c，测试 blob 5726bad91c188f993af6e522e7249ccfbb3f6860。运行命令：cd experiments/ma && python test_utility.py。未重跑旧测试。

固定种子801训练1200条随机特征，标签由人为线性规则生成；种子802独立测试200组各5个已准入候选（唯一有用目标+4干扰，证据分数假设完全并列）。编号顺序正确47/200；效用排序正确153/200、拒选47/200、错误0/200。另200组只有无用候选全部拒选；反转候选顺序并改编号，200组结果不变。训练得到截距及五项权重约[-.4604,1.9281,.8655,.4472,-1.3898,-2.0517]。这是已知规则可学习性验证，并非真实用户偏好或历史召回准确率，也非全链路实测。

## 目标分布改变（另行实际执行）
以下代码与上面测试使用同一冻结模型，改变标签规则，生成200组新候选。结果正确79、错误1、拒选120。说明零错不具泛化保证，且保守策略可能明显漏召回。

```python
from test_utility import train, features
import random
m=train()
rng=random.Random(803)
def shifted(f):
    return int(2*f["goal_match"]+.2*f["novelty"]+1.5*f["specificity"]
               -.3*f["echo"]-2*f["context_conflict"]>.3)
out={"correct":0,"wrong":0,"abstain":0}
for _ in range(200):
    pos=features(rng)
    while not shifted(pos):pos=features(rng)
    fs=[pos]
    while len(fs)<5:
        f=features(rng)
        if not shifted(f):fs.append(f)
    rng.shuffle(fs)
    got=m.select([{"ref":str(j),"features":f} for j,f in enumerate(fs)])
    out["abstain" if not got else "correct" if shifted(fs[int(got[0][0])]) else "wrong"]+=1
print(out)
```

## 下一步
效用排序能消除编号优先，但人工特征和标签规则过于简单，存在规则泄漏式乐观结果；拒选率不可忽略。不能据此称解决 Codex 的全历史竞争失败。优先构造自然中文对话与全候选独立标注基准，包含当前线索原句、间接目标、无目标、相似干扰、顺序交换及目标变化；冻结特征提取和阈值后对照 v0.2/T3、Codex（源码可用时）及新排序。效用证据应由独立反馈而非命中次数得到。研究归属和权限由上游负责，未接入 ACE、注意力、真实历史、服务器、模型或其他模块。保留原始记录。