"""One CPU-only ZipVoice job. No network, mailbox or model credentials."""
from pathlib import Path
import sys
import numpy as np
import sherpa_onnx as s
import soundfile as sf

root = Path(__file__).resolve().parent
model = root / "model"
cfg = s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(
    zipvoice=s.OfflineTtsZipvoiceModelConfig(
        tokens=str(model/"tokens.txt"), encoder=str(model/"text_encoder_int8.onnx"),
        decoder=str(model/"fm_decoder_int8.onnx"), lexicon=str(model/"lexicon.txt"),
        vocoder=str(model/"vocos_24khz.onnx")), num_threads=1))
if not cfg.validate():
    raise RuntimeError("invalid model")
tts = s.OfflineTts(cfg)
x, rate = sf.read(root/"reference.ogg", dtype="float32")
g = s.GenerationConfig()
g.reference_audio = x
g.reference_sample_rate = rate
g.reference_text = "靠近一点。嗯，这样刚好。你刚才是在听我说话, 还是在听我的声音?"
g.num_steps = 4
g.speed = 0.86
g.extra["min_char_in_sentence"] = "40"
text = sys.stdin.buffer.read(256).decode("utf-8").strip()
if not 1 <= len(text) <= 60:
    raise ValueError("length")
out = tts.generate(text, g)
y = np.asarray(out.samples)
if not (rate == out.sample_rate == 24000 and rate//3 < len(y) < rate*45
        and np.isfinite(y).all() and np.max(abs(y)) > 0.005):
    raise ValueError("invalid audio")
y = np.pad(y * (.84 / np.max(abs(y))), (4800, 12000))
sf.write(sys.argv[1], y, rate, subtype="PCM_16", format="WAV")
