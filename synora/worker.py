"""A bounded event runner. No automatic model calls or background loop."""
from .store import Conflict

class EventRunner:
    def __init__(self, consumer, handlers):
        self.consumer=consumer
        self.handlers=dict(handlers)

    async def step(self, lease_seconds=120):
        delivery=self.consumer.claim(lease_seconds)
        if delivery is None:
            return None
        event=delivery["event"]
        seq,ticket=event["seq"],delivery["ticket"]
        handler=self.handlers.get(event["topic"])
        try:
            receipt=await handler(event) if handler is not None else {"skipped":True}
            self.consumer.finish(seq,ticket,receipt)
        except BaseException:
            # No blind replay. A handler may already have affected external state.
            try:
                self.consumer.finish(seq,ticket,{"error":"handler outcome unconfirmed"},succeeded=False)
            except Conflict:
                pass
            raise
        return {"seq":seq,"receipt":receipt}
