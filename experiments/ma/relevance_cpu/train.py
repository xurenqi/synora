"""Original synthetic relevance pilot; no production data or model APIs."""
import argparse, json, random, time, hashlib
from pathlib import Path
import numpy as np

DOMAINS=[
("水果","橘子 苹果 香蕉 梨 葡萄 桃"),
("饮品","绿茶 牛奶 咖啡 豆浆 柠檬茶 乌龙茶"),
("乐器","钢琴 小提琴 吉他 长笛 古筝 口琴"),
("交通工具","自行车 地铁 公交车 火车 电动车 飞机"),
("运动","游泳 跑步 羽毛球 网球 攀岩 篮球"),
("颜色","紫色 蓝色 橙色 绿色 粉色 白色"),
("动物","猫 狗 兔子 仓鼠 鹦鹉 金鱼"),
("花卉","玫瑰 茉莉 菊花 郁金香 百合 牡丹"),
("甜点","蛋糕 布丁 饼干 曲奇 泡芙 冰淇淋"),
("游戏类型","解谜游戏 音乐游戏 模拟经营 策略游戏 格斗游戏 冒险游戏"),
("服装","卫衣 衬衫 风衣 毛衣 夹克 马甲"),
("文具","钢笔 铅笔 圆珠笔 橡皮 记号笔 毛笔"),
("蔬菜","菠菜 芹菜 生菜 白菜 莴笋 苋菜"),
("书籍类型","科幻小说 侦探小说 散文 诗歌 历史小说 童话"),
("面食","馒头 面条 饺子 包子 烧饼 馄饨"),
("音乐类型","爵士乐 古典音乐 摇滚乐 民谣 电子音乐 蓝调"),
("树木","银杏 松树 柳树 枫树 柏树 榕树"),
("季节","春天 夏天 秋天 冬天 初秋 深冬"),
("海产品","海虾 螃蟹 扇贝 鳕鱼 鱿鱼 牡蛎"),
("绘画工具","水彩笔 油画棒 彩铅 马克笔 排刷 炭笔")]
SPLITS={"train":range(0,12),"dev":range(12,16),"test":range(16,20)}
def generate(split,n,seed):
    rng=random.Random(seed)
    ids=list(SPLITS[split]); out=[]
    for i in range(n):
        k=ids[i%len(ids)]
        cat,items=DOMAINS[k]; a,b,c,d,e,f=rng.sample(items.split(),6)
        outsider=rng.choice(DOMAINS[rng.choice([j for j in ids if j!=k])][1].split())
        subj,other=rng.choice([("我","朋友"),("朋友","我"),("我","我姐"),("我姐","我")])
        negative=(i//len(ids))%2==1; past=(i//(2*len(ids)))%2==1
        rel="不喜欢" if negative else "喜欢"; anti="喜欢" if negative else "不喜欢"
        when="以前" if past else "现在"; opposite="现在" if past else "以前"
        if split=="train":
            q=rng.choice([f"{subj}{when}{rel}哪种{cat}？",f"哪种{cat}是{subj}{when}{rel}的？"])
            def statement(who,t,neg,obj):
                r="不喜欢" if neg else "喜欢"
                return rng.choice([f"{who}{t}{r}{obj}。",f"{obj}是{who}{t}{r}的。"])
        elif split=="dev":
            q=f"还记得{subj}{when}对哪种{cat}{'没好感' if negative else '有好感'}吗？"
            def statement(who,t,neg,obj):
                return f"{who}{t}对{obj}{'没什么好感' if neg else '挺有好感'}。"
        else:
            q=f"说到{cat}，{subj}{when}{'不太中意' if negative else '比较中意'}哪一个来着？"
            def statement(who,t,neg,obj):
                return f"{who}{t}{'不太待见' if neg else '最中意'}{obj}。"
        candidates=[(statement(subj,when,negative,a),1,"answer"),
          (statement(other,when,negative,a),0,"subject"),
          (statement(subj,when,not negative,b),0,"polarity"),
          (statement(subj,opposite,negative,c),0,"time"),
          (f"{subj}昨天见过{d}。",0,"relation"),
          (statement(subj,when,negative,outsider),0,"category"),
          (f"{cat}有很多种，比如{e}和{f}。",0,"topic")]
        # Some questions have no sufficient answer. Do not invent a positive.
        if i%5==0:candidates=candidates[1:]
        rng.shuffle(candidates)
        out.append({"id":f"{split}-{i}","query":q,"candidates":candidates,"domain":cat})
    return out

def features(rows,encoder):
    qs=list(dict.fromkeys(r["query"] for r in rows))
    docs=list(dict.fromkeys(c[0] for r in rows for c in r["candidates"]))
    q=dict(zip(qs,encoder.encode(qs,is_query=True,batch_size=16)))
    d=dict(zip(docs,encoder.encode(docs,batch_size=16)))
    x=[]; y=[]; groups=[]; kinds=[]
    for r in rows:
        a=q[r["query"]]; start=len(x)
        for txt,label,kind in r["candidates"]:
            b=d[txt]
            x.append(np.r_[float(a@b),a*b,np.abs(a-b)])
            y.append(label); kinds.append(kind)
        groups.append(np.arange(start,len(x)))
    return np.asarray(x,dtype=np.float32),np.asarray(y),groups,kinds

def metrics(scores,y,groups,kinds,threshold):
    hit=[];rr=[];wrong={};empty=[];covered=[]
    for g in groups:
        order=g[np.argsort(-scores[g],kind="stable")]
        top=order[0]; has=bool(y[g].sum())
        if has:
            hit.append(int(y[top]));rr.append(1/(1+int(np.flatnonzero(y[order])[0])))
            covered.append(int(y[top] and scores[top]>=threshold))
            if not y[top]:wrong[kinds[top]]=wrong.get(kinds[top],0)+1
        else:empty.append(int(scores[top]>=threshold))
    return dict(answerable=len(hit),unanswerable=len(empty),top1=float(np.mean(hit)),
        mrr=float(np.mean(rr)),accepted_correct=float(np.mean(covered)),
        no_answer_false_accept=float(np.mean(empty)),wrong_top1=wrong,threshold=float(threshold))

def calibrate(scores,y,groups):
    # Dev only. Equal importance to correct accepted answers and abstention.
    top=np.array([g[np.argmax(scores[g])] for g in groups])
    has=np.array([bool(y[g].sum()) for g in groups])
    thresholds=np.r_[np.min(scores)-1,np.unique(scores[top]),np.max(scores)+1]
    def objective(t):
        return .5*(np.mean((scores[top[has]]>=t)&(y[top[has]]==1))+np.mean(scores[top[~has]]<t))
    return max(thresholds,key=objective)

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--cache",required=True)
    p.add_argument("--train",type=int,default=96);p.add_argument("--dev",type=int,default=32);p.add_argument("--test",type=int,default=48)
    a=p.parse_args();assert 24<=a.train<=1200 and 16<=a.dev<=200 and 20<=a.test<=300
    out=Path(a.out);out.mkdir(parents=True,exist_ok=False);t=time.monotonic()
    from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
    data={s:generate(s,n,719+i*101) for i,(s,n) in enumerate(zip(SPLITS,(a.train,a.dev,a.test)))}
    assert not set(r["domain"] for r in data["train"])&set(r["domain"] for r in data["test"])
    with (out/"data.jsonl").open("w") as f:
        for rows in data.values():
            for r in rows:f.write(json.dumps(r,ensure_ascii=False)+"\n")
    enc=BGESmallZhEmbedder(a.cache)
    packs={s:features(rows,enc) for s,rows in data.items()}
    x,y,g,k=packs["train"]; mean=x.mean(0);scale=np.maximum(x.std(0),.003)
    z=np.clip((x-mean)/scale,-5,5);w=np.zeros(x.shape[1],np.float64);bias=0.
    pairs=[z[i]-z[j] for group in g for i in group if y[i] for j in group if not y[j]]
    delta=np.asarray(pairs); wt=np.where(y,1.,.22)
    for step in range(160):
        pred=z@w+bias; prob=1/(1+np.exp(-np.clip(pred,-30,30)))
        err=(prob-y)*wt
        rankerr=1/(1+np.exp(np.clip(delta@w,-30,30)))
        grad=z.T@err/len(y)-.5*(delta.T@rankerr)/len(delta)+.08*w
        w-=.08*grad;bias-=.08*float(err.mean())
    def score(pack,kind):
        v=pack[0]
        return v[:,0] if kind=="cosine" else np.clip((v-mean)/scale,-5,5)@w+bias
    report={"synthetic_only":True,"groups":{s:len(r) for s,r in data.items()},
            "pairs":{s:len(v[1]) for s,v in packs.items()},"training_preferences":len(delta),
            "data_sha256":hashlib.sha256((out/"data.jsonl").read_bytes()).hexdigest(),"metrics":{}}
    for kind in ("cosine","trained"):
        dev=packs["dev"];threshold=calibrate(score(dev,kind),dev[1],dev[2])
        report["metrics"][kind]={s:metrics(score(pack,kind),*pack[1:],threshold) for s,pack in packs.items()}
    np.savez(out/"candidate.npz",mean=mean,scale=scale,weights=w,bias=bias)
    report["elapsed_seconds"]=round(time.monotonic()-t,3)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
