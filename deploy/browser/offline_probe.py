"""Fixed offline acceptance probe for the independent browser worker.

No user input, external navigation, exposed MCP port or production data.
Run only as the dedicated unprivileged service identity.
"""
import json
import os
import selectors
import signal
import subprocess
import tempfile
import time
from urllib.parse import quote

ROOT="/opt/synora-browser-worker"
MARKER="Synora dynamic fixture rendered"

def main():
    if os.geteuid()==0:
        raise PermissionError("browser worker must run unprivileged")
    with tempfile.TemporaryDirectory(prefix="synora-browser-") as home:
        env={"PATH":ROOT+"/bin:/usr/bin:/bin","HOME":home,"TMPDIR":home,"LANG":"C.UTF-8"}
        argv=[ROOT+"/bin/node",ROOT+"/mcp/node_modules/.bin/playwright-mcp",
              "--headless","--isolated","--browser","chrome","--sandbox",
              "--no-webmcp","--block-service-workers","--image-responses","omit"]
        proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,env=env,cwd=home,start_new_session=True)
        sel=selectors.DefaultSelector()
        sel.register(proc.stdout,selectors.EVENT_READ)
        buf=b""
        deadline=time.monotonic()+35
        def send(obj):
            proc.stdin.write((json.dumps(obj)+"\n").encode())
            proc.stdin.flush()
        def receive(ident):
            nonlocal buf
            while time.monotonic()<deadline:
                while b"\n" in buf:
                    line,buf=buf.split(b"\n",1)
                    obj=json.loads(line)
                    if obj.get("id")==ident:
                        if "error" in obj:raise RuntimeError("MCP protocol failure")
                        return obj["result"]
                if len(buf)>384000:raise ValueError("MCP response too large")
                if not sel.select(max(0,deadline-time.monotonic())):break
                chunk=os.read(proc.stdout.fileno(),16384)
                if not chunk:break
                buf+=chunk
            raise TimeoutError("MCP response unavailable")
        def call(ident,name,args):
            send({"jsonrpc":"2.0","id":ident,"method":"tools/call",
                  "params":{"name":name,"arguments":args}})
            result=receive(ident)
            if result.get("isError"):
                # Only diagnostic category, not raw browser launch args or paths.
                raise RuntimeError(name+" failed")
            return "\n".join(x.get("text","") for x in result.get("content",[]) if x.get("type")=="text")
        try:
            started=time.monotonic()
            send({"jsonrpc":"2.0","id":1,"method":"initialize","params":{
                "protocolVersion":"2025-03-26","capabilities":{},
                "clientInfo":{"name":"SynoraOfflineAcceptance","version":"1"}}})
            result=receive(1)
            assert result.get("serverInfo",{}).get("name")=="Playwright"
            send({"jsonrpc":"2.0","method":"notifications/initialized"})
            html=('<html><head><title>Offline acceptance</title></head><body>'
                  '<main id="result">Initial text</main><script>'
                  'document.getElementById("result").textContent="'+MARKER+'";'
                  '</script></body></html>')
            call(2,"browser_navigate",{"url":"data:text/html;charset=utf-8,"+quote(html,safe="")})
            snapshot=call(3,"browser_snapshot",{})
            if MARKER not in snapshot:raise RuntimeError("dynamic fixture text missing")
            call(4,"browser_close",{})
            print("OFFLINE_DYNAMIC_OK",round(time.monotonic()-started,2),"seconds",flush=True)
        finally:
            sel.close()
            if proc.poll() is None:
                os.killpg(proc.pid,signal.SIGTERM)
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL)
                    proc.wait()

if __name__=="__main__":main()
