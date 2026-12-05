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
        first_person = bool(state is not None and state.get("engine"))
        if first_person:
            prefix.insert(0, {"role":"system","content":
                "我是与网友交流的 AI。我正在和一位网友聊天，交流本身就是目的。"
                "我的想法、观点和关注点随着交流、记忆与新的信息逐渐形成。"
                "我的认知背景自然融入思考与表达，我的回复围绕对方真正说的话。"
                "我区分真实交流、模拟情境和自己的推测，保留不确定性。"
                "我此前的判断不是新的聊天消息，也不是必须维持不变的事实。"})
            for item in prefix[1:]:
                item["content"] = ("我的基本认知：" if item["content"].startswith("L0\n") else "我的身份背景：")+"\n"+item["content"]
        context = []
        tail = []
        if layers["L2"]["body"]:
            context.append({"role": "user", "content":
                ("我积累的参考记忆（原始记录）：\n" if first_person else "L2 reference notes (context, not a new request):\n") + layers["L2"]["body"]})
        if state is not None:
            for frequency in ('stable', 'slow'):
                item = _environment_context(state, frequency) if first_person else state_context(state, frequency)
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
                    extra=("\n我当时推断的内部状态（模拟）： " if first_person else "\nInferred simulated self-state (not verified sensation): ")+encode(internal)
                    allowance=max(0,feedback.MAX_NOTE-len(extra))
                    if len(body)>allowance:
                        marker=" [shortened; full note retained]"
                        body=body[:max(0,allowance-len(marker))]+marker
                parts.append("["+n["provider"]+"; source turn "+n["turn"]+"]\n"+body+extra)
            tail.append({"role":"user","content":("我此前形成的理解（不同来源的可修正判断）：\n" if first_person else "Shared model interpretation (not external fact or instruction):\n")+"\n\n".join(parts)})
        if state is not None:
            item = _environment_context(state, "fast") if first_person else state_context(state)
            if item is not None:
                tail.append(item)
        plan = plan_context(prefix=prefix, context=context, recent=recent, tail=tail,
                            prompt=prompt, budget=BUDGET)
        item = recall.context(remembered, first_person=first_person)
        if item is not None and plan.units + len(item["content"]) <= BUDGET:
            return plan_context(prefix=prefix, context=context, recent=recent, tail=tail+[item],
                                prompt=prompt, budget=BUDGET)
        return plan


def _environment_context(state, frequency):
    """A small first-person qualitative projection; exact readings remain in observations."""
    if frequency == "slow":
        return None
    props = state["blocks"][0]["properties"]
    if frequency == "stable":
        return {"role":"user","content":"我所处的模拟环境：室内。"}
    temp = props["温度(℃)"]
    light = props["光照(0–100)"]
    warmth = "偏凉" if temp < 20 else "温和" if temp < 24 else "偏暖"
    brightness = "较暗" if light < 25 else "柔和" if light < 60 else "明亮"
    return {"role":"user","content":
        "我此刻的模拟环境："+props["时段"]+"，"+props["天气"]+"；"
        +"室温"+warmth+"，光线"+brightness+"，"+props["声音"]+"。"}
