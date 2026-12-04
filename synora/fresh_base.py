"""Prepare a genuinely new, inactive Synora data directory.

Trusted operator library only. No migration, credential import, activation,
release receipt, network access, service changes, or command-line entry.
An interrupted preparation is left intact for inspection, never overwritten.
"""
from pathlib import Path
import os
import stat

from .chat import Chat, text
from .store import Store
from .cognition import CognitiveSpaces
from .claim_application import KIND, EMPTY


def provision_fresh_base(root, *, human_name, ai_name, room_name,
                         approved, authorize):
    """Provision only fresh identities, a private room and an empty target.

    Approval here covers new local data creation only. Vocabulary review,
    authenticated Access binding, ordinary activation and structured release
    remain separate operations under their existing contracts.
    """
    human_name = text(human_name, 80)
    ai_name = text(ai_name, 80)
    room_name = text(room_name, 100)
    root = Path(root)
    if not root.is_absolute() or root.parent.resolve(strict=True) != root.parent:
        raise ValueError("absolute new directory under a resolved parent required")
    parent = root.parent.stat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid()
            or parent.st_mode & 0o022):
        raise PermissionError("operator-owned non-writable-by-others parent required")
    if approved is not True or not callable(authorize) or authorize() is not True:
        raise PermissionError("explicit fresh data preparation approval required")
    # Never reuse an existing directory, even if it is empty or a symlink.
    root.mkdir(mode=0o700, exist_ok=False)
    db_path = root / "chat.db"
    fd = os.open(db_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    chat = Chat(Store(db_path))
    human = chat.member(human_name)
    ai = chat.member(ai_name, "ai")
    room = chat.room(room_name, [human, ai])
    chat.claim_room(room, human)
    spaces = CognitiveSpaces(chat, root / "private")
    spaces.provision(ai)
    target = spaces.bind(ai, "fresh-base", writable=True).create(KIND, "", EMPTY)
    setup = root / "model-setup"
    setup.mkdir(mode=0o700)
    fd = os.open(setup / "owner.id", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as out:
        out.write(human + "\n")
    return {
        "state": "prepared_not_activated",
        "chat_db": str(db_path), "private_root": str(root / "private"),
        "model_setup_dir": str(setup), "human": human, "ai": ai,
        "room": room, "target": target["id"],
        "vocabulary_initialized": False, "release_authorized": False,
    }
