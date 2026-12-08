"""A controlled change of experience, with and without passive forgetting."""
import json

from .model import ResearchMA


def record_pair(model, day, label, source, successor, *, stamp=None):
    ref = f"{day}/{label}"
    stamp = day if stamp is None else stamp
    model.observe(ref, source, now=stamp)
    model.observe(ref + "/next", successor, previous=ref, now=stamp)


def evidence(model, day):
    ranked = model.activate("雨棚", eligible={"old", "new"}, now=day, hops=1)
    return {row["ref"]: row["score"] for row in ranked}


def intervention(half_life):
    # A frozen clock is an exact no-decay control with the same event order.
    model = ResearchMA() if half_life is None else ResearchMA(half_life=half_life)
    model.observe("old", "风铃", now=0)
    model.observe("new", "木勺", now=0)
    trace = []
    for day in range(1, 19):
        # Days 1-8 have one mapping. Days 9-18 reverse it. The nuisance
        # source keeps both outcomes equally frequent before and after.
        a, b = ("风铃", "木勺") if day <= 8 else ("木勺", "风铃")
        stamp = 0 if half_life is None else day
        record_pair(model, day, "a", "雨棚", a, stamp=stamp)
        record_pair(model, day, "b", "眼镜", b, stamp=stamp)
        trace.append(evidence(model, stamp))
    later = 0 if half_life is None else 58
    direct = model.activate("风铃", now=later, eligible={"old", "new"}, hops=0)
    return {
        "half_life_in_days": half_life,
        "raw_target_texts": ["风铃", "木勺"],
        "first_new_win_after_switch": next(
            (i for i, row in enumerate(trace[8:], start=1)
             if row.get("new", 0) > row.get("old", 0)), None),
        "daily_scores": trace,
        "after_40_silent_days": evidence(model, later),
        "direct_recall_after_silence": [r["ref"] for r in direct],
    }


def main():
    print(json.dumps([intervention(4), intervention(None)], ensure_ascii=False,
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
