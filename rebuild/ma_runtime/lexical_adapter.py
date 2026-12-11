"""Production adapter for the bounded, history-assisted lexical prototype.

Owner scope is supplied by the caller. No shared mutable personal dictionary.
The fixed source-window vocabulary is recomputed only when that window changes.
"""
import os
from functools import lru_cache
from pathlib import Path
from .lexical_adaptive_variable import VariablePrior
from .lexical_decoupled_competition import DecoupledCompetition

VERSION="lexical-85c56f9-v1"
STOP={"the","and","this","that","with","我们","这个","那个"}
MAX_TEXT=2048

@lru_cache(maxsize=1)
def prior():
    # The release supplies the pinned public THUOCL tables. Missing files
    # must not silently select a different prior under the same version.
    domain=Path(os.environ.get("SYNORA_MA_DOMAIN_DIR",str(Path(__file__).with_name("lexical_domain"))))
    return VariablePrior(domain)

def model(events):
    m=DecoupledCompetition(prior())
    # Use the same bounded raw-evidence buffer as the research model.
    # No predicted tokens are fed back as independent observations.
    for event in events[-64:]:
        m.history.append(event["text"][:MAX_TEXT])
    return m

def cues(m,text):
    # Preserve primary terms and meaningful standalone characters. Include
    # bounded constituent cues for multiword compounds (e.g. 喝牛奶).
    raw=text[:MAX_TEXT]
    primary=m.cut(raw)
    base,rest=features_from_primary(m,primary)
    return sorted(base+rest)

def features_from_primary(m,primary):
    """Same production feature selection, reusable without a second cut."""
    def valid(w):
        return w.isalnum() and w not in STOP and (len(w)>1 or m.meaningful(w))
    main=list(dict.fromkeys(w.lower() for w in primary if valid(w.lower())))
    extra=[]
    for w in primary:
        if len(w)<3 or not all("\u3400"<=c<="\u9fff" for c in w):continue
        # Compare proper dictionary decompositions, not arbitrary bigrams.
        paths=m.paths(w)
        for _,parts in paths:
            if len(parts)>1 and all(m.prior.count(v) for v in parts):
                # Use only a plausible decomposition with a meaningful
                # multi-character constituent, never every character.
                if any(len(v)>1 and valid(v.lower()) for v in parts):
                    extra.extend(v.lower() for v in parts if valid(v.lower()))
                break
    base=main[:32]
    rest=[v for v in dict.fromkeys(extra) if v not in base][:min(8,32-len(base))]
    return base,rest

def prepare(events,state,query):
    """Return per-text features and a versioned index reuse decision.

    Historical text remains authoritative. Cached cues are reusable only if
    the exact ordered owner window is unchanged; no cross-owner cache.
    """
    m=model(events)
    same=bool(state and state.get("tokenizer")==VERSION and
              state.get("rows")==events)
    if same:
        words=state.get("index",{}).get("words",[])
        same=len(words)==len(events)
    if same:
        mapping={e["text"]:ws for e,ws in zip(events,words)}
    else:
        mapping={}
        for e in events:
            t=e["text"]
            if t not in mapping:mapping[t]=cues(m,t)
    if isinstance(query,str) and query not in mapping:mapping[query]=cues(m,query)
    return mapping,VERSION

def enabled():
    return os.environ.get("SYNORA_MA_TOKENIZER","bigram")=="lexical"

def bridge_packet(packet, *, rows_key="rows"):
    """Supply exactly the shared MA cues to the stateless bridge.

    In offline multi-date batches, use evidence no later than the earliest
    query. The production path passes one query and its live owner window.
    """
    rows=packet[rows_key]
    days=[q["day"] for q in packet.get("queries",[]) if "day" in q]
    if rows_key=="events" and "day" in packet:days.append(packet["day"])
    evidence=[r for r in rows if not days or r["day"]<=min(days)]
    m=model(evidence)
    mapping={}
    texts=[r["text"] for r in rows]
    for q in packet.get("queries",[]):texts.extend((q["q"],q.get("context","")))
    texts.extend(packet.get("previous",[]))
    if "query" in packet:texts.append(packet["query"])
    for t in texts:
        if t not in mapping:mapping[t]=cues(m,t)
    return {**packet,"cues":list(mapping.items()),"tokenizer":VERSION}
