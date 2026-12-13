"""Apply only to the reviewed lab-6161c74 model_lab.py in isolated staging."""
import hashlib
import sys
from pathlib import Path

source = Path(sys.argv[1])
raw = source.read_bytes()
if hashlib.sha256(raw).hexdigest() != "34967b165685a81fcb3ec6166e5fcd05e1f4e6937eb9b6bc9c78273edf258a96":
    raise SystemExit("Unexpected original lab version")
text = raw.decode()
for old, new in [
    ("from typing import Literal", "from typing import Annotated, Literal"),
    ("settings, limit=100)", "settings, limit=1000)"),
    ('"SYNORA_LAB_DAILY_REQUESTS", "100"', '"SYNORA_LAB_DAILY_REQUESTS", "1000"'),
    ("len(trials) <= 8", "len(trials) <= 32"),
    ("expected 1–8 trials", "expected 1–32 trials"),
    ("> 16\n", "> 32\n"),
    ('"max_trials": 8', '"max_trials": 32'),
    ("run_experiment(trials: list[Trial])", "run_experiment(trials: Annotated[list[Trial], Field(min_length=1, max_length=32)])"),
    ("Queue 1–8 ordered trials", "Queue 1–32 ordered trials"),
]:
    if text.count(old) != 1:
        raise SystemExit("Unexpected source pattern")
    text = text.replace(old, new)
source.write_bytes(text.encode())
