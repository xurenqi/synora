"""Operator-controlled chat worker. No provider or worker is activated implicitly."""
from __future__ import annotations
import argparse
import asyncio
import json
import os
import signal
import stat
import time
from pathlib import Path
from .chat import Chat
from .chat_activation import Activation, CONSUMER
from .activation_migration import activation_lock
from .chat_router import ChatRouter
from .events import EventConsumer
from .runtime import Runtime, CompatibleProvider, MockProvider
from .store import Store
from .worker import EventRunner

def configure(chat, config, *, allow_network=False, live=None):
    if not isinstance(config,dict) or set(config) not in ({"providers","bindings"},{"providers","bindings","cognition"},{"providers","bindings","cognition","feedback"}):
        raise ValueError("invalid worker configuration")
    providers,bindings=config["providers"],config["bindings"]
    if not isinstance(providers,dict) or not isinstance(bindings,dict) or not bindings:
        raise ValueError("explicit provider bindings required")
    runtime=Runtime(chat.store)
    for name,entry in providers.items():
        if not isinstance(name,str) or not name or not isinstance(entry,dict):
            raise ValueError("invalid provider configuration")
        kind=entry.get("kind")
        if kind=="mock" and set(entry)=={"kind"}:
            provider=MockProvider()
            provider.name=name
        elif kind=="shared" and set(entry) in ({"kind","socket","model","max_tokens"},
                                                   {"kind","socket","model","max_tokens","decision_envelope"}):
            if not allow_network:
                raise PermissionError("shared model calls require explicit activation")
            from .shared_model_gateway import SharedGatewayProvider
            if "decision_envelope" in entry and entry["decision_envelope"] is None:
                raise ValueError("explicit envelope mode required")
            provider=SharedGatewayProvider(name,entry["model"],entry["socket"],max_tokens=entry["max_tokens"],
                                           decision_envelope=entry.get("decision_envelope"))
        elif kind=="compatible" and set(entry)=={"kind","endpoint","model","key_env","max_tokens"}:
            if not allow_network:
                raise PermissionError("network providers require explicit activation")
            if not isinstance(entry["key_env"],str) or not entry["key_env"].isidentifier() or not os.environ.get(entry["key_env"]):
                raise ValueError("configured credential environment variable missing")
            if type(entry["max_tokens"]) is not int:
                raise ValueError("explicit output budget required")
            if not isinstance(entry["model"],str) or not entry["model"].strip():
                raise ValueError("model required")
            provider=CompatibleProvider(name,entry["endpoint"],entry["model"],entry["key_env"],max_tokens=entry["max_tokens"])
        else:
            raise ValueError("unknown provider kind or configuration keys")
        runtime.register_provider(provider)
    with chat.store.transaction(write=False) as db:
        for member,name in bindings.items():
            row=db.execute("SELECT kind FROM chat_members WHERE id=?",(member,)).fetchone()
            if row is None or row["kind"]!="ai" or name not in runtime.providers:
                raise ValueError("binding requires an existing AI member and configured provider")
    private=None
    if "cognition" in config:
        from .private_chat import PrivateChat
        private=PrivateChat(chat,bindings,runtime.providers,config["cognition"])
    if live is not None and private is None:
        raise ValueError("live worker requires private cognitive spaces")
    router=ChatRouter(chat,runtime,bindings,private=private,live=live)
    if "feedback" in config:
        from .feedback import FeedbackWorker
        ready=None
        if live is not None:
            from .shared_model_gateway import SharedGatewayProvider, grant_active, probe
            async def ready(name):
                provider=runtime.providers[name]
                return (isinstance(provider,SharedGatewayProvider) and grant_active(live.grant)
                        and await asyncio.to_thread(probe,provider.path,provider.model))
            if any(not isinstance(runtime.providers.get(name),SharedGatewayProvider)
                   for name in config["feedback"]["principals"].values()):
                raise ValueError("live feedback requires shared model providers")
        router.feedback=FeedbackWorker(private,config["feedback"],ready=ready)
    return router

async def serve(consumer,router,*,follow=False,max_events=20,stop=None,interval=1.0,live=None,
                native_release=None,allow_native_network=False):
    """Process bounded work, stop on uncertain delivery; idle never invokes a model."""
    if type(max_events) is not int or max_events<1:
        raise ValueError("max_events must be positive")
    if not 0.1<=interval<=60:
        raise ValueError("invalid polling interval")
    if type(allow_native_network) is not bool:
        raise ValueError("explicit native network setting required")
    if native_release is not None:
        from .independent_native_release import IndependentNativeRelease
        if (not isinstance(native_release,IndependentNativeRelease)
            or getattr(router,"structured_queue",None) is not native_release.queue
            or getattr(router,"chat_observations",None) is not native_release.queue
            or getattr(router,"feedback",None) is not None):
            raise PermissionError("matching reviewed native release required")
    elif allow_native_network:
        raise PermissionError("native network requires a separate release")
    stop=stop if stop is not None else asyncio.Event()
    runner=EventRunner(consumer,{"chat.message":router.handle})
    processed=0
    next_pulse=0.0
    try:
        while not stop.is_set() and processed<max_events:
            if live is not None and time.monotonic()>=next_pulse:
                targets=await asyncio.to_thread(live.check_targets)
                live.pulse(targets)
                next_pulse=time.monotonic()+2
            receipt=await runner.step()
            if receipt is not None:
                processed+=1
            state=consumer.status()
            if state["delivery"] and state["delivery"]["status"]=="uncertain":
                return {"processed":processed,"state":"uncertain","cursor":state["cursor"]}
            queue=getattr(router,"chat_observations",None)
            captured=queue.capture_selected() if queue is not None and processed<max_events and not stop.is_set() else None
            if captured is not None:
                processed+=1
            intake=queue.drain_one() if queue is not None and processed<max_events and not stop.is_set() else None
            if intake is not None:
                processed+=1
            feedback=getattr(router,"feedback",None)
            feedback_receipt=await feedback.poll() if feedback is not None and processed<max_events and not stop.is_set() else None
            if feedback_receipt is not None:
                processed+=1
            if queue is not None:
                queue.publish_outcomes()
            native_work=False
            if native_release is not None and processed<max_events and not stop.is_set():
                from .structured_runtime import poll_native_once
                result=await asyncio.to_thread(poll_native_once,native_release,
                    identity={"kind":"human","id":native_release.queue.human},
                    allow_network=allow_native_network)
                native_work=result["state"]=="inference_returned"
                if native_work:
                    processed+=1
            if receipt is not None or feedback_receipt is not None or intake is not None or captured is not None or native_work:
                continue
            if not follow:
                break
            try:
                await asyncio.wait_for(stop.wait(),interval)
            except TimeoutError:
                pass
        return {"processed":processed,"state":"stopped" if stop.is_set() else ("limit" if processed==max_events else "idle"),
                "cursor":consumer.status()["cursor"]}
    finally:
        if live is not None:
            live.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",default="data/synora.db")
    parser.add_argument("--config",required=True,help="Operator JSON config; contains env variable names, not secrets")
    parser.add_argument("--consumer",default=CONSUMER,choices=[CONSUMER])
    parser.add_argument("--initialize",action="store_true",help="Record current event tail and configuration; never call a model")
    parser.add_argument("--follow",action="store_true")
    parser.add_argument("--max-events",type=int,default=20)
    parser.add_argument("--allow-network",action="store_true")
    parser.add_argument("--live-grant",help="Root-controlled shared API authorization marker")
    parser.add_argument("--structured-host",help="Protected reviewed structured host policy")
    parser.add_argument("--fresh-release",help="Separately approved fresh installation release decision")
    parser.add_argument("--model-setup-dir",help="Independent owner configuration directory")
    parser.add_argument("--allow-native-network",action="store_true",help="Explicit independent native inference opt-in")
    commands=parser.add_mutually_exclusive_group()
    commands.add_argument("--feedback-request",help="Trusted JSON file: persist one approved feedback event, no inference")
    commands.add_argument("--feedback-status",type=int,metavar="EVENT_SEQ",help="Report specific private feedback delivery status, no inference")
    commands.add_argument("--feedback-observation",type=int,metavar="EVENT_SEQ",
                          help="Trusted producer: admit one persisted observation, no inference")
    parser.add_argument("--observation-policy",help="Explicit trusted JSON admission policy")
    commands.add_argument("--capture-chat-observation",type=int,metavar="CHAT_EVENT_SEQ",
                          help="Persist one explicitly selected human message; no inference")
    parser.add_argument("--chat-observation-policy",help="Opt-in trusted source policy; only drains explicitly captured events")
    commands.add_argument("--reset-chat-cognition",metavar="REQUEST_KEY",
                          help="Offline trusted reset; retain audit history, start from new messages")
    args=parser.parse_args()
    if (args.capture_chat_observation is not None or args.reset_chat_cognition is not None) and not args.chat_observation_policy:
        parser.error("chat observation capture requires explicit policy")
    if args.chat_observation_policy and args.initialize:
        parser.error("source policy requires existing activation")
    if (args.feedback_observation is None)!=(args.observation_policy is None):
        parser.error("observation event and policy are required together")
    if (args.feedback_request or args.feedback_status is not None or args.feedback_observation is not None or args.capture_chat_observation is not None or args.reset_chat_cognition is not None) and (args.initialize or args.follow):
        parser.error("feedback administration cannot initialize or follow")
    if args.fresh_release and not args.structured_host:
        parser.error("fresh release requires explicit structured host")
    if args.structured_host:
        if (not args.live_grant or not args.model_setup_dir or not args.allow_network
            or args.initialize or args.chat_observation_policy or args.feedback_request
            or args.feedback_status is not None or args.feedback_observation is not None
            or args.capture_chat_observation is not None or args.reset_chat_cognition is not None):
            parser.error("structured host requires existing live activation and independent owner setup; no legacy administration")
    elif args.model_setup_dir or args.allow_native_network:
        parser.error("independent options require structured host")
    if args.max_events<1:
        parser.error("max-events must be positive")
    # Hold a shared process fence before loading the config, through shutdown.
    # Offline migration needs exclusive access, including after a lease expires.
    with activation_lock(args.db,exclusive=args.reset_chat_cognition is not None):
        run_configured(args,parser)

def read_source_policy(filename,*,protected):
    path=Path(filename)
    if protected:
        if not path.is_absolute():
            raise PermissionError("absolute operator source policy required")
        for parent in path.parents:
            info=parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise PermissionError("root-controlled source policy directory required")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>32768:
            raise ValueError("bounded source policy file required")
        if protected and (info.st_uid!=0 or info.st_mode&0o022 or info.st_nlink!=1):
            raise PermissionError("root-controlled source policy required")
        raw=f.read(32769)
        if len(raw)>32768:
            raise ValueError("source policy too large")
    return json.loads(raw)

def run_configured(args,parser):
    structured=getattr(args,"structured_host",None)
    if structured:
        config=read_source_policy(args.config,protected=True)
        if set(config)!={"providers","bindings","cognition"}:
            parser.error("structured host cannot run legacy feedback")
    else:
        with Path(args.config).open(encoding="utf-8") as f:
            config=json.load(f)
    store=Store(args.db)
    shared=any(p.get("kind")=="shared" for p in config["providers"].values())
    if shared and (not args.live_grant or "cognition" not in config):
        parser.error("shared worker requires live grant and private cognition configuration")
    live=None
    if args.live_grant:
        from .chat_live import LiveChat
        live=LiveChat(store,config,args.live_grant)
    router=configure(Chat(store),config,allow_network=args.allow_network,live=live)
    consumer=EventConsumer(store,args.consumer)
    activation=Activation(store)
    if args.initialize:
        if args.follow:
            parser.error("--initialize cannot follow events")
        print(json.dumps(activation.initialize(consumer,config)),flush=True)
        return
    activation.require(consumer,config)
    native_release=None
    if structured:
        from .structured_startup import StructuredHost
        from .model_setup import ModelSetup
        setup=ModelSetup.from_directory(args.model_setup_dir)
        if getattr(args,"fresh_release",None):
            from .fresh_structured_startup import FreshStructuredHost
            host=FreshStructuredHost(router.chat,config,live,setup,structured,args.fresh_release)
        else:
            host=StructuredHost(router.chat,config,live,setup,structured)
        native_release=host.bind_worker(router)
    if args.chat_observation_policy:
        from .chat_observation import ChatObservationQueue
        if getattr(router,"feedback",None) is None:
            parser.error("chat observation requires activated feedback")
        from .chat_choices import ChatChoices
        policy=read_source_policy(args.chat_observation_policy,protected=shared)
        if any(item["id"]==policy["target"] for rooms in router.private.selection.values()
               for blocks in rooms.values() for item in blocks):
            parser.error("dynamic target cannot also be a static chat context")
        choices=ChatChoices(router.chat,policy,router.feedback.identity)
        router.chat_observations=ChatObservationQueue(router.chat,router.feedback,policy,choices=choices)
        router.private.context_reader=router.chat_observations.chat_context
        from .chat_autonomy import Autonomy
        router.autonomy=Autonomy(choices)
        choices.autonomy=router.autonomy
        router.private.autonomy=router.autonomy
        if live is not None:
            live.source_policy=choices.policy_hash
            live.autonomy_capable=True
    if args.reset_chat_cognition is not None:
        print(json.dumps(router.chat_observations.reset(args.reset_chat_cognition)),flush=True)
        return
    if args.capture_chat_observation is not None:
        print(json.dumps(router.chat_observations.capture(args.capture_chat_observation)),flush=True)
        return
    if args.feedback_request or args.feedback_status is not None or args.feedback_observation is not None:
        feedback=getattr(router,"feedback",None)
        if feedback is None:
            parser.error("feedback is not explicitly configured")
        if args.feedback_status is not None:
            print(json.dumps(feedback.status(args.feedback_status)),flush=True)
        elif args.feedback_observation is not None:
            from .observation_admission import ObservationAdmission
            with Path(args.observation_policy).open(encoding="utf-8") as f:
                policy=json.load(f)
            print(json.dumps(ObservationAdmission(feedback,policy).admit(args.feedback_observation)),flush=True)
        else:
            with Path(args.feedback_request).open(encoding="utf-8") as f:
                request=json.load(f)
            print(json.dumps({"event_seq":feedback.schedule(request)}),flush=True)
        return
    async def run():
        stop=asyncio.Event()
        loop=asyncio.get_running_loop()
        for sig in (signal.SIGINT,signal.SIGTERM):
            loop.add_signal_handler(sig,stop.set)
        try:
            result=await serve(consumer,router,follow=args.follow,max_events=args.max_events,stop=stop,live=live,
                               native_release=native_release,allow_native_network=getattr(args,"allow_native_network",False))
            print(json.dumps(result),flush=True)
            return 2 if result["state"]=="uncertain" else 0
        except Exception:
            # A provider error may contain private data. Report only fixed diagnostic text.
            print('{"state":"execution_failed","action":"inspect durable receipts; do not blindly retry"}',flush=True)
            return 2
    raise SystemExit(asyncio.run(run()))

if __name__=="__main__":
    main()
