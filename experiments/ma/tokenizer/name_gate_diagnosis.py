"""Diagnostic only: explain whether the missed name reaches the lattice."""
import sys,json
import jieba
import jieba.posseg as pseg
from adaptive_variable import VariablePrior
from family_competition import FamilyCompetition
from local_uncertainty_expand import ExpandingLocalCompetition
from trained_compare import HERE
from unittest.mock import patch

def main():
    p=VariablePrior(sys.argv[1]);m=ExpandingLocalCompetition(p);full=FamilyCompetition(p)
    f=json.loads((HERE/"local_validation_fixture.json").read_text())
    for turn in range(4):
        for e in f["episodes"]:
            for obj in (m,full):obj.cut(e["turns"][turn],learn=True)
    for s in ["绫栩喜欢桃","绫栩今天需要喝水","绫栩匣用来保存印章","绫栩"]:
        words,offsets,spans=m.regions(s)
        ps,c,u,e,ma=m.lattice(s)
        fs,fc,fu,fe,fma=full.lattice(s)
        d,l,r=m.raw_evidence("绫栩")
        print("DIAG "+json.dumps(dict(text=s,prior=[dict(w=w,count=p.count(w),pos=pseg.dt.word_tag_tab.get(w,"")) for w in words],
             hmm=jieba.lcut(s,HMM=True),name_count=p.count("绫栩"),spans=[dict(text=s[offsets[a]:offsets[b]],history=u) for a,b,u in spans],
             local_history=u,local_paths=ps[:3],local_evidence=e.get("绫栩"),local_mass=ma.get("绫栩"),
             full_paths=fs[:3],full_evidence=fe.get("绫栩"),full_mass=fma.get("绫栩"),
             documents=d,left=l,right=r),ensure_ascii=False))
    # Isolate gating from scoring: force exactly the missed span through the
    # existing region lattice without changing vocabulary or thresholds.
    for s in ["绫栩","绫栩喜欢桃","绫栩今天需要喝水"]:
        paths,_,_,ev,ma=m._region_lattice(s)
        print("FORCED "+json.dumps(dict(text=s,paths=paths[:3],evidence=ev.get("绫栩"),mass=ma.get("绫栩")),ensure_ascii=False))
if __name__=="__main__":main()
