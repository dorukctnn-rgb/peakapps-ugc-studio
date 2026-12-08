"""Turns the Kaggle clips of one presenter spec into props.json for remotion/Presenter.tsx.

    python tools/presenter_build.py specs-presenter/<slug>/<id>.json

The clips play back to back (one per line, a jump cut between them). Word times come from faster-whisper on the clips'
own audio, spelled as the script spells them; pops for the words and whooshes for the screenshot cards go in sfx.wav.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build as B  # noqa: E402

ROOT = B.ROOT


def dur(path: str) -> float:
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).decode().strip())


def black_crop(path: str) -> str:
    """'crop=w:h:x:y,' when the clip carries a black band (cropdetect over its first frames), else ''."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf", "cropdetect=limit=24:round=2:reset=0", "-frames:v", "12", "-f", "null", "-"],
                       capture_output=True, text=True)
    found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr)
    if not found:
        return ""
    w, h, x, y = map(int, found[-1])
    W, H = map(int, subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                             "-of", "csv=p=0", path]).decode().strip().split(",")[:2])
    if w >= W - 4 and h >= H - 4:
        return ""
    print(f"{os.path.basename(path)}: cutting a black band, crop {w}x{h}+{x}+{y}")
    return f"crop={w}:{h}:{x}:{y},"


def bare(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def main(path: str) -> None:
    spec = json.load(open(path, encoding="utf-8"))
    sid = spec["id"]
    src = os.path.join(ROOT, "kaggle-out", sid)
    out = os.path.join(ROOT, "public", "build", sid)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    clips, lines, t = [], [], 0.0
    for i, l in enumerate(spec["lines"]):
        c = os.path.join(src, f"clip_{i:02d}.mp4")
        dst = os.path.join(out, f"clip_{i:02d}.mp4")
        # 30 fps, the frame scaled up for a 1080x1920 canvas (the canvas crops it), audio kept for the voice
        crop = black_crop(c)
        B.run(["ffmpeg", "-loglevel", "error", "-y", "-i", c, "-vf", crop + "scale=1080:-2:flags=lanczos,fps=30", "-c:v", "libx264",
               "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", dst])
        d = dur(dst)
        clips.append({"src": f"build/{sid}/clip_{i:02d}.mp4", "from": round(t, 3), "to": round(t + d, 3)})
        lines.append({"from": round(t, 3), "to": round(t + d, 3), "card": l.get("card"), "text": l["text"], "gesture": "idle"})
        t += d
    talk_end = t
    # the voice, all clips in a row
    lst = os.path.join(out, "list.txt")
    open(lst, "w").write("".join(f"file '{os.path.abspath(os.path.join(out, os.path.basename(c['src'])))}'\n" for c in clips))
    voice = os.path.join(out, "voice.wav")
    B.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-vn", "-ac", "1", "-ar", "16000", voice])
    from faster_whisper import WhisperModel

    model = WhisperModel("small.en", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(voice, word_timestamps=True, language="en", vad_filter=False)
    heard = [{"w": w.word.strip(), "t": float(w.start), "e": float(w.end)} for s in segs for w in (s.words or [])]
    words = []
    for i, l in enumerate(lines):
        mine = [h for h in heard if l["from"] - 0.05 <= h["t"] < l["to"]]
        script = spec["lines"][i]["text"].split()
        hot = {bare(h) for h in spec["lines"][i].get("hot", [])}
        sm = difflib.SequenceMatcher(a=[bare(h["w"]) for h in mine], b=[bare(w) for w in script], autojunk=False)
        times: dict[int, tuple[float, float]] = {}
        for a0, b0, n in sm.get_matching_blocks():
            for k in range(n):
                times[b0 + k] = (mine[a0 + k]["t"], mine[a0 + k]["e"])
        # words the recogniser missed or heard differently: spread between their known neighbours
        known = sorted(times)
        for j, w in enumerate(script):
            if j not in times:
                prev = max([k for k in known if k < j], default=None)
                nxt = min([k for k in known if k > j], default=None)
                a = times[prev][1] if prev is not None else l["from"] + 0.05
                b = times[nxt][0] if nxt is not None else l["to"] - 0.1
                span = [k for k in range(j, len(script)) if k not in times and (nxt is None or k < nxt)]
                step = max(0.05, (b - a) / (len(span) + 1))
                times[j] = (a + step * (span.index(j)), a + step * (span.index(j) + 1))
            words.append({"w": w, "t": round(times[j][0], 3), "e": round(times[j][1], 3), "line": i, "hot": bare(w) in hot})
    # screenshot cards
    clips_img = B.footage({"id": sid, "footage": spec["footage"]}, out)
    segments = B.segments(lines, clips_img, talk_end)
    seconds = talk_end + spec.get("end", {}).get("seconds", 2.6)
    n = int(seconds * B.MIX_SR)
    fx = np.zeros(n)

    def put(clip, at):
        i = int(at * B.MIX_SR)
        j = min(n, i + len(clip))
        if i < n:
            fx[i:j] += clip[: j - i]

    for w in words:
        put(B.tone(0.05, 1500 if w["hot"] else 1100, 700, 0.07 if w["hot"] else 0.025), w["t"])
    for s in segments:
        put(B.whoosh(0.32, 0.14), max(0.0, s["from"] - 0.12))
    sf.write(os.path.join(out, "sfx.wav"), np.stack([fx, fx], 1).astype(np.float32), B.MIX_SR, subtype="PCM_16")
    brand = dict(spec["brand"])
    shutil.copy(os.path.join(ROOT, brand["logo"]), os.path.join(out, "logo.png"))
    brand["logo"] = f"build/{sid}/logo.png"
    face = os.path.join(src, "persona.jpg")
    if os.path.exists(face):
        shutil.copy(face, os.path.join(out, "face.jpg"))
    props = {"id": sid, "fps": 30, "durationInFrames": int(round(seconds * 30)), "clips": clips, "words": words, "lines": lines,
             "segments": segments, "sfx": f"build/{sid}/sfx.wav", "brand": brand, "end": {"from": round(talk_end, 3)},
             "face": f"build/{sid}/face.jpg" if os.path.exists(face) else ""}
    json.dump(props, open(os.path.join(out, "props.json"), "w"), indent=1)
    print(f"{sid}: {seconds:.2f} s, {len(clips)} clips, {len(words)} words ({len(heard)} heard), {len(segments)} cards")


if __name__ == "__main__":
    main(sys.argv[1])
