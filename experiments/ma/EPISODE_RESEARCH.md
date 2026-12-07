# MA T6：事件身份与来源证据的边界

基于 T5 53545021。独立隔离原型，仅合成数据，无生产修改、额外模型调用或真实历史。与 T5 不同，实验观察明确提供历史事件来源 ID；学习 cue→具体 episode，而非 cue→词。来源不是模型自动抽取的，也不能从召回结果自行生成。候选包括所有32条历史，包含同词干扰、字面原句和训练回复；无来源支持者不准入。以平滑风险差排序，至少2次支持，预算1时近似并列拒选。不使用 T4 效用分数。单账号内存实验，无真实权限实现。

## 实际执行

cd experiments/ma && python -S test_episode.py

实际运行退出0，10项单测通过（0.002秒，非性能基准）。源码 git blob 5f1cbcd2c28a0975e8a931c963f95b07dc490d0a，测试 d1da5a574aaaa280ea43d55dfed0edf6c29aa751。未重复运行旧测试。首次本地写入时换行转义错误，修正后执行通过。

6组中文构造历史×2种连接顺序，共12个查询/条件。每个条件：

| 来源 | 正确 | 错误 | 拒选 |
|---|---:|---:|---:|
| 正确来源 | 12 | 0 | 0 |
| 无来源 | 0 | 0 | 12 |
| 错误来源 | 0 | 12 | 0 |
| 正误来源并存 | 0 | 0 | 12 |

这是已知来源条件下的干预实验，不是自主识别准确率。正确目标已经编码在外部来源信息中，不能据此宣称解决 T5。

另行实际执行：对每个 cue 的4条来源观察，分别篡入0、1、2、3、4条错误来源（两个 cue 同比例替换）。结果分别为12正确、12正确、12拒选、12错误、12错误。复现代码（在 experiments/ma 目录）：

```python
from test_episode import CASES, world
from episode import EpisodeMA
for k in range(5):
    out=[0,0,0]
    for case in CASES:
        for swap in (False,True):
            m=world(case,swap)
            z=EpisodeMA()
            for ref,(txt,prev,ss) in m.rows.items():
                if ref.endswith('-reply') and int(ref.split('-')[0])<k:
                    ss=tuple('hard-'+s[-1] for s in ss)
                z.observe(ref,txt,prev,ss)
            got=z.activate(case[0],limit=1)
            out[2 if not got else 0 if got[0][0]==('old-b' if swap else 'old-a') else 1]+=1
    print(k,out)
```

## 结论及限制

事件级证据能区别概念相同但身份不同的历史，然而错误来源会被重复强化，正确性并非结构本身能够保证。需要独立来源证据与可拒绝的事件归因，不能用 MA 自己的激活结果做标签。重复观察在实验中高度相关，不能把多数支持解释为统计独立的置信度。字面分词仍无语义泛化。来源删除后激活边失效，保留墓碑以及其他记录中旧来源 ID 用于幂等检查；不等于完整隐私删除机制。缺乏时间衰减、自然语言归因、独立情节通道和对照 v0.2/Codex 的全链路评估。下一步先用不含目标 ID 的明确事件描述研究来源归因，对照歧义、同词和无来源场景；区分可确认事实与猜测，不将推测自动写成持久证据。