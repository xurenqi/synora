"""Small authored Chinese, open-archive test. Run with Python 3, no model calls."""
import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ma import cues
from quality import QualityMA


# Each inner tuple is an observed conversation in temporal order. The learner
# sees only the source text, opaque refs, and predecessor within a conversation.
STORIES = (
    (("r54", "梅雨天从天桥下来，闻到一阵桂花香。"),
     ("r19", "我绕去街角买了根薄荷雪糕。"),
     ("r72", "包装纸展开，里面夹着两张露天电影的入场券。")),
    (("r81", "弄堂里有人吹了段走调的口哨。"),
     ("r03", "姥爷听见就往热水瓶里摸，居然掏出了丢了三天的钥匙。"),
     ("r46", "我给瓶塞贴了张纸条，上面画了一个锁眼。")),
    (("r24", "雨下大了，车来了两趟才有人肯收伞。"),
     ("r96", "有人把一把白色雨伞忘在末班公交车上了。")),
    (("r60", "照相机摔过以后，每张照片右边都有一道紫线。"),),
    (("r09", "裁缝店送回来的外套一抖就响，师傅把钥匙缝进了内衬。"),),
    (("r32", "柜门的钥匙拧断了，只好从后面拆开。"),),
    (("r11", "表妹把钥匙挂在猫脖子上，小家伙一走路就叮当响。"),),
    (("r58", "练琴到一半，我跑下楼给忘带钥匙的房东开门。"),),
    (("r22", "钥匙坯送错了颜色，配锁摊的老板还是收下了。"),),
    (("r90", "借了邻居的扳手，顺道把车库钥匙还给他。"),),
    (("r45", "画室的钥匙放在门口那只蓝色陶碗里。"),),
    (("r67", "钥匙掉进了排水沟，幸好沟里一滴水也没有。"),),
    (("r13", "清早听到小贩叫卖，楼上的鹦鹉也跟着喊。"),
     ("r76", "最离谱的是那只鸟把一斤八块喊成了八斤一块。")),
    (("r87", "昨晚沿河散步，水面上漂着个蓝气球。"),
     ("r36", "换个话题，明天开会要带的文件我已经装进袋里了。")),
    (("r49", "台灯的开关坏了，碰到桌子它自己就亮。"),),
)

# One nominated episodic detail per positive probe. Other associations may be
# reasonable. Reusing a target and ordering two topic-switch probes is intentional.
CASES = (
    ("single-private", "隔壁又传来走调的口哨声。", "r03"),
    ("second-successor", "天桥下飘着桂花香，连自行车都骑慢了。", "r72"),
    ("first-successor", "薄荷雪糕冻得手指发麻。", "r72"),
    ("paraphrase-bus", "尾班巴士的失物里多了把白洋伞。", "r96"),
    ("paraphrase-photo", "用单反拍的相片边缘有条紫杠。", "r60"),
    ("frequent-useful", "裁缝店门口那串钥匙叮当作响。", "r09"),
    ("switch-before", "阳台上那只鹦鹉学叫卖，还挺有模有样。", "r76"),
    ("switch-after", "先填表吧，画室的门口放着蓝色的碗。", "r45"),
    ("incidental-next", "河边那个蓝气球又飘回来了。", "r87"),
    ("familiar-negative", "手机图标里开关、钥匙、文件都有，颜色太花了。", None),
    ("topic-boundary-negative", "今天的会议很短，河水涨得倒快。", None),
    ("novel-negative", "山坡上的杜鹃开得真旺。", None),
)

# Manually supplied general-domain lexical groups, symmetric between archive
# and probe. This tiny dictionary and the prose share an author.
SYNONYMS = (
    ("公交车", "巴士", "公共汽车"), ("末班", "尾班"),
    ("雨伞", "洋伞"), ("照片", "相片", "相纸"),
    ("照相机", "相机", "单反"), ("外套", "大衣", "夹克"),
    ("电影", "影片"), ("门口", "门边"), ("水面", "河面"),
    ("单车", "自行车", "脚踏车"), ("会议", "开会"),
    ("文件", "文档"), ("聊天", "闲谈"), ("早晨", "清早"),
    ("闹钟", "闹铃"), ("街角", "拐角"), ("阳台", "露台"),
)

PROTOCOL = {
    "population": "one synthetic history, all refs always eligible; no feedback",
    "clock": "all sources and probes at time zero; predecessor within story only",
    "methods": ["bm25", "synonym-bm25", "quality-v0.2", "predictive"],
    "lexical": "ma.cues as binary terms, optional dictionary atoms, BM25 k1=1.2 b=.75",
    "scoring": "native top 3, strict native tie order, no post hoc threshold; "
               "positive H@1 H@3 MRR@3, negative any-return and individual refs",
    "order": "probe order as listed, no learning; repeat switch-after on a fresh index",
    "timing": "author saw proposed mechanism and API; authored before seeing implementation or outputs",
}


def dataset_digest():
    payload = json.dumps([STORIES, CASES, SYNONYMS, PROTOCOL], ensure_ascii=False,
                         sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def features(text, synonyms):
    terms = set(cues(text))
    if synonyms:
        for idx, group in enumerate(SYNONYMS):
            if any(word in text for word in group):
                terms.add(f"@{idx}")
    return terms


class Lexical:
    """Binary-count BM25 on the base's extracted unique cues."""

    def __init__(self, documents, synonyms):
        self.synonyms = synonyms
        self.items = [(ref, features(text, synonyms)) for ref, text in documents]
        self.df = Counter(term for _, terms in self.items for term in terms)
        self.avg_len = sum(len(terms) for _, terms in self.items) / len(self.items)

    def rank(self, probe):
        query = features(probe, self.synonyms)
        n = len(self.items)
        rows = []
        for ref, terms in self.items:
            matched = sorted(query & terms)
            if matched:
                idf = sum(math.log1p((n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                          for t in matched)
                norm = 2.2 / (1 + 1.2 * (0.25 + 0.75 * len(terms) / self.avg_len))
                rows.append((idf * norm, ref))
        return [ref for _, ref in sorted(rows, key=lambda p: (-p[0], p[1]))[:3]]


def score_cases(rankings):
    ranks = []
    false_activations = 0
    negatives = 0
    for name, _, gold in CASES:
        top = rankings[name][:3]
        if gold is None:
            negatives += 1
            false_activations += bool(top)
        else:
            ranks.append(top.index(gold) + 1 if gold in top else 0)
    return {"positive": len(ranks), "hits1": ranks.count(1),
            "hits3": sum(bool(r) for r in ranks),
            "mrr3": sum(1 / r for r in ranks if r) / len(ranks),
            "negative": negatives, "any_on_negative": false_activations}


def source_rows():
    for story in STORIES:
        previous = None
        for ref, text in story:
            yield ref, text, previous
            previous = ref


def run():
    from predictive.model import ResearchMA

    documents = [(ref, text) for ref, text, _ in source_rows()]
    archive = dict(documents)
    assert len(documents) == len(archive)
    assert len({name for name, _, _ in CASES}) == len(CASES)
    assert all(gold is None or gold in archive for _, _, gold in CASES)
    direct = Lexical(documents, False)
    semantic = Lexical(documents, True)
    quality = QualityMA()

    def train():
        m = ResearchMA()
        for ref, text, previous in source_rows():
            m.observe(ref, text, previous=previous)
        return m

    m = train()
    try:
        for ref, text in documents:
            quality.observe("synthetic", ref, text, 0)
        methods = {
            "bm25": direct.rank,
            "synonym-bm25": semantic.rank,
            "quality-v0.2": lambda q: [r["ref"] for r in quality.activate("synthetic", q, 0)],
            "predictive": lambda q: [r["ref"] for r in m.activate(q, limit=3)],
        }
        rankings = {method: {name: rank(q) for name, q, _ in CASES}
                    for method, rank in methods.items()}
        switch = next(q for name, q, _ in CASES if name == "switch-after")
        fresh = [r["ref"] for r in train().activate(switch, limit=3)]
    finally:
        quality.db.close()
    overlap = {name: sorted(set(cues(q)) & set(cues(archive[gold])))
               for name, q, gold in CASES if gold}
    return {"sha256": dataset_digest(), "documents": len(documents),
            "key_df": sum("钥匙" in cues(t) for _, t in documents),
            "gold_cue_overlap": overlap,
            "summary": {method: score_cases(rows) for method, rows in rankings.items()},
            "switch_matches_fresh": fresh == rankings["predictive"]["switch-after"],
            "rankings": rankings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--digest", action="store_true", help="hash data and protocol without model import")
    args = parser.parse_args()
    if args.digest:
        print(dataset_digest())
    else:
        print(json.dumps(run(), ensure_ascii=False, indent=2, allow_nan=False))
