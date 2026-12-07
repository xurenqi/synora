"""T5 exploratory Chinese full-history benchmark; synthetic, no external data."""
import re
from collections import Counter, defaultdict
from math import log, log1p


def terms(text):
    chunks = re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+', text.lower())
    return {g for s in chunks for g in ([s[i:i+2] for i in range(len(s)-1)] if '\u3400' <= s[0] <= '\u9fff' else [s])}


# Each block has two old events, two recurring cues, two replies to them,
# and unrelated background. A/B only change which cue precedes which reply.
# Expected targets are old episodes, not the later training utterances.
CASES = [
    ('雨棚', '下雨时那个遮雨的地方', '眼镜', '风铃', '木勺',
     '去年在海边民宿买了一串风铃，夜里叮当响。', '外婆留下的木勺裂开了，我舍不得扔。'),
    ('电梯', '坐升降梯的时候', '车站', '橘猫', '纸船',
     '搬家那天楼下有只橘猫，一直跟着我。', '小时候折的纸船被水冲进了沟里。'),
    ('键盘', '电脑打字用的东西', '雨伞', '蓝莓', '陶杯',
     '第一次做蓝莓蛋糕，烤箱温度设错了。', '旅行时买的陶杯，杯底画着一座山。'),
    ('海风', '海边吹来的风', '路灯', '贝壳', '围巾',
     '那年捡到一枚贝壳，里面还有细沙。', '朋友织的围巾一直放在衣柜最上层。'),
    ('书桌', '写作业的桌子', '窗帘', '蜡烛', '竹笛',
     '停电那晚点了蜡烛，大家围坐聊天。', '学竹笛时第一次吹出完整的曲子。'),
    ('月亮', '夜空里的那轮银盘', '闹钟', '热茶', '相册',
     '考试结束后喝了一杯热茶，终于放松下来。', '整理旧相册时发现一张小学合影。'),
]


def world(case, swap, hard=False):
    q, paraphrase, other, a, b, old_a, old_b = case
    rows = {'old-a': old_a, 'old-b': old_b}
    edges = []
    for i, (pre, post) in enumerate(zip(('今天又看到', '刚才说起', '突然想聊聊', '还记得那个'), ('嗯，想起了', '说的是', '想到的是', '对，还有'))):
        for j, (cue, reply) in enumerate(((q,a),(other,b))):
            k=f'{i}-{j}'
            rows[k+'-cue']=pre+cue+'。'
            rows[k+'-reply']=post+reply+'。'
            edges.append((k+'-cue',f'{i}-{1-j if swap else j}-reply'))
    for i, text in enumerate(('今天吃了面条。','下午去了超市。','这周工作有点忙。','明天准备洗衣服。','最近天气不错。','我把手机充电了。')):
        rows[f'noise-{i}']=text
    # Direct lexical competitor: not a past event beyond the cue itself.
    rows['echo']=q+'。'
    rows['paraphrase-echo']=paraphrase+'。'
    if hard:
        rows["hard-a"] = a+"是今天购物网站的搜索词，我只是测试搜索框，并没有发生什么特别的事情。"
        rows["hard-b"] = b+"是今天购物网站的搜索词，我只是测试搜索框，并没有发生什么特别的事情。"
    return rows, edges


def scores(rows, edges, query, mode):
    q=terms(query); f={r:terms(t) for r,t in rows.items()}
    # T1-style directional evidence from linked observations only.
    count=defaultdict(Counter); total=Counter(); prior=Counter(); mass=0.
    for x,y in edges:
        if not f[y]: continue
        mass+=1
        for b in f[y]:prior[b]+=1/len(f[y])
        for a in f[x]:
            total[a]+=1
            for b in f[y]:count[a][b]+=1/len(f[y])
    pred=Counter()
    for a in q:
        n=total[a]
        for b,c in count.get(a,{}).items():
            if b in q:continue
            p=prior[b]/mass
            pred[b]+=max(0,log(((c+2*p)/(n+2))/p))*n/(n+2)/max(1,len(q))
    out=[]
    for r,t in f.items():
        direct=len(q&t)/max(1,len(q|t))
        indirect=sum(pred[b] for b in t)/max(1,len(t))
        if mode=='lexical':s=direct
        elif mode=='t1-style':s=max(direct,indirect)
        elif mode=='indirect-only':s=indirect
        elif mode=='novelty':s=indirect*(1-direct)
        elif mode=='information':s=max((pred[b] for b in t),default=0)*log1p(len(t-q-pred.keys()))
        else:raise ValueError(mode)
        if s>0:out.append((r,s))
    return sorted(out,key=lambda p:(-p[1],p[0]))


def evaluate(hard=False):
    out={}
    for mode in ('lexical','t1-style','indirect-only','novelty','information'):
        stats={k:Counter() for k in ('literal','paraphrase','null')}
        for case in CASES:
            for swap in (False,True):
                rows,edges=world(case,swap,hard)
                target='old-b' if swap else 'old-a'
                for kind,query in [('literal',case[0]),('paraphrase',case[1]),('null','冰川企鹅')]:
                    ranked=scores(rows,edges,query,mode)
                    s=stats[kind];s['n']+=1
                    if kind=='null':s['activated']+=bool(ranked);continue
                    ids=[r for r,_ in ranked]
                    s['top1']+=bool(ids and ids[0]==target)
                    s['top3']+=target in ids[:3]
                    s['reachable']+=target in ids
                    s['echo_first']+=bool(ids and ids[0] in ('echo','paraphrase-echo'))
                    s['abstain']+=not ids
        out[mode]={k:dict(v) for k,v in stats.items()}
    return out

if __name__=='__main__':
    import json
    print(json.dumps({"normal":evaluate(),"hard":evaluate(True)},ensure_ascii=False,indent=2))
