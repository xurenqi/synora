"""Explicit UTF-8 document ingestion with exact source provenance."""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import os
import stat

class Knowledge:
    def __init__(self, store):
        self.store = store

    def import_text(self, path, *, actor="local", parent=None, max_bytes=2_000_000):
        """Trusted caller chooses a local file. Never follows a final symlink."""
        if type(max_bytes) is not int or not 1 <= max_bytes <= 16_000_000:
            raise ValueError("invalid document size bound")
        source = Path(path)
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise ValueError("regular file required")
            raw = file.read(max_bytes+1)
        if len(raw)>max_bytes:
            raise ValueError("document exceeds size bound")
        body = raw.decode("utf-8")
        return self.store.create("document",body,
            {"filename":source.name,"sha256":sha256(raw).hexdigest(),"size_bytes":len(raw),"encoding":"utf-8"},
            parent=parent,actor=actor)
