"""Decode the six user-supplied WAVs to a separate disposable PCM folder using FFmpeg."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

NAMES = ("bee_buzzin.wav", "cognito-perceptu__buzzing-bee.wav", "robak__bumblebee.wav",
         "bumblebee.wav", "breviceps__bumblebee.wav", "kvgarlic__bee.wav")


def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    files = []
    for name in NAMES:
        exact = args.source/name
        numbered = args.source/(exact.stem + " (1).wav")
        matches = [p for p in (exact, numbered) if p.is_file()]
        if len(matches) > 1:
            parser.error(f"Ambiguous input for {name}. Supply only one version.")
        if matches:
            files.append((name, matches[0]))
    if not files:
        parser.error("No expected WAV inputs found")
    args.out.mkdir(exist_ok=False, parents=True)
    rows = []
    for name, src in files:
        target = args.out/name
        subprocess.run(["ffmpeg","-v","error","-nostdin","-n","-i",str(src.resolve()),"-map","0:a:0",
                        "-c:a","pcm_s16le",str(target.resolve())],check=True)
        with wave.open(str(target),"rb") as f:
            if f.getnframes() == 0:
                raise ValueError(f"{src} is empty")
            rows.append(dict(file=name,original=digest(src),pcm16=digest(target),
                             sample_rate=f.getframerate(),channels=f.getnchannels(),frames=f.getnframes()))
    (args.out/"manifest.json").write_text(json.dumps(rows,indent=2)+"\n")
    print(f"{len(files)}/6 files decoded to 16-bit PCM. Tests on these copies assess decoded signals only.")


if __name__ == "__main__":
    main()
