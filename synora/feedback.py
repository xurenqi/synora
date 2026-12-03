"""Opt-in feedback events for one private cognitive space.

Trusted operator code schedules each bounded step. The ordinary chat route
never schedules feedback, and a completed model step never schedules another.
"""
from __future__ import annotations
import json
import re
from .cognitive_experiment import SharedStateExperiment
from .events import EventConsumer
from .store import Conflict
from .shared_model_gateway import SharedGatewayProvider
from .worker import EventRunner

_ID = re.compile(r"[0-9a-f]{32}")
_CONSUMER = "cognitive-feedback-v1"

class FeedbackExperiment(SharedStateExperiment):
    request_topic = "cognition.feedback.requested"
    finished_topic = "cognition.feedback.finished"

    def stop_before_call(self, seq, status):
        """Record a terminal admission refusal without claiming a model effect."""
        if status not in {"unavailable_before_call","outside_scope_before_call"}:
            raise ValueError("invalid feedback admission status")
        with self.store.transaction() as db:
            row=db.execute("""SELECT x.receipt,e.topic FROM cognitive_experiments x
                JOIN events e ON e.seq=x.event_seq WHERE x.event_seq=?""",(seq,)).fetchone()
            if row is None or row["topic"]!=self.request_topic:
                raise Conflict("feedback event missing")
            if row["receipt"] is not None:
                return json.loads(row["receipt"])
            if db.execute("SELECT 1 FROM model_calls WHERE event_seq=? LIMIT 1",(seq,)).fetchone():
                raise Conflict("model call exists; cannot claim no inference")
            return self._finish(db,seq,{"status":status})


class FeedbackWorker:
    def __init__(self, private, config, *, ready=None):
        if not isinstance(config,dict) or set(config)!={"identity","principals","targets","reads"}:
            raise ValueError("explicit feedback scope required")
        identity=config["identity"]
        if not isinstance(identity,str) or identity not in private.runtimes:
            raise PermissionError("feedback requires an existing private AI binding")
        principals=config["principals"]
        if (not isinstance(principals,dict) or not 1<=len(principals)<=4 or
            any(not isinstance(k,str) or not k.strip() or len(k)>128 or
                not isinstance(v,str) or v not in private.providers for k,v in principals.items())):
            raise ValueError("explicit feedback principal bindings required")
        def ids(value,limit):
            if (not isinstance(value,list) or len(value)>limit or
                any(not isinstance(k,str) or not _ID.fullmatch(k) for k in value) or len(set(value))!=len(value)):
                raise ValueError("bounded unique block IDs required")
            return frozenset(value)
        self.targets=ids(config["targets"],8)
        self.reads=ids(config["reads"],16)|self.targets
        if not self.targets:
            raise ValueError("at least one approved feedback target required")
        store=private.runtimes[identity].store
        for key in self.reads:
            block=store.get(key)
            if key in self.targets and block["kind"].startswith("evidence."):
                raise PermissionError("evidence cannot be a feedback target")
        providers=[]
        for name in sorted(set(principals.values())):
            provider=private.providers[name]
            # Separate structured request mode; preserve the ordinary chat adapter.
            if isinstance(provider,SharedGatewayProvider):
                provider=SharedGatewayProvider(name,provider.model,provider.path,
                    max_tokens=provider.max_tokens,structured=True)
                if ready is None:
                    raise PermissionError("shared feedback requires live admission")
            providers.append(provider)
        self.experiment=FeedbackExperiment(private.spaces,identity,providers,principals)
        self.principals=dict(principals)
        self.identity=identity
        self.dynamic_authorize=None
        self.ready=ready
        self.consumer=EventConsumer(self.experiment.store,_CONSUMER)
        self.runner=EventRunner(self.consumer,{FeedbackExperiment.request_topic:self._handle})

    def _scope(self,principal,target,reads):
        if (not isinstance(principal,str) or principal not in self.principals or
            not isinstance(target,str) or target not in self.targets or
            not isinstance(reads,(list,tuple)) or len(reads)>7 or
            any(not isinstance(k,str) or k not in self.reads for k in reads)):
            raise PermissionError("feedback outside approved scope")

    def schedule(self,request):
        """Trusted caller only: persist one event without performing inference."""
        if not isinstance(request,dict) or set(request)!={"principal","goal","target","reads","request_key"}:
            raise ValueError("invalid feedback request")
        self._scope(request["principal"],request["target"],request["reads"])
        return self.experiment.schedule(**request)

    async def _handle(self,event):
        spec=event["payload"]["spec"]
        # The event is loaded from the private durable queue, not chat text.
        try:
            with self.experiment.store.transaction(write=False) as db:
                table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_observation_intake'").fetchone()
                dynamic=table is not None and db.execute(
                    "SELECT 1 FROM chat_observation_intake WHERE feedback_seq=?",(event["seq"],)).fetchone() is not None
            if dynamic:
                self._scope(spec["principal"],spec["target"],[])
                if self.dynamic_authorize is None or not self.dynamic_authorize(event):
                    raise PermissionError("dynamic observation authorization unavailable")
            else:
                self._scope(spec["principal"],spec["target"],spec["keys"][1:])
        except PermissionError:
            return self.experiment.stop_before_call(event["seq"],"outside_scope_before_call")
        if self.ready is not None and not await self.ready(self.principals[spec["principal"]]):
            # No call was sent. A new explicit request is required to try again.
            return self.experiment.stop_before_call(event["seq"],"unavailable_before_call")
        return await self.experiment.step(event["seq"],
            authorize_after=(lambda: bool(self.dynamic_authorize and self.dynamic_authorize(event))) if dynamic else None)

    def status(self,seq):
        """Trusted caller: query a particular private event, not just the queue tail."""
        if type(seq) is not int or seq<1:
            raise ValueError("invalid feedback event")
        self.consumer.status()  # Reconcile expired leases using the existing consumer.
        with self.experiment.store.transaction(write=False) as db:
            row=db.execute("""SELECT x.receipt,d.status,d.receipt AS delivery_receipt
                FROM cognitive_experiments x JOIN events e ON e.seq=x.event_seq
                LEFT JOIN event_deliveries d ON d.seq=e.seq AND d.consumer=?
                WHERE e.seq=? AND e.topic=?""",(_CONSUMER,seq,FeedbackExperiment.request_topic)).fetchone()
            if row is None:
                raise KeyError("feedback event not found")
            return {"event_seq":seq,"delivery":row["status"] or "queued",
                    "receipt":json.loads(row["receipt"]) if row["receipt"] else None,
                    "delivery_receipt":json.loads(row["delivery_receipt"]) if row["delivery_receipt"] else None}

    async def poll(self):
        """At most one private event; uncertain feedback does not retry itself."""
        try:
            return await self.runner.step()
        except Exception:
            # EventRunner persists uncertainty. Do not disclose model or block data.
            state=self.consumer.status()["delivery"]
            if state is not None and state["status"]=="uncertain":
                return None
            raise
