"""Isolated MA experiment. No production database or model access."""
import itertools
import math
import re
import sqlite3
from collections import defaultdict


def cues(text):
    words = re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', text.casefold())
    return tuple(sorted({g for w in words for g in
        ([w[i:i+2] for i in range(len(w)-1)] if '\u3400' <= w[0] <= '\u9fff' else [w])
        if len(g) >= 2 and g not in {'the','and','this','that','with','我们','这个','那个'}}))[:32]


class MA:
    def __init__(self, path=':memory:', half_life=30*86400):
        if not math.isfinite(half_life) or half_life <= 0:
            raise ValueError('half_life')
        self.half_life = half_life
        self.db = sqlite3.connect(path)
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS episode(owner TEXT, ref TEXT, stamp REAL,
              PRIMARY KEY(owner,ref));
          CREATE TABLE IF NOT EXISTS edge(owner TEXT, src TEXT, dst TEXT, w REAL, stamp REAL,
              PRIMARY KEY(owner,src,dst));
          CREATE INDEX IF NOT EXISTS edge_rank ON edge(owner,src,w DESC,dst);
          CREATE TABLE IF NOT EXISTS correction(owner TEXT, cue TEXT, ref TEXT, factor REAL,
              PRIMARY KEY(owner,cue,ref));
        ''')

    def decay(self, w, age):
        return w * 2 ** (-max(0, age)/self.half_life)

    def observe(self, owner, ref, text, now, concepts=()):
        """Only call for genuine completed source events; duplicate replay is a no-op."""
        if not owner or not ref or not math.isfinite(now):
            raise ValueError('source')
        terms = sorted(set(cues(text)) | {str(x).strip().casefold() for x in concepts if str(x).strip()})[:32]
        nodes = ['c:'+x for x in terms] + ['m:'+ref]
        with self.db:
            if not self.db.execute('INSERT OR IGNORE INTO episode VALUES(?,?,?)', (owner,ref,now)).rowcount:
                return False
            for a,b in itertools.combinations(nodes,2):
                for src,dst in ((a,b),(b,a)):
                    old = self.db.execute('SELECT w,stamp FROM edge WHERE owner=? AND src=? AND dst=?', (owner,src,dst)).fetchone()
                    stamp = max(now,old[1]) if old else now
                    w = self.decay(old[0],stamp-old[1]) if old else 0
                    w += self.decay(1,stamp-now)
                    self.db.execute('INSERT OR REPLACE INTO edge VALUES(?,?,?,?,?)',(owner,src,dst,min(w,64),stamp))
        return True

    def neighbors(self, owner, src, now, fanout=12):
        rows = self.db.execute('SELECT dst,w,stamp FROM edge WHERE owner=? AND src=? ORDER BY w DESC,dst LIMIT ?', (owner,src,fanout*4))
        return sorted(((d,self.decay(w,now-t)) for d,w,t in rows),key=lambda x:(-x[1],x[0]))[:fanout]

    def correct(self, owner, cue, ref, accepted):
        """Explicit feedback only; never called by activation itself."""
        if not self.db.execute('SELECT 1 FROM episode WHERE owner=? AND ref=?',(owner,ref)).fetchone():
            raise ValueError('unknown episode')
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO correction VALUES(?,?,?,?)',(owner,'c:'+cue.casefold(),ref,1.5 if accepted else 0.0))

    def activate(self, owner, text, now, *, concepts=(), exclude=(), mode='ma', limit=3, max_nodes=512):
        """Read-only ranking; returned references are candidates, not facts or attention state."""
        if mode not in ('ma','direct','ripple') or not 1 <= max_nodes <= 4096 or not 1 <= limit <= 20 or not math.isfinite(now):
            raise ValueError('activation options')
        terms = sorted(set(cues(text)) | {str(x).strip().casefold() for x in concepts if str(x).strip()})[:8]
        seeds = ['c:'+w for w in terms if self.neighbors(owner,'c:'+w,now)]
        seeds = seeds[:max_nodes]
        if not seeds:
            return []
        # Build a bounded local graph, with genuine edges only.
        graph = {}; depth = {s:0 for s in seeds}; queue = list(seeds); parent = {}
        for u in queue:
            if depth[u] >= (1 if mode=='direct' else 3):
                continue
            links = self.neighbors(owner,u,now)
            graph[u] = []
            for v,w in links:
                if w < 0.01: continue
                if v not in depth:
                    if len(depth)>=max_nodes: continue
                    depth[v]=depth[u]+1; parent[v]=u; queue.append(v)
                graph[u].append((v,w))
        s = {u:1/len(seeds) for u in seeds}
        a = dict(s)
        if mode=='ma':
            # Personalized PageRank with restart, normalized transitions and dangling mass.
            lam=.75
            for _ in range(24):
                nxt=defaultdict(float,{u:(1-lam)*v for u,v in s.items()})
                for u,mass in a.items():
                    links=graph.get(u,[]); total=sum(w for _,w in links)
                    if total:
                        for v,w in links: nxt[v]+=lam*mass*w/total
                    else:
                        for v,p in s.items(): nxt[v]+=lam*mass*p
                delta=sum(abs(nxt.get(u,0)-a.get(u,0)) for u in set(nxt)|set(a))
                a=dict(nxt)
                if delta<1e-6: break
        else:
            # Simplified DSH-inspired max-path baseline (not its exact implementation).
            for r in range(1,2 if mode=='direct' else 4):
                for u in queue:
                    if depth[u]!=r-1: continue
                    for v,w in graph.get(u,[]):
                        if depth[v]==r: a[v]=max(a.get(v,0),a.get(u,0)*[1,.55,.30,.16][r]*min(1,.45+w/4))
        out=[]; excluded=set(exclude)
        for u,score in a.items():
            if not u.startswith('m:') or u[2:] in excluded or score<=0: continue
            ref=u[2:]; factor=1.0
            for seed in seeds:
                row=self.db.execute('SELECT factor FROM correction WHERE owner=? AND cue=? AND ref=?',(owner,seed,ref)).fetchone()
                if row: factor=min(factor,row[0]) if row[0]==0 else factor*row[0]
            if factor==0: continue
            path=[u]
            while path[-1] in parent: path.append(parent[path[-1]])
            out.append({'ref':ref,'score':score*min(factor,2),'path':list(reversed(path)),'depth':depth[u]})
        return sorted(out,key=lambda x:(-x['score'],x['ref']))[:limit]
