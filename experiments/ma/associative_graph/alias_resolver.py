"""Registry-driven mention resolution on the existing research identity graph.
Exact aliases and explicit context only; no automatic identity creation.
"""
import unicodedata
from dataclasses import dataclass

def norm(s):return unicodedata.normalize("NFKC",s).casefold()
class AliasResolver:
    def __init__(self,bridge):
        self.b=bridge;self.db=bridge.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS identity_aliases(
          owner TEXT,world TEXT,entity TEXT,alias TEXT,
          PRIMARY KEY(owner,world,entity,alias),
          FOREIGN KEY(owner,world,entity) REFERENCES identity_entities(owner,world,id));
        CREATE INDEX IF NOT EXISTS identity_alias_lookup ON identity_aliases(owner,world,alias);
        """)
    def add(self,owner,world,entity,alias):
        a=norm(alias).strip()
        if not a or len(a)>80:raise ValueError("alias")
        if a in {"我","本人","他","她","它","他们","她们","我们","你"}:raise ValueError("reserved pronoun")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO identity_aliases VALUES(?,?,?,?)",(owner,world,entity,a))
    def resolve(self,owner,world,query,context=()):
        # Context contains previously resolved entity IDs from the same trusted scope.
        text=norm(query);context=set(context)
        registry={}
        for i,l in self.db.execute("SELECT id,label FROM identity_entities WHERE owner=? AND world=?",(owner,world)):
            if i!="authenticated_user":registry.setdefault(norm(l),set()).add(i)
        for i,l in self.db.execute("SELECT entity,alias FROM identity_aliases WHERE owner=? AND world=?",(owner,world)):
            registry.setdefault(l,set()).add(i)
        matches=[]
        for a,ids in registry.items():
            if not a:continue
            pos=text.find(a)
            while pos>=0:
                # Avoid matching a Latin alias inside a longer alphanumeric token.
                end=pos+len(a)
                if not ((a[0].isascii() and a[0].isalnum() and pos>0 and text[pos-1].isascii() and text[pos-1].isalnum()) or (a[-1].isascii() and a[-1].isalnum() and end<len(text) and text[end].isascii() and text[end].isalnum())):
                    matches.append((pos,end,ids))
                pos=text.find(a,pos+1)
        # Prefer the longest alias at overlapping positions, but not graph success.
        chosen=[]
        for a,z,ids in sorted(matches,key=lambda m:(-(m[1]-m[0]),m[0])):
            if not any(a<y and x<z for x,y,_ in chosen):chosen.append((a,z,ids))
        # Reserve first-person identity to explicit singular pronouns. Possessive
        # third-party mentions are not automatically the user's own memory.
        if world=="real" and self.db.execute("SELECT 1 FROM identity_entities WHERE owner=? AND world=? AND id='authenticated_user'",(owner,world)).fetchone():
            for a in ("本人","我"):
                if text.startswith(a) and not text.startswith(("我们","我的朋友","我朋友","我的同事","我同事","我的姐姐","我姐姐","我的哥哥","我哥哥","我的家人","我家人")):
                    if not any(x<len(a) and 0<y for x,y,_ in chosen):chosen.append((0,len(a),{"authenticated_user"}))
        if not chosen:
            if text.startswith(("他","她","它")) and not text.startswith(("他们","她们","它们")):
                ids={i for i in context if self.db.execute("SELECT 1 FROM identity_entities WHERE owner=? AND world=? AND id=?",(owner,world,i)).fetchone()}
                if len(ids)==1:return dict(state="resolved",entity=next(iter(ids)),masked=text[1:],candidates=sorted(ids))
                return dict(state="ambiguous_subject" if ids else "missing_subject",candidates=sorted(ids),masked=text)
            return dict(state="missing_subject",candidates=[],masked=text)
        resolved=[]
        for a,z,ids in chosen:
            narrowed=ids&context
            resolved.append((a,z,narrowed if len(narrowed)==1 else ids))
        all_ids=set().union(*(ids for _,_,ids in resolved))
        if len(all_ids)!=1 or any(len(ids)!=1 for _,_,ids in resolved):
            return dict(state="ambiguous_subject",candidates=sorted(all_ids),masked=text)
        masked=text
        for a,z,_ in sorted(resolved,reverse=True):masked=masked[:a]+masked[z:]
        return dict(state="resolved",entity=next(iter(all_ids)),candidates=sorted(all_ids),masked=masked)
