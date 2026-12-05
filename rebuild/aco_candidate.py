"""Offline ABC candidate training. All examples are synthetic, not private chats.
The holdout is a diagnostic set, not proof of generalization or deployment approval.
"""
import argparse
import json
import random
import statistics
import time
from collections import Counter
from pathlib import Path
from . import ace,aco_semantic

DATA={
  "train": {
    "A": [
      "你好，今天过得怎么样？",
      "早上好",
      "我忘了吃饭",
      "我现在在看动漫",
      "给我讲个笑话",
      "这段文字帮我润色一下",
      "把你好翻译成日语",
      "解释一下什么是电容",
      "1加1等于多少",
      "我想学C++",
      "给我一个简单的例子",
      "你有什么想法",
      "这句话是什么意思",
      "刚才这句帮我改短一点",
      "谢谢你的帮助",
      "写一个虚构的故事",
      "我有点困了",
      "帮我把这句话换一种说法",
      "我觉得这个很好看",
      "比较一下指针和引用",
      "把这三个数字相加",
      "请直接解释这个概念",
      "你喜欢哪种风格",
      "晚安"
    ],
    "B": [
      "我最开始跟你说了什么",
      "以前有没有提过我喜欢什么",
      "我们上周聊过什么",
      "查一下之前的聊天记录",
      "我第二次提到那部动漫时说了什么",
      "现在几点了",
      "今天是几号",
      "东京现在几点",
      "帮我找回以前那句话",
      "我之前定过什么目标",
      "我忘了很久以前说过的事",
      "找一下最早那条消息",
      "我上一次说这个词是什么时候",
      "查找去年保存的记录",
      "我之前提到过什么游戏",
      "告诉我当前服务器时间",
      "现在是什么日期",
      "帮我找第21轮的对话",
      "回忆一下最早约定的内容",
      "我想找以前某条原话",
      "之前那次开发结果是什么",
      "现在的实时数据是多少",
      "我以前是否说过这件事",
      "请检索历史中的相关记录"
    ],
    "C": [
      "请让另一个模型独立核对你的回答",
      "先给出方案，再由第二个模型复核",
      "我希望你回答后做一次独立审查",
      "初答完成后请另一位评审检查",
      "请把你的结论交给独立评审",
      "先生成结果，再进行独立判决",
      "请另一位模型评价初步答案",
      "你的答案需要独立的第二意见",
      "请对初稿进行独立模型复核",
      "先回答，再请独立模型指出错误",
      "希望第二个模型审核初答是否可靠",
      "让另一个模型评估这份回答",
      "请独立评审我的方案，不沿用初答结论",
      "先给初步判断，后做交叉验证",
      "让另一个模型做最终判决",
      "初次生成后安排独立复核",
      "这个结论请交给另一个模型验证",
      "我想要一次与初答分离的复审",
      "先分析问题，再由独立评审判断初答",
      "请在回答后让第二位模型挑错",
      "为避免偏差，请独立检查初答",
      "请让另一个模型判定初次回答是否合格",
      "给出建议后再由独立评审评价",
      "先完成回答，最后由第二位模型审阅"
    ]
  },
  "holdout": {
    "A": [
      "午饭还没吃",
      "我忘记关灯了",
      "帮我写个简短的问候",
      "用通俗的话说明什么叫缓存",
      "请计算七乘八",
      "再算一遍这道简单题",
      "这句英文怎么理解",
      "我今天心情不错"
    ],
    "B": [
      "我们刚认识的时候我讲了哪句话",
      "翻翻从前的聊天，找到第二次谈视频的地方",
      "我还说过自己玩什么吗",
      "此刻北京时间是多少",
      "能查到某次历史中的原句吗",
      "今天星期几",
      "我没记住上个月的约定",
      "最早的聊天里有没有出现过这个词"
    ],
    "C": [
      "给我答案之后，再找独立的审阅者判断",
      "我想对你的初步结论获得另一位模型的意见",
      "先自行作答，然后请其他模型挑出漏洞",
      "最终答复前让一个独立评审给意见",
      "这次需要模型间的交叉检查而非单纯自检",
      "请把你写出的答案交由不同模型审核",
      "先提出判断，让另一模型检查它有没有问题",
      "这项判断要有独立于首次生成的复核"
    ]
  }
}
LABELS=("A","B","C")

def split(name):
    rows=[(text,route) for route in LABELS for text in DATA[name][route]]
    random.Random(20261206).shuffle(rows)
    return rows

def evaluate(weights,rows,extract):
    matrix={k:{j:0 for j in LABELS} for k in LABELS}
    times=[]
    for text,label in rows:
        start=time.perf_counter()
        p=ace.scores(weights,extract(text))
        times.append((time.perf_counter()-start)*1000)
        selected=max(sorted(p),key=p.get)
        matrix[label][selected]+=1
    recalls={k:matrix[k][k]/sum(matrix[k].values()) for k in LABELS}
    return {"count":len(rows),"accuracy":sum(matrix[k][k] for k in LABELS)/len(rows),
            "macro_recall":sum(recalls.values())/len(LABELS),"recall":recalls,
            "confusion":matrix,"median_inference_ms":statistics.median(times)}

def run(output):
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    train,holdout=split("train"),split("holdout")
    report={}
    for name,extract,dim in (("hash",ace.features,ace.DIM),("minirbt",aco_semantic.features,aco_semantic.DIM)):
        rows=[(extract(text),label) for text,label in train]
        weights=ace.fit(rows,LABELS,epochs=40,dimension=dim)
        report[name]=evaluate(weights,holdout,extract)
        if name=="minirbt":
            package={"schema":"synora.aco.policy.v1","feature_id":aco_semantic.FEATURE_ID,
                     "dimension":dim,"routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()},
                     "parameters":weights,"metrics":{"samples":len(train),"holdout":len(holdout),
                     "agreement":report[name]["accuracy"]}}
    # No automatic adoption and no modification of any live database.
    output.mkdir(parents=True)
    (output/"policy.json").write_text(json.dumps(package,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("output")
    print(json.dumps(run(p.parse_args().output),ensure_ascii=False,indent=2))
