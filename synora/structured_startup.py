"""Explicit, protected startup binding for the reviewed structured host.

Requires the existing activation and staged cutover. Never initializes a
vocabulary, migrates data, installs grants or enables network by itself.
Ordinary chat continues to use its already approved provider binding.
"""
from pathlib import Path
import re

from .chat_worker import read_source_policy
from .chat_activation import Activation, CONSUMER
from .events import EventConsumer
from .chat_choices import ChatChoices
from .chat_autonomy import Autonomy
from .chat_live import LiveChat, AIUnavailable
from .cognition import CognitiveSpaces
from .claim_chat_intake import ClaimChatIntake
from .claim_proposal import _digest
from .scope_vocabulary_store import VocabularyStore
from .independent_native_release import IndependentNativeRelease
from .cognition_review import CognitionReview
from .model_setup import ModelSetup
from .shared_model_gateway import grant_active
from .store import Conflict

_KEYS={"identity","intake","prompt_variant","reply_grant","review_grant","native_release"}
_GRANTS={"reply_grant":"synora-structured-reply.enabled",
         "review_grant":"synora-cognition-review.enabled"}


def load_host(path):
    value=read_source_policy(path,protected=True)
    if not isinstance(value,dict) or set(value)!=_KEYS:
        raise ValueError("explicit structured host policy required")
    if not isinstance(value["identity"],str) or not re.fullmatch(r"[0-9a-f]{32}",value["identity"]):
        raise ValueError("explicit AI identity required")
    if not isinstance(value["intake"],dict) or set(value["intake"])!={"after_chat_event","room","human","target",
                 "max_input_bytes","ttl_seconds","max_pending","max_message_bytes"}:
        raise ValueError("explicit structured intake required")
    if value["prompt_variant"] not in ("v1","scope-v2"):
        raise ValueError("explicit reviewed prompt variant required")
    for key,name in _GRANTS.items():
        if not isinstance(value[key],str) or not Path(value[key]).is_absolute() or Path(value[key]).name!=name:
            raise ValueError("dedicated grant required")
    if not isinstance(value["native_release"],str) or not Path(value["native_release"]).is_absolute():
        raise ValueError("protected independent release policy required")
    return value


class StructuredHost:
    def __init__(self,chat,config,live,setup,path):
        if (not isinstance(live,LiveChat) or not isinstance(setup,ModelSetup)
            or set(config)!={"providers","bindings","cognition"} or live.config!=config
            or live.store.path.resolve()!=chat.store.path.resolve()):
            raise PermissionError("existing ordinary activation without legacy feedback required")
        self.path=Path(path)
        self.policy=load_host(self.path)
        self.live=live
        self.setup=setup
        p=self.policy; intake=p["intake"]; ident=p["identity"]
        owner={"kind":"human","id":intake["human"]}
        if ident not in config["bindings"] or not setup.authorized(owner):
            raise PermissionError("matching owner and AI required")
        if config["cognition"]["rooms"].get(ident,{}).get(intake["room"]):
            raise Conflict("static context requires separate integration")
        Activation(chat.store).require(EventConsumer(chat.store,CONSUMER),config)
        spaces=CognitiveSpaces(chat,config["cognition"]["root"])
        store=spaces._open(ident)
        # Check migration receipt before constructing the queue. Never
        # provision a missing private state or silently switch old intake.
        with store.transaction(write=False) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='structured_cutover_v1'").fetchone() is None:
                raise Conflict("reviewed staged cutover required")
            row=db.execute("SELECT * FROM structured_cutover_v1 WHERE singleton=1").fetchone()
            if (row is None or row["status"]!="staged" or
                (row["room"],row["human"],row["identity"],row["new_target"],row["boundary"])!=
                (intake["room"],intake["human"],ident,intake["target"],intake["after_chat_event"])):
                raise Conflict("staged cutover scope mismatch")
            import json
            plan=json.loads(row["plan"])
            if _digest({k:v for k,v in plan.items() if k!="review_digest"})!=plan["review_digest"]:
                raise Conflict("staged cutover review differs")
        self._bind_components(chat, spaces)

    def _bind_components(self,chat,spaces):
        p=self.policy; intake=p["intake"]; ident=p["identity"]; live=self.live
        policy={"room":intake["room"],"human":intake["human"],
                "after_chat_event":intake["after_chat_event"],
                "principals":["structured-native"],"host_contract":_digest(p)}
        def admit(db,target,policy_hash):
            if not self._granted("reply_grant") or not live.cognition_ready(db,target,policy_hash):
                raise AIUnavailable("structured cognition unavailable")
        self.choices=ChatChoices(chat,policy,ident,admit=admit)
        def admit_auto(db,target,policy_hash):
            if not self._granted("reply_grant") or not live.autonomy_ready(db,target,policy_hash):
                raise AIUnavailable("structured autonomy unavailable")
        self.choices.autonomy=Autonomy(self.choices,admit=admit_auto)
        self.queue=ClaimChatIntake(chat,spaces,intake,choices=self.choices,
                    vocabulary=VocabularyStore(spaces,ident),prompt_variant=p["prompt_variant"])
        self.review=CognitionReview(self.queue,authorize=lambda:self._granted("review_grant"))

    def _granted(self,key):
        try:
            return (load_host(self.path)==self.policy
                    and grant_active(self.policy[key]))
        except (OSError,ValueError,PermissionError,TypeError):
            return False

    def reply_authorize(self,identity,event):
        return (self.setup.authorized(identity) and type(event) is int
                and event>self.queue.after and self._granted("reply_grant")
                and grant_active(self.live.grant))

    def bind_worker(self,router):
        if router.live is not self.live:
            raise PermissionError("matching live worker required")
        release=IndependentNativeRelease(self.queue,self.setup,self.policy["native_release"])
        router.bind_structured(self.queue,authorize=self.reply_authorize)
        self.live.source_policy=self.choices.policy_hash
        self.live.autonomy_capable=True
        return release
