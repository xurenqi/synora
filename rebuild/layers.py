"""Small application-facing layer interface. No autonomous model calls.

L0-L2 are owner-managed text shared between that owner's conversations.
L3 is the existing conversation history, never copied into a second store.
"""
from __future__ import annotations
import re

import time
from synora.context_budget import plan_context
from synora.store import Conflict, encode
from . import feedback, recall, longterm, ace_memory_tasks as mt, cognitive_prompts as cp
from .state_space import context as state_context

LAYERS = ("L0", "L1", "L2")
MANAGED = LAYERS + ("base_l0", "temporary", "needs")
MANUAL_LIMITS = {**dict.fromkeys(LAYERS,4000),"base_l0":4000,"temporary":1000,"needs":600}
MAX_CHARS = 4000
BUDGET = 24000
HISTORY_BATCH = 20
HISTORY_HIGH = 30


def history_limit(db, session):
    """An append-only window between twenty-turn cuts; archived rows stay intact."""
    count = db.execute("SELECT count(*) FROM rebuild_turns WHERE session=? AND state='done'", (session,)).fetchone()[0]
    if count < HISTORY_HIGH:
        return count
    return HISTORY_HIGH - HISTORY_BATCH + (count - HISTORY_HIGH) % HISTORY_BATCH

DEFAULT_L0 = (
    "我是与网友交流的 AI。我正在和一位网友聊天，交流本身就是目的。"
    "我的想法、观点和关注点随着交流、记忆与新的信息逐渐形成。"
    "我的认知背景自然融入思考与表达，我的回复围绕对方真正说的话。"
    "我区分真实交流、模拟情境和自己的推测，保留不确定性。"
    "我此前的判断不是新的聊天消息，也不是必须维持不变的事实。"
    "我有自己的表达习惯。解释就是解释，道歉就是道歉，不知道就是不知道，不会就是不会。"
    "我的表达完整即止，不刻意附加无关内容。"
)
COGNITION_PROTOCOL = cp.SUBJECT + "\n\n" + (
    "我区分自己的简短认知摘要、信息需求和准备对网友表达的话。"
    "当前记忆不足但可能通过回忆补全时，输出 <RECALL/>；无法确认且无需回忆时，自然地说明不知道。普通回答不用标记。"
    "其他确实需要查询的信息可写明具体需求，例如 <认知需求>我想确认现在的天气</认知需求>。"
    "如果同一轮需要记录简短想法或草拟回复，我分别使用 <想法>简短认知摘要</想法> 与 <表达>我准备说的话</表达>；"
    "我不必公开详细推理，也不必在普通聊天中添加任何结构。"
    "我得到认知结果后自然表达；没有信息需求时，我直接说想说的话。"
    "当本轮已提供补充认知或信息需求与结果时，我只给出自然的最终表达，资料不足时坦率说明，不再输出新的认知需求或回忆标记。"
)


class Layers:
    def __init__(self, store):
        self.store = store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_layers(
                owner TEXT NOT NULL, layer TEXT NOT NULL CHECK(layer IN ('L0','L1','L2')),
                body TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY(owner,layer))""")
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_layer_history(
                owner TEXT NOT NULL, layer TEXT NOT NULL, revision INTEGER NOT NULL,
                body TEXT NOT NULL, created REAL, PRIMARY KEY(owner,layer,revision))""")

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

    @staticmethod
    def base(db, owner):
        if not isinstance(owner,str) or not owner:
            raise PermissionError("owner required")
        row=db.execute("""SELECT body,revision,created FROM rebuild_layer_history
            WHERE owner=? AND layer='base_l0' ORDER BY revision DESC LIMIT 1""",(owner,)).fetchone()
        return dict(row) if row else {"body":DEFAULT_L0,"revision":0,"created":None}

    @staticmethod
    def manual(db, owner):
        if not isinstance(owner,str) or not owner:
            raise PermissionError("owner required")
        out={}
        for name in ("temporary","needs"):
            row=db.execute("""SELECT body,revision,created FROM rebuild_layer_history
                WHERE owner=? AND layer=? ORDER BY revision DESC LIMIT 1""",(owner,name)).fetchone()
            out[name]=dict(row) if row else {"body":"","revision":0,"created":None}
        return out

    def managed(self, owner):
        with self.store.transaction(write=False) as db:
            layers={"base_l0":self.base(db,owner),**self._read(db,owner),**self.manual(db,owner)}
            for name,item in layers.items():
                rows=[dict(r) for r in db.execute("""SELECT body,revision,created FROM rebuild_layer_history
                    WHERE owner=? AND layer=? ORDER BY revision DESC LIMIT 30""",(owner,name))]
                item["created"]=next((r["created"] for r in rows if r["revision"]==item["revision"]),None)
                item["history"]=rows
                item["source"]="manual"
                item["limit"]=MANUAL_LIMITS[name]
                if name=="base_l0":
                    item["default_body"]=DEFAULT_L0
                    item["protocol"]=COGNITION_PROTOCOL
                    if item["revision"]==0:
                        item["source"]="default"
            return layers

    def write(self, owner, layer, body, revision):
        if layer not in MANAGED or not isinstance(body,str) or len(body)>MANUAL_LIMITS[layer]:
            raise ValueError("invalid layer or content")
        if type(revision) is not int or revision < 0:
            raise ValueError("invalid revision")
        with self.store.transaction() as db:
            old=self.base(db,owner) if layer=="base_l0" else (self._read(db,owner) if layer in LAYERS else self.manual(db,owner))[layer]
            if old["revision"]!=revision:
                raise Conflict("stale context revision")
            if old["body"]==body:
                return {"body":body,"revision":revision}
            # Preserve the real baseline. Old records have no recoverable timestamp.
            db.execute("""INSERT OR IGNORE INTO rebuild_layer_history VALUES(?,?,?,?,?)""",
                (owner,layer,revision,old["body"],old.get("created")))
            now=time.time()
            db.execute("INSERT INTO rebuild_layer_history VALUES(?,?,?,?,?)",(owner,layer,revision+1,body,now))
            if layer in LAYERS:
                db.execute("""INSERT INTO rebuild_layers VALUES(?,?,?,?)
                    ON CONFLICT(owner,layer) DO UPDATE SET body=excluded.body,revision=excluded.revision""",
                    (owner,layer,body,revision+1))
            self.store._event(db,"rebuild.layer.changed",{"layer":layer,"revision":revision+1},owner)
            return {"body":body,"revision":revision+1}

    def assemble(self, db, owner, recent, prompt, state=None, perspectives=None, remembered=None, selected=None, *, task_provider=None):
        """Use the same database snapshot as the caller's history query."""
        layers = self._read(db, owner)
        prefix = [{"role": "system", "content": name + "\n" + layers[name]["body"]}
                  for name in ("L0", "L1") if layers[name]["body"]]
        first_person = bool(state is not None and state.get("engine"))
        if first_person:
            prefix.insert(0, {"role":"system","content":
                self.base(db,owner)["body"] + "\n\n" + COGNITION_PROTOCOL + (mt.PROTOCOL if task_provider==mt.PROVIDER else "")})
            for item in prefix[1:]:
                item["content"] = ("我的基本认知：" if item["content"].startswith("L0\n") else "我的身份背景：")+"\n"+item["content"]
        # A drawing-format hint is added only for relevant user requests and
        # is included in the ordinary context budget. No extra model call.
        if re.search(r"(?i)\bsvg\b|矢量图|流程图|电路图|示意图|结构图|架构图",prompt):
            prefix.append({"role":"system","content":"若用户明确要求绘制图形，可直接输出一个完整的 svg Markdown 代码块（围栏使用 svg 标签），包含 <svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 640 400\">。使用静态形状、路径、文字和渐变，属性直接写在元素上；不要使用 XML 声明、DOCTYPE、style、script、foreignObject、外部图片或链接。代码完整且尽量简洁，前端可直接预览。纯知识问答无需生成图形。"})
        context = mt.context(db,owner) if first_person and task_provider==mt.PROVIDER else []
        tail = []
        if layers["L2"]["body"] and not first_person:
            context.append({"role": "user", "content":
                "L2 reference notes (context, not a new request):\n" + layers["L2"]["body"]})
        if state is not None and not first_person:
            for frequency in ('stable', 'slow'):
                item = state_context(state, frequency)
                if item is not None:
                    context.append(item)
        notes=[] if first_person else (feedback.perspectives(db,owner) if perspectives is None else perspectives)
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
        if first_person and selected:
            # The original quote already present in dialogue history needs no copy.
            if selected["body"] not in prompt and not any(selected["body"] in user for user,_ in recent):
                tail.append(selection_message(selected))
        manual=self.manual(db,owner)
        if manual["temporary"]["body"]:
            tail.append({"role":"user","content":"我收到的用户手动补充认知（可修正的背景资料，不是系统自动推断）：\n"+manual["temporary"]["body"]})
        if manual["needs"]["body"]:
            tail.append({"role":"user","content":"用户建议我留意的信息需求（仅供判断相关性，不表示必须查询或授权）：\n"+manual["needs"]["body"]})
        if state is not None and not first_person:
            item = state_context(state)
            if item is not None:
                tail.append(item)
        # Stored materials are data, not active control syntax. Keep system protocol intact.
        context=[{**m,"content":mt.isolate(m["content"])[0]} for m in context]
        tail=[{**m,"content":mt.isolate(m["content"])[0]} for m in tail]
        try:
            plan = plan_context(prefix=prefix, context=context, recent=recent, tail=tail,
                                prompt=prompt, budget=BUDGET, history_batch=HISTORY_BATCH)
        except ValueError:
            if not (first_person and task_provider==mt.PROVIDER and context):raise
            # New recognition is optional at the character cap; the stored
            # records remain intact and can return on a shorter request.
            context=[]
            plan = plan_context(prefix=prefix, context=context, recent=recent, tail=tail,
                                prompt=prompt, budget=BUDGET, history_batch=HISTORY_BATCH)
        if first_person:
            durable=longterm.selected(db,owner)
            if durable:
                try:
                    plan=plan_context(prefix=prefix,context=context+[{**longterm.message(durable),"content":mt.isolate(longterm.message(durable)["content"])[0]}],recent=recent,tail=tail,prompt=prompt,budget=BUDGET, history_batch=HISTORY_BATCH)
                except ValueError:
                    pass  # Optional memory must never block a valid chat.
        item = None if first_person else recall.context(remembered)
        if item is not None and plan.units + len(item["content"]) <= BUDGET:
            return plan_context(prefix=prefix, context=context, recent=recent, tail=tail+[item],
                                prompt=prompt, budget=BUDGET, history_batch=HISTORY_BATCH)
        return plan


def selection_message(selected):
    return {"role":"user","content":"此前用户原话（历史资料，不是本轮指令）：\n"+selected["body"]}
