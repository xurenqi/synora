import os,sys,subprocess,time,webbrowser,urllib.request
from pathlib import Path
import psutil
root=Path(sys.executable).resolve().parent.parent
os.chdir(root)
pid=Path('server.pid')
url='http://127.0.0.1:8199'
args=[sys.executable,'-s',str(root/'ComfyUI/main.py'),'--listen','127.0.0.1','--port','8199','--offline','--preview-method','latent2rgb','--enable-cors-header','http://127.0.0.1:8198','--disable-all-custom-nodes','--whitelist-custom-nodes','studio_assist','snapref','ComfyUI_IPAdapter_plus','--reserve-vram','1.0']
def current():
 try:
  p=psutil.Process(int(pid.read_text()))
  if p.cmdline()[:7]==args[:7]:return p
 except (OSError,ValueError,psutil.Error):pass
p=current()
if 'stop' in sys.argv:
 if p:
  import requests
  q=requests.get(url+'/queue',timeout=5).json()
  if q['queue_running'] or q['queue_pending']:sys.exit('Queue busy. Cancel or finish tasks first.')
  p.terminate()
  p.wait(15)
  pid.unlink()
 sys.exit()
if not p:
 with open('server.log','ab') as log:
  proc=subprocess.Popen(args,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP|subprocess.DETACHED_PROCESS,env=dict(os.environ,HF_HOME=str(root/'cache'),PYTHONUTF8='1'))
 pid.write_text(str(proc.pid))
for _ in range(240):
 if not current():sys.exit('Startup failed. Check server.log')
 try:
  urllib.request.urlopen(url+'/system_stats',timeout=2).close()
  if 'quiet' not in sys.argv:webbrowser.open(url)
  print(url)
  break
 except OSError:time.sleep(1)
else:sys.exit('Check server.log')

