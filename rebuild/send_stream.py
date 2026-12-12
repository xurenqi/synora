"""Bounded same-POST streaming bridge; legacy JSON remains available."""
from __future__ import annotations
import json
import threading
from synora.runtime import reasoning_sink, _REASONING_CHARS
from synora.store import Conflict

MIME="application/x-ndjson"
# At most two streaming producers per process; other requests can use the
# existing JSON path. The stream holds a single latest snapshot, not a FIFO.
_slots=threading.BoundedSemaphore(2)

def frame(value):
    return (json.dumps(value,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf-8")

def stream_response(start,send):
    if not _slots.acquire(blocking=False):
        result=send()
        raw=json.dumps(result,ensure_ascii=False).encode("utf-8")
        start("200 OK",[("Content-Type","application/json; charset=utf-8"),("Content-Length",str(len(raw))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff")])
        return [raw]
    changed=threading.Condition()
    latest=None
    terminal=None
    detached=False
    def publish(slot,value):
        nonlocal latest
        if slot not in ("rebuild-chat","rebuild-chat-final") or not isinstance(value,str) or not value:
            return
        value=value[:_REASONING_CHARS]+("\n…（显示长度已达上限）" if len(value)>_REASONING_CHARS else "")
        with changed:
            if not detached:
                latest=(slot,value)
                changed.notify()
    def work():
        nonlocal terminal
        token=reasoning_sink.set(publish)
        try:
            result={"type":"result","result":send()}
        except PermissionError:result={"type":"error","status":403,"error":"operation not permitted"}
        except KeyError:result={"type":"error","status":404,"error":"not found"}
        except Conflict:result={"type":"error","status":409,"error":"pending or conflicting request"}
        except (ValueError,TypeError):result={"type":"error","status":400,"error":"invalid request"}
        except Exception:result={"type":"error","status":500,"error":"request failed"}
        finally:
            reasoning_sink.reset(token)
            with changed:
                terminal=locals().get("result",{"type":"error","status":500,"error":"request failed"})
                changed.notify_all()
            _slots.release()
    worker=threading.Thread(target=work,name="synora-send-stream",daemon=True)
    try:
        start("200 OK",[("Content-Type",MIME+"; charset=utf-8"),("Cache-Control","no-store, no-transform"),
                        ("X-Content-Type-Options","nosniff"),("X-Accel-Buffering","no"),("Referrer-Policy","no-referrer")])
        worker.start()
    except BaseException:
        _slots.release()
        raise
    def generate():
        nonlocal detached
        last=None
        try:
            yield frame({"type":"ready"})
            while True:
                with changed:
                    changed.wait_for(lambda:latest!=last or terminal is not None,timeout=10)
                    current,finished=latest,terminal
                if current is not None and current!=last:
                    slot,value=current
                    reset=last is None or last[0]!=slot or not value.startswith(last[1])
                    text=value if reset else value[len(last[1]):]
                    last=current
                    yield frame({"type":"reasoning","slot":slot,"reset":reset,"text":text})
                if finished is not None:
                    yield frame(finished)
                    return
                if current==last:
                    # Heartbeats keep idle proxy connections alive during ACE.
                    # No extra delay for incoming model fragments.
                    yield frame({"type":"heartbeat"})
        finally:
            with changed:
                detached=True
    return generate()
