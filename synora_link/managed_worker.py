"""Load only owner-provisioned recipient credentials; idle until configured."""
import json
import os
import stat
import time
from pathlib import Path
from .production import CHAT_ORIGIN, CHAT_USER
from .recipient import APIError, ChatClient, Journal, LinkClient, Worker

def main():
    root=Path(os.environ["SYNORA_LINK_DATA"])
    config=root/"recipient.json"
    journal=Journal(root/"recipient-journal.sqlite3")
    worker=None
    last=None
    while True:
        try:
            if not config.is_file():
                worker=None;last=None
                time.sleep(3);continue
            s=config.stat()
            if not stat.S_ISREG(s.st_mode) or s.st_mode&0o077:
                raise PermissionError("private configuration required")
            signature=(s.st_ino,s.st_mtime_ns,s.st_size)
            if signature!=last or worker is None:
                data=json.loads(config.read_text())
                if (data.get("chat_origin")!=CHAT_ORIGIN or data.get("chat_username")!=CHAT_USER
                    or data.get("participant")!="yuexi" or data.get("senders")!=["mio","owner"]
                    or data.get("link_origin")!="http://127.0.0.1:18779"):
                    raise ValueError("unexpected recipient configuration")
                chat=ChatClient(CHAT_ORIGIN,CHAT_USER,data["chat_password"])
                chat.ensure_ready()
                worker=Worker(LinkClient(data["link_origin"],data["link_token"]),chat,journal,
                              participant="yuexi",senders=("mio","owner"))
                worker.check()
                last=signature
            worker.cycle()
        except (OSError,APIError,ValueError,PermissionError,KeyError):
            # Never log configuration, credentials, message text or raw errors.
            worker=None;last=None
            print("recipient temporarily unavailable",flush=True)
            time.sleep(60);continue
        time.sleep(3)
if __name__=="__main__":main()
