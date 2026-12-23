"""Record the How to play lessons, for the Read aloud checkbox.

Makes one recording for each line the lessons can say, in web/static/voice/, using Kokoro (a free
text-to-speech model that runs on this computer). Run it after changing a lesson's words: it records
only the lines that are new, and removes recordings nothing uses. tests/test_tutorial.py checks
that no line is missing.

Get the two model files once, from
https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0
(kokoro-v1.0.int8.onnx and voices-v1.0.bin), into any folder outside the project. Then:

    uv run --with kokoro-onnx --with soundfile python tools/record_lessons.py path/to/that/folder
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from aggervation.web.tutorial import lines_to_read

VOICE = "af_heart"
OUT = ROOT / "src" / "aggervation" / "web" / "static" / "voice"
CARD_NAMES = {"A": "Ace", "J": "Jack", "Q": "Queen", "K": "King"}
GAP = 0.35  # seconds of quiet after each line


def as_spoken(line: str) -> str:
    """The line as it should be said: "play the K" is "play the King"."""
    return re.sub(r"\b(the) ([AJQK])$", lambda m: f"{m[1]} {CARD_NAMES[m[2]]}", line)


def file_name(line: str) -> str:
    """Named after the words and the voice, so a changed line gets a new file (and never a stale one)."""
    return hashlib.sha256(f"{VOICE}:{as_spoken(line)}".encode()).hexdigest()[:12] + ".mp3"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("models", type=Path, help="folder with kokoro-v1.0.int8.onnx and voices-v1.0.bin")
    ap.add_argument("--all", action="store_true", help="record every line again (browsers keep the old ones for a year: to change "
                    "how lines sound, change VOICE or file_name too)")
    args = ap.parse_args()

    import numpy as np
    import soundfile
    from kokoro_onnx import Kokoro

    kokoro = Kokoro(str(args.models / "kokoro-v1.0.int8.onnx"), str(args.models / "voices-v1.0.bin"))
    OUT.mkdir(exist_ok=True)
    files = {line: file_name(line) for line in lines_to_read()}
    for line, name in files.items():
        if (OUT / name).exists() and not args.all:
            continue
        sound, rate = kokoro.create(as_spoken(line), voice=VOICE, speed=1.0, lang="en-us")
        quiet = np.zeros(int(rate * GAP), dtype=sound.dtype)
        soundfile.write(OUT / name, np.concatenate([sound, quiet]), rate)
        print(f"{name}  {len(sound) / rate:5.1f}s  {as_spoken(line)}", flush=True)
    for old in OUT.glob("*.mp3"):
        if old.name not in files.values():
            old.unlink()
            print(f"{old.name}  removed: no line uses it")
    (OUT / "lines.json").write_text(json.dumps(files, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
