"""MA v0.2 quality experiment; isolated, no production or model access."""
import math
from collections import defaultdict
from ma import MA, cues


class QualityMA(MA):
    """Frequency-aware seeds and diffusion; evidence-gated diverse output."""
    def activate(self, owner, text, now, *, concepts=(), exclude=(), limit=3,
                 max_nodes=512, mode='quality'):
        if mode != 'quality':
            return super().activate(owner,text,now,concepts=concepts,exclude=exclude,
                                    limit=limit,max_nodes=max_nodes,mode=mode)
        if not 1 <= limit <= 20 or not 1 <= max_nodes <= 4096 or not math.isfinite(now):
            raise ValueError('activation options')
        n = self.db.execute('SELECT count(*) FROM episode WHERE owner=?',(owner,)).fetchone()[0]
        if not n: return []
        # Cache per-query document frequency and exact decayed edge ranking.
        df = {}; adj = {}
        def frequency(u):
            if u not in df:
                df[u] = self.db.execute("SELECT count(*) FROM edge WHERE owner=? AND src=? AND dst LIKE 'm:%'",(owner,u)).fetchone()[0]
            return df[u]
        def specificity(u):
            if not u.startswith('c:'): return 1.0
            return min(1.0, math.log((n+1)/(frequency(u)+1))/math.log(n+1))
        def links(u):
            if u not in adj:
                rows = self.db.execute('SELECT dst,w,stamp FROM edge WHERE owner=? AND src=?',(owner,u))
                # Full source adjacency scan: exact ranking, not a bounded I/O guarantee.
                weights = [(v,self.decay(w,now-t)) for v,w,t in rows]
                adj[u] = sorted(((v,w) for v,w in weights if w>=0.05),key=lambda p:(-p[1]*specificity(p[0]),p[0]))[:12]
            return adj[u]
        terms = set(cues(text)) | {str(x).strip().casefold() for x in concepts if str(x).strip()}
        # Common-only requests abstain; small graphs retain an exploratory path.
        seeds = ['c:'+t for t in terms if frequency('c:'+t)>0]
        seeds = [u for u in seeds if (frequency(u)<4 or frequency(u)/n<=.35) and links(u)]
        seeds = sorted(seeds,key=lambda u:(-specificity(u),u))[:min(8,max_nodes)]
        if not seeds: return []
        raw = {u:max(.05,specificity(u)) for u in seeds}
        total=sum(raw.values()); initial={u:w/total for u,w in raw.items()}
        graph={}; depth={u:0 for u in seeds}; queue=list(seeds)
        for u in queue:
            graph[u]=[]
            if depth[u]>=3: continue
            for v,w in links(u):
                # A concept hub may be a seed only when specific enough, never a bridge.
                if v.startswith('c:') and frequency(v)>=4 and frequency(v)/n>.35: continue
                if v not in depth:
                    if len(depth)>=max_nodes: continue
                    depth[v]=depth[u]+1; queue.append(v)
                graph[u].append((v,w*max(.05,specificity(v))))
        # Best evidence path, independent of normalized stationary mass.
        evidence={u:1.0 for u in seeds}; paths={u:[u] for u in seeds}
        for _ in range(3):
            prev=dict(evidence); prevpaths=dict(paths)
            for u,p in prev.items():
                for v,w in graph[u]:
                    if v in prevpaths[u]: continue
                    gain=p*.7*min(1.0,w)
                    if gain>evidence.get(v,0):
                        evidence[v]=gain; paths[v]=prevpaths[u]+[v]
        a=dict(initial)
        for _ in range(24):
            nxt=defaultdict(float,{u:.25*p for u,p in initial.items()})
            for u,m in a.items():
                ls=graph[u]; z=sum(w for _,w in ls)
                if z:
                    for v,w in ls: nxt[v]+=.75*m*w/z
                else:
                    for v,p in initial.items(): nxt[v]+=.75*m*p
            delta=sum(abs(nxt.get(u,0)-a.get(u,0)) for u in set(a)|set(nxt)); a=dict(nxt)
            if delta<1e-6: break
        candidates=[]; excluded=set(exclude)
        for u,mass in a.items():
            if not u.startswith('m:') or u[2:] in excluded or evidence.get(u,0)<.12: continue
            ref=u[2:]; factor=1.0
            for seed in seeds:
                r=self.db.execute('SELECT factor FROM correction WHERE owner=? AND cue=? AND ref=?',(owner,seed,ref)).fetchone()
                if r: factor*=r[0]
            if factor<=0: continue
            features={v for v,_ in links(u) if v.startswith('c:')}
            candidates.append(({'ref':ref,'score':mass*evidence[u]*min(factor,2),
                                'path':paths[u],'depth':len(paths[u])-1,'evidence':evidence[u]},features))
        # Greedy redundancy suppression (not a physiological lateral-inhibition model).
        out=[]; chosen=[]
        while candidates and len(out)<limit:
            def rank(pair):
                row,terms=pair
                similarity=max((len(terms&t)/max(1,len(terms|t)) for t in chosen),default=0)
                return row['score']*(1-.65*similarity)
            best=min(candidates,key=lambda p:(-rank(p),p[0]['ref']))
            candidates.remove(best); out.append(best[0]); chosen.append(best[1])
        return out
