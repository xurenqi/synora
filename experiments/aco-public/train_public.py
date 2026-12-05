"""Reproduce the experimental public-context proxy pretraining.
Run with Synora's installed Python: python train_public.py --output ./aco-output
No API calls, database writes, or automatic activation. Research use only.
"""
import argparse, hashlib, json, re, urllib.request
from collections import Counter
from pathlib import Path
from rebuild import ace

URL = "https://raw.githubusercontent.com/chin-gyou/dialogue-utterance-rewriter/master/corpus.txt"
SHA = "1d66cd8aaa2ebf405b2fe44dd5c6706c03c60d79"
ALLOWED = re.compile(r"^[\u3400-\u9fff\u3000-\u303f\uff00-\uff65\x20-\x7e]+$")
HAN = re.compile(r"[\u3400-\u9fff]")
ROUTES = ["A","B","C"]
def normalize(s):
    return " ".join(s.casefold().split())
def valid(s):
    return 4 <= len(s) <= 1600 and bool(ALLOWED.fullmatch(s) and HAN.search(s))
class Shuffle:
    def __init__(self): self.seed=20261206
    def __call__(self, items):
        for i in range(len(items)-1,0,-1):
            self.seed=(self.seed*1664525+1013904223)&0xffffffff
            j=self.seed*(i+1)//4294967296
            items[i],items[j]=items[j],items[i]
        return items
A_TRAIN = """请计算一元二次方程的根并验算。
写一个冒泡排序程序，检查边界情况。
解释递归的终止条件。
把这段文字改写为正式的表达。
给出计划并检查是否有时间冲突。
计算复利并复核结果。
检查代码有没有内存泄漏。
从批评者角度反思自己的观点。
分析线性回归的假设条件。
介绍按键消抖原理。
写一封拒绝邀请的邮件。
解释条件概率并举例。
请给出故障排查步骤。
自行重新计算一遍，确保答案正确。
设计一个简单的电路。
求数列前十项的和。
检查自己的推导有没有遗漏。
请解释这段公式的每一步。""".splitlines()
B_TRAIN = """你还记得我之前说过的约定吗？
按照我们上次定下的方案继续。
找一下我以前保存的设置。
我说的那个项目不是这个。
结合我长期的偏好，重新设计。
先找回我们之前讨论的内容再回答。
你知道我上次选的是哪个版本吗？
还记得之前我说过不喜欢什么吗？
延续上个聊天里没有完成的任务。
用我之前提供的参数来计算。""".splitlines()
C_TRAIN = """程序分析完成后安排独立认知检查，重点质疑交流模型关于异常处理的结论。
技术翻译完成后需要另一模型独立对照原文，评估术语与约束的准确性。
解释递归之后，由认知模型独立构造反例检查终止性判断。
线性回归解释完成后由认知模型独立审核公式及假设条件。
给出概率解释后，请另一模型独立检查是否混淆条件概率和独立性。
产品需求草案完成后交给独立认知审查，找出隐含假设和相互冲突的需求。
协议对比完成后让认知模型独立检查技术假设是否成立。
完成按键消抖设计后由认知模型单独审查事件顺序和边界竞争。
计算完复利后，让第二个模型不看你的计算过程独立求值，比较差异。
网络排查建议先生成，再请第二个模型独立评审是否存在错误归因。
字符串函数写好后交给另一模型独立构造测试用例，发现错误再修复。
先给出优先级分析，请第二模型独立排序，比较差异并解释修订依据。
迁移方案先出草案，再让另一模型审查可能遗漏的破坏性影响，按审查结论修订。
预算初算完成后，另一模型根据原始明细独立复算，结果不一致再重新计算。
接口方案生成后需要第二个模型从调用者立场独立审查错误处理。
先给出复杂度分析，请另一模型独立推导，再处理两份结论之间的冲突。
先改写，再让第二模型把改写与原文独立对照，若存在含义变化就修订。
生成学习计划后让独立认知模型评估计划中的相互冲突假设。
先分配任务，另一模型独立审查资源冲突与关键遗漏后再确定最终方案。
先生成结尾，再由第二个模型独立评价人物动机和叙事一致性。
交接邮件先写草稿，再由认知模型独立审阅可能被误解的责任划分。
先形成故障诊断候选，再让认知模型独立质疑每个诊断依据。
给出解释后请独立认知环节检查所举例子是否真正成立。
先解释电机控制原理，再请另一模型独立核查可能误导读者的技术结论。
先写拒绝邀请的消息，再交给独立认知模型判断是否有冒犯或语义误解。
求方程的根后请认知模型独立重算，不依赖交流模型的推导。
快速排序实现先由交流模型写出，再交给另一模型独立检查正确性和最坏情况。
解释过拟合后，安排认知模型独立判断这个比喻是否造成概念错误。
先形成实验评价，再让认知模型独立评价同一实验，并核对两份评价冲突。
选型建议先形成，再让认知模型独立挑战工作负载假设并反馈。
先生成备份建议，再由另一模型以失败场景为依据独立评审恢复能力。
推导串联公式之后请第二模型独立完成推导，出现差异时再修正。
状态机示例完成后请独立认知审查者检查不可达状态和遗漏转换。
先给论证分析，再请另一模型独立评价，避免第一份结论影响第二份。
旅行计划先由交流模型生成，再让独立认知环节找出相互冲突的行程假设。""".splitlines()
A_TEST = """数学题：求一加二的结果。
编写一个实现二分查找的函数。
自行检查答案是否正确。
请你再验算一次这道方程。
解释单片机中断原理。
你好，晚上好。
分析代码中的并发问题。
自己核对计算结果后回答。""".splitlines()
B_TEST = """你还记得我以前的想法吗？
按昨天确定的目标做。
把之前讨论过的方案找出来。
我之前用的是什么配置？
按照我以前的习惯帮我安排。
接着我们上一个项目继续。""".splitlines()
C_TEST = """先对比管理方式，再让认知模型独立挑战选择依据。
压缩后请另一模型对照原文独立检查关键事实是否丢失。
活动安排完成后让另一模型独立寻找潜在冲突，并按反馈修正。
先算数列求和，再由第二模型直接从原题独立求解，两种答案不一致则复核。
索引分析完成后由独立认知环节复查工作负载和查询前提。
消息去重机制草案提交给独立认知环节，重点挑战并发假设。
先生成排序伪代码，第二模型独立找反例并决定是否需要修改。
邮件修订后由另一个模型独立评估语义是否被改变。
面积计算后让另一模型独立换算，比较两个结果再答复。""".splitlines()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus",type=Path,help="Existing original corpus.txt, checked against the source blob")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.corpus:
        raw=args.corpus.read_bytes()
    else:
        with urllib.request.urlopen(URL,timeout=60) as response:
            raw=response.read(16*1024*1024+1)
    if len(raw)>16*1024*1024:
        raise ValueError("source size limit")
    blob=hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
    if blob!=SHA:
        raise ValueError("source blob changed")
    # The source uses repeated tabs as field separators.
    pairs=[]; counts=Counter(); rejected=0
    for line in re.split(r"\r?\n",raw.decode("utf-8")):
        if not line.strip(): continue
        p=re.split(r"\t+",line)
        if len(p)!=4:
            rejected+=1; continue
        b,a=normalize(p[2]),normalize(p[3])
        if not valid(a) or not valid(b) or a==b:
            rejected+=1; continue
        pairs.append((a,b)); counts.update((a,b))
    unique=[p for p in pairs if all(counts[s]==1 for s in p)]
    rng=Shuffle(); rng(unique)
    cut=len(unique)*4//5
    def flatten(rows):
        return [(s,k) for a,b in rows for s,k in ((a,"A"),(b,"B"))]
    pt,pv=flatten(unique[:cut]),flatten(unique[cut:])
    used={s for p in unique for s in p}
    def authored(groups):
        result=[]
        for k,group in zip(ROUTES,groups):
            for s in group:
                s=normalize(s)
                if s not in used:
                    result.append((s,k)); used.add(s)
        return result
    et=authored((A_TRAIN,B_TRAIN,C_TRAIN))
    ev=authored((A_TEST,B_TEST,C_TEST))
    train=pt+et; test=pv+ev
    if len(train)<10000 or {s for s,k in train}&{s for s,k in test}:
        raise ValueError("insufficient distinct samples or split leakage")
    data=[(ace.features(s),k) for s,k in train]
    for s,k in et:
        data.extend([(ace.features(s),k)]*(23 if k=="C" else 7))
    rng(data)
    weights=ace.fit(data,ROUTES,epochs=8)
    def evaluate(rows):
        m=[[0]*3 for _ in ROUTES]
        for s,y in rows:
            p=ace.scores(weights,ace.features(s))
            m[ROUTES.index(y)][ROUTES.index(max(p,key=p.get))]+=1
        return {"count":len(rows),"agreement":sum(m[i][i] for i in range(3))/len(rows),"confusion":m}
    report={"source_blob":blob,"raw_pairs":len(pairs)+rejected,"unique_pairs":len(unique),
            "distinct_training_count":len(train),"public_training_count":len(pt),
            "authored_training_counts":dict(Counter(k for s,k in et)),
            "public_proxy_test":evaluate(pv),"authored_route_test":evaluate(ev),
            "combined_test":evaluate(test),"epochs":8,"updates":len(data)*8,
            "seed_weighting":{"A":8,"B":8,"C":24},
            "limitations":["Public A/B labels are context-dependence proxies, not proven route labels.",
                           "C is a small authored set; repetition is weighting, not additional data.",
                           "Research corpus; do not redistribute original data. No activation."]}
    policy={"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,"dimension":ace.DIM,
            "routes":{k:{"revision":0,"steps":ace.ROUTES[k]["steps"]} for k in ROUTES},
            "parameters":weights,"metrics":{"samples":len(train),"holdout":len(test),
                                          "agreement":report["combined_test"]["agreement"]}}
    args.output.mkdir(parents=True,exist_ok=True)
    for name,value in (("ACO_Public_Policy.json",policy),("evaluation.json",report)):
        # Do not overwrite a previously saved experiment.
        with (args.output/name).open("x",encoding="utf-8") as f:
            json.dump(value,f,ensure_ascii=False,allow_nan=False)
    print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":
    main()
