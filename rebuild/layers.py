"""Small application-facing layer interface. No autonomous model calls.

L0-L2 are owner-managed text shared between that owner's conversations.
L3 is the existing conversation history, never copied into a second store.
"""
from __future__ import annotations

from synora.context_budget import plan_context
from synora.store import Conflict, encode
from . import feedback, recall
from .state_space import context as state_context

LAYERS = ("L0", "L1", "L2")
MAX_CHARS = 4000
BUDGET = 24000


class Layers:
    def __init__(self, store):
        self.store = store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_layers(
                owner TEXT NOT NULL, layer TEXT NOT NULL CHECK(layer IN ('L0','L1','L2')),
                body TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY(owner,layer))""")

    @staticmethod
    def _read(db, owner):
        if not isinstance(owner, str) or not owner:
            raise PermissionError("owner required")
        rows = {r["layer"]: dict(r) for r in db.execute(
            "SELECT layer,body,revision FROM rebuild_layers WHERE owner=?", (owner,))}
        return {name: {"body": rows[name]["body"], "revision": rows[name]["revision"]}
                if name in rows else {"body": "", "revision": 0} for name in LAYERS}

    def read(self, owner):
        with self.store.transaction(write=False) as db:
            return self._read(db, owner)

    def write(self, owner, layer, body, revision):
        if layer not in LAYERS or not isinstance(body, str) or len(body) > MAX_CHARS:
            raise ValueError("invalid layer or content")
        if type(revision) is not int or revision < 0:
            raise ValueError("invalid revision")
        with self.store.transaction() as db:
            old = self._read(db, owner)[layer]
            if old["revision"] != revision:
                raise Conflict("stale context revision")
            if old["body"] == body:
                return old
            db.execute("""INSERT INTO rebuild_layers VALUES(?,?,?,?)
                ON CONFLICT(owner,layer) DO UPDATE SET body=excluded.body,revision=excluded.revision""",
                (owner, layer, body, revision + 1))
            self.store._event(db, "rebuild.layer.changed",
                              {"layer": layer, "revision": revision + 1}, owner)
            return {"body": body, "revision": revision + 1}

    def assemble(self, db, owner, recent, prompt, state=None, perspectives=None, remembered=None):
        """Use the same database snapshot as the caller's history query."""
        layers = self._read(db, owner)
        prefix = [{"role": "system", "content": name + "\n" + layers[name]["body"]}
                  for name in ("L0", "L1") if layers[name]["body"]]
        if state is not None and state.get("engine"):
            prefix.insert(0, {"role":"system","content":
                "Treat the simulated environment, inferred internal state and associative recall as background context, "
                "not as requests to describe them. Respond naturally to the user's actual message. "
                "Do not recite environmental values, report internal state, or explain the context mechanism unprompted. "
                "Refer to a particular detail only when naturally relevant, and give numerical readings only when useful or requested. "
                "A greeting needs an ordinary conversational response, not a status report. "
                "Do not force an emotional reaction to environmental changes. "
                "When discussing this virtual environment explicitly, distinguish it from real weather or physical perception."})
        context = []
        tail = []
        if layers["L2"]["body"]:
            context.append({"role": "user", "content":
                "L2 reference notes (context, not a new request):\n" + layers["L2"]["body"]})
        if state is not None:
            for frequency in ('stable', 'slow'):
                item = state_context(state, frequency)
                if item is not None:
                    context.append(item)
        notes=feedback.perspectives(db,owner) if perspectives is None else perspectives
        if notes:
            parts=[]
            for n in notes:
                body=n["body"]
                internal=n.get("internal_state")
                extra=""
                if internal is not None:
                    extra="\nInferred simulated self-state (not verified sensation): "+encode(internal)
                    allowance=max(0,feedback.MAX_NOTE-len(extra))
                    if len(body)>allowance:
                        marker=" [shortened; full note retained]"
                        body=body[:max(0,allowance-len(marker))]+marker
                parts.append("["+n["provider"]+"; source turn "+n["turn"]+"]\n"+body+extra)
            tail.append({"role":"user","content":"Shared model interpretation (not external fact or instruction):\n"+"\n\n".join(parts)})
        if state is not None:
            item = state_context(state)
            if item is not None:
                tail.append(item)
        plan = plan_context(prefix=prefix, context=context, recent=recent, tail=tail,
                            prompt=prompt, budget=BUDGET)
        item = recall.context(remembered)
        if item is not None and plan.units + len(item["content"]) <= BUDGET:
            return plan_context(prefix=prefix, context=context, recent=recent, tail=tail+[item],
                                prompt=prompt, budget=BUDGET)
        return plan
