"""Disclose each observed successor gradually while keeping the cue fixed."""
import json
from .run import read
from .signal import Archive


def run():
    history = read("history.json")
    archive = Archive(history)
    texts = {ref: text for ref, _, text in history}
    paraphrases = read("paraphrases.json")
    rows = {}
    for ref, parent, text in history:
        if parent is None:
            continue
        trace = []
        for step in range(5):
            context = text[:len(text) * step // 4]
            scores, diagnostics = archive.signals(texts[parent], context)
            trace.append({"revealed_chars": len(context), "gain": scores["gain"].get(ref, 0),
                          "activation": scores["activation"].get(ref, 0), **diagnostics})
        scores, diagnostics = archive.signals(texts[parent], paraphrases[ref])
        rows[ref] = {"prefix_trace": trace,
                     "full_paraphrase": {"activation": scores["activation"].get(ref, 0),
                                         "gain": scores["gain"].get(ref, 0), **diagnostics}}
    return rows


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
