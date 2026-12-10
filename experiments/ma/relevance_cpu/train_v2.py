"""V2 synthetic experiment. New domain/phrase holdout; compare real R1 ranking."""
import argparse, hashlib, json, random, time
from pathlib import Path
import numpy as np
from train import features, metrics, calibrate
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.retrieval import signals
from rebuild.ma_runtime.ranker import rank, gate, PARAMETERS

DOMAINS=[
("家具","书柜 沙发 餐桌 衣柜 茶几 斗柜"),
("耳机","头戴耳机 入耳耳机 骨传导耳机 平头耳塞 颈挂耳机 开放式耳机"),
("厨具","炒锅 蒸锅 汤锅 电饭煲 砂锅 平底锅"),
("灯具","台灯 落地灯 壁灯 吊灯 吸顶灯 射灯"),
("鞋子","帆布鞋 运动鞋 皮鞋 马丁靴 凉鞋 乐福鞋"),
("咖啡器具","摩卡壶 滤杯 法压壶 手冲壶 磨豆机 咖啡机"),
("清洁工具","拖把 扫帚 吸尘器 洗地机 抹布 刷子"),
("收纳用品","收纳箱 文件夹 挂钩 置物架 抽屉盒 衣架"),
("摄影器材","三脚架 反光板 遮光罩 闪光灯 定焦镜头 变焦镜头"),
("乐器配件","节拍器 谱架 调音器 琴弦 拨片 琴包"),
("电脑配件","机械键盘 鼠标 显示器 散热器 固态硬盘 扩展坞"),
("旅行用品","行李箱 旅行包 颈枕 水壶 雨伞 眼罩"),
("园艺用品","花盆 铲子 喷壶 修枝剪 手套 育苗盘"),
("模型材料","石膏 树脂 木板 黏土 泡沫板 纸板"),
("纺织用品","毛巾 床单 被套 窗帘 地毯 桌布"),
("烘焙工具","打蛋器 量杯 擀面杖 烤盘 筛网 硅胶铲"),
("桌游","象棋 围棋 跳棋 五子棋 飞行棋 扑克牌"),
("办公设备","打印机 扫描仪 投影仪 碎纸机 装订机 标签机"),
("清洁用品","肥皂 洗衣液 洗手液 洗洁精 清洁喷雾 洗衣粉"),
("个人护理用品","牙刷 梳子 剃须刀 吹风机 指甲剪 镜子"),
("绘画材料","宣纸 画布 素描纸 水粉 颜料 墨汁"),
("运动装备","瑜伽垫 哑铃 跳绳 护腕 弹力带 握力器"),
("餐具","筷子 勺子 叉子 碗 碟子 餐刀"),
("通讯设备","手机 对讲机 固定电话 卫星电话 可视电话 无线电台")]
SPLITS={"train":range(14),"dev":range(14,18),"test":range(18,24)}
# Each tuple contains positive, negative wording for one relation.
LEX=[(("喜欢","不喜欢"),("偏爱","不待见"),("中意","不太中意"),("有好感","没有好感")),
     (("常用","不用"),("习惯用","不习惯用"),("经常使用","基本不用"),("惯用","从不用")),
     (("买过","没买过"),("购入过","未购入"),("入手过","未入手"),("购买过","没购买过"))]
def build(split,n,seed):
    rng=random.Random(seed);ids=list(SPLITS[split]);rows=[]
    for i in range(n):
        idx=rng.choice(ids);cat,items=DOMAINS[idx];a,b,c,d,e,f=rng.sample(items.split(),6)
        foreign=rng.choice(DOMAINS[rng.choice([j for j in ids if j!=idx])][1].split())
        who,other=rng.sample(["我","我姐","我弟","朋友","室友","同事"],2)
        rel=rng.randrange(3);neg=rng.randrange(2);old=rng.randrange(2)
        times=[["现在","如今","目前"],["以前","从前","过去"]]
        qt=rng.choice(times[old])
        opts=[0,1,2,3] if split=="train" else [1,2,3,0]
        def verb(r,n):return LEX[r][rng.choice(opts)][n]
        qv=verb(rel,neg)
        if split=="test":
            q=f"想起{cat}这件事，{who}{qt}{qv}的是哪一样来着？"
        elif split=="dev":
            q=f"还记得{who}{qt}{qv}的{cat}是哪一种吗？"
        else:
            q=rng.choice([f"{who}{qt}{qv}哪种{cat}？",f"哪种{cat}是{who}{qt}{qv}的？",f"{cat}里，{who}{qt}{qv}哪个？",f"说说{who}{qt}{qv}的{cat}。"])
        def stmt(s,r,n,p,obj):
            t=rng.choice(times[p]);v=verb(r,n)
            if v in ("有好感","没有好感"):v="对"+obj+v;obj=""
            if split=="test":return f"说起{obj}，{s}{t}{v}。" if obj else f"{s}{t}{v}。"
            if split=="dev":return f"记录一下：{s}{t}{v}{obj}。"
            return rng.choice([f"{s}{t}{v}{obj}。",f"{s}{t}{v}的是{obj}。",f"关于{obj}，{s}{t}{v}。"]) if obj else f"{s}{t}{v}。"
        choices=[(stmt(who,rel,neg,old,a),1,"answer"),(stmt(other,rel,neg,old,a),0,"subject"),(stmt(who,rel,1-neg,old,b),0,"polarity"),(stmt(who,rel,neg,1-old,c),0,"time"),(stmt(who,(rel+1)%3,neg,old,d),0,"relation"),(stmt(who,rel,neg,old,foreign),0,"category"),(f"{cat}有不少种类，包括{e}和{f}。",0,"topic")]
        # No hidden label-derived text features; independent distractors.
        if i%5==0:choices=choices[1:]
        rng.shuffle(choices);rows.append(dict(id=f"{split}-{i}",query=q,candidates=choices,domain=cat))
    return rows

def fit(pack,l2):
    x,y,g,_=pack;m=x.mean(0);s=np.maximum(x.std(0),.015)
    z=np.clip((x-m)/s,-4,4);w=np.zeros(z.shape[1]);b=0.
    delta=np.array([z[i]-z[j] for group in g for i in group if y[i] for j in group if not y[j]])
    wt=np.where(y,1.,.3)
    for _ in range(160):
        e=(1/(1+np.exp(-np.clip(z@w+b,-30,30)))-y)*wt
        re=1/(1+np.exp(np.clip(delta@w,-30,30)))
        w-=.07*(z.T@e/len(y)-.4*delta.T@re/len(delta)+l2*w);b-=.07*e.mean()
    return m,s,w,b

def apply(pack,p):
    m,s,w,b=p;return np.clip((pack[0]-m)/s,-4,4)@w+b

def r1_eval(rows,enc):
    params=json.loads(PARAMETERS.read_text());hits=[];rr=[];accepted=[];empty=[];wrong={}
    for r in rows:
        docs=[dict(id=str(i),text=c[0],parent="",day=1.) for i,c in enumerate(r["candidates"])]
        case=signals(docs,[dict(qid=r["id"],q=r["query"],day=2.,visible=[])],enc)[0]
        ranked=rank(case,params);_,ok=gate(case,ranked,params,"1to1")
        labels=[r["candidates"][int(c["id"])][1] for c in ranked]
        if any(c[1] for c in r["candidates"]):
            hits.append(int(bool(labels and labels[0])));rr.append(1/(labels.index(1)+1) if 1 in labels else 0.)
            accepted.append(int(bool(labels and labels[0] and ok)))
            if not labels or not labels[0]:
                k=r["candidates"][int(ranked[0]["id"])][2] if ranked else "missing";wrong[k]=wrong.get(k,0)+1
        else:empty.append(int(ok))
    return dict(answerable=len(hits),unanswerable=len(empty),top1=float(np.mean(hits)),mrr=float(np.mean(rr)),accepted_correct=float(np.mean(accepted)),no_answer_false_accept=float(np.mean(empty)),wrong_top1=wrong)

def main():
    p=argparse.ArgumentParser();p.add_argument("--cache",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    out=Path(a.out);out.mkdir(exist_ok=False,parents=True);t=time.monotonic()
    data={s:build(s,n,20261210+i*271) for i,(s,n) in enumerate(zip(SPLITS,[480,64,80]))}
    with (out/"data.jsonl").open("w") as f:
        for rows in data.values():
            for r in rows:f.write(json.dumps(r,ensure_ascii=False)+"\n")
    enc=BGESmallZhEmbedder(a.cache);packs={s:features(rows,enc) for s,rows in data.items()}
    dev=packs["dev"];models=[]
    for l2 in (.08,.4,1.6):
        p=fit(packs["train"],l2);sc=apply(dev,p);th=calibrate(sc,dev[1],dev[2]);m=metrics(sc,*dev[1:],th)
        models.append((m["mrr"],l2,p))
    _,l2,p=max(models,key=lambda x:x[0])
    report=dict(groups={s:len(r) for s,r in data.items()},pairs={s:len(v[1]) for s,v in packs.items()},l2=l2,metrics={})
    for kind in ("cosine","trained"):
        def score(v):return v[0][:,0] if kind=="cosine" else apply(v,p)
        th=calibrate(score(dev),dev[1],dev[2]);report["metrics"][kind]={s:metrics(score(v),*v[1:],th) for s,v in packs.items()}
    np.savez(out/"candidate.npz",mean=p[0],scale=p[1],weights=p[2],bias=p[3])
    report["data_sha256"]=hashlib.sha256((out/"data.jsonl").read_bytes()).hexdigest()
    report["metrics"]["R1"]={s:r1_eval(data[s],enc) for s in ("dev","test")}
    report["elapsed_seconds"]=round(time.monotonic()-t,3)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
