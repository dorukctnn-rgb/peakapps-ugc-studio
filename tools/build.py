"""Builds everything one talking-character video needs before the Remotion render.

    python tools/build.py specs/<app>/<id>.json

Writes public/build/<id>/: voice.wav (the lines, spoken), mix.wav (voice + text pops + whooshes, -14 LUFS), the footage
clips the spec names, logo, and props.json (word times, mouth shapes, gestures, footage segments) for remotion/Talk.tsx.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
import soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FPS = 30
SR = 24000          # the voice model's rate
MIX_SR = 48000
GAP = 0.16          # silence between lines
PREROLL = 0.12


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def footage(spec: dict, out: str) -> dict:
    """Each named clip as a 30 fps H.264 file in the build folder; returns {name: {src, seconds}}."""
    res = {}
    for name, f in spec.get("footage", {}).items():
        dst = os.path.join(out, f"{name}.mp4")
        if f.get("image"):      # a store screenshot: a still clip the card can float
            run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", os.path.join(ROOT, f["image"]), "-t", "14",
                 "-vf", "scale=720:-2:flags=lanczos,fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18", "-preset", "fast",
                 "-tune", "stillimage", dst])
            res[name] = {"src": f"build/{spec['id']}/{name}.mp4", "seconds": 14.0, "aspect": aspect_of(dst)}
            continue
        src = f.get("file")
        if f.get("url"):
            cache = os.path.join(ROOT, ".cache")
            os.makedirs(cache, exist_ok=True)
            src = os.path.join(cache, re.sub(r"[^a-z0-9]+", "-", f["url"].lower()).strip("-")[-80:] + ".mp4")
            if not os.path.exists(src):
                run(["curl", "-sSL", "-A", "Mozilla/5.0", "-o", src, f["url"]])
        else:
            src = os.path.join(ROOT, src)
        cmd = ["ffmpeg", "-loglevel", "error", "-y"]
        if "in" in f:
            cmd += ["-ss", str(f["in"])]
        if "out" in f:
            cmd += ["-to", str(f["out"])]
        vf = "fps=30"
        if f.get("crop"):
            vf = f"crop={f['crop']}," + vf
        cmd += ["-i", src, "-an", "-vf", vf, "-c:v", "libx264", "-crf", "17", "-preset", "fast", "-pix_fmt", "yuv420p", dst]
        run(cmd)
        secs = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", dst]).decode().strip())
        res[name] = {"src": f"build/{spec['id']}/{name}.mp4", "seconds": secs, "aspect": aspect_of(dst)}
    return res


def aspect_of(path: str) -> float:
    w, h = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                    "-of", "csv=p=0", path]).decode().strip().split(",")[:2]
    return round(int(h) / int(w), 4)


def speak(spec: dict, out: str) -> tuple[np.ndarray, list[dict], list[dict]]:
    """All lines with the voice model; word start/end times from the model's own durations."""
    from kokoro import KPipeline

    pipe = KPipeline(lang_code="a")
    audio = [np.zeros(int(PREROLL * SR), np.float32)]
    t = PREROLL
    words, lines = [], []
    for i, line in enumerate(spec["lines"]):
        start = t
        hot = {h.lower() for h in line.get("hot", [])}
        for r in pipe(line["text"], voice=spec.get("voice", "af_heart"), speed=spec.get("speed", 1.0)):
            a = r.audio.cpu().numpy().astype(np.float32) if hasattr(r.audio, "cpu") else np.asarray(r.audio, np.float32)
            toks = list(r.tokens or [])
            # glue punctuation to the word before it: one caption word per spoken word
            merged: list[dict] = []
            for tk in toks:
                txt = tk.text
                if tk.start_ts is None:
                    continue
                if merged and not re.search(r"[A-Za-z0-9]", txt):
                    merged[-1]["w"] += txt
                    continue
                merged.append({"w": txt, "t": t + float(tk.start_ts), "e": t + float(tk.end_ts or tk.start_ts)})
            for m in merged:
                bare = re.sub(r"[^a-z0-9']", "", m["w"].lower())
                m.update(line=i, hot=bare in hot)
                words.append(m)
            audio.append(a)
            t += len(a) / SR
        lines.append({"from": round(start, 3), "to": round(t, 3), "gesture": line.get("gesture", "idle"),
                      "bg": line.get("bg"), "card": line.get("card"), "text": line["text"]})
        audio.append(np.zeros(int(GAP * SR), np.float32))
        t += GAP
    voice = np.concatenate(audio)
    sf.write(os.path.join(out, "voice.wav"), voice, SR, subtype="PCM_16")
    return voice, words, lines


def mouth(spec: dict, out: str) -> list[dict]:
    """Mouth shapes (A-H, X) from the voice with Rhubarb Lip Sync and the known text."""
    dialog = os.path.join(out, "dialog.txt")
    open(dialog, "w", encoding="utf-8").write("\n".join(l["text"] for l in spec["lines"]))
    rb = os.environ.get("RHUBARB", "rhubarb")
    js = os.path.join(out, "mouth.json")
    run([rb, "-q", "-f", "json", "--extendedShapes", "GHX", "-d", dialog, os.path.join(out, "voice.wav"), "-o", js])
    return [{"t": c["start"], "s": c["value"]} for c in json.load(open(js))["mouthCues"]]


def tone(dur: float, f0: float, f1: float, gain: float) -> np.ndarray:
    n = int(dur * MIX_SR)
    u = np.arange(n) / MIX_SR
    f = f0 * (f1 / f0) ** (u / dur)
    env = np.minimum(1, u / 0.004) * np.exp(-u / (dur / 4))
    return np.sin(2 * np.pi * np.cumsum(f) / MIX_SR) * env * gain


def whoosh(dur: float = 0.32, gain: float = 0.18) -> np.ndarray:
    n = int(dur * MIX_SR)
    x = np.random.default_rng(3).uniform(-1, 1, n)
    k = np.hanning(64)
    x = np.convolve(x, k / k.sum(), "same")
    u = np.arange(n) / n
    return x * np.sin(np.pi * u) ** 2 * gain


def mix(voice: np.ndarray, words: list[dict], segs: list[dict], seconds: float, out: str) -> None:
    n = int(seconds * MIX_SR)
    v = np.interp(np.arange(n) / MIX_SR, np.arange(len(voice)) / SR, voice, right=0)
    fx = np.zeros(n)

    def put(clip: np.ndarray, at: float) -> None:
        i = int(at * MIX_SR)
        j = min(n, i + len(clip))
        if i < n:
            fx[i:j] += clip[: j - i]

    for w in words:      # the pop of a word appearing on screen (louder for the key words)
        put(tone(0.05, 1500 if w["hot"] else 1100, 700, 0.09 if w["hot"] else 0.035), w["t"])
    for s in segs:
        put(whoosh(), max(0.0, s["from"] - 0.12))
    m = np.stack([v + fx, v + fx], 1).astype(np.float32)
    raw = os.path.join(out, "mix_raw.wav")
    sf.write(raw, m, MIX_SR, subtype="FLOAT")
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(MIX_SR),
         os.path.join(out, "mix.wav")])
    os.remove(raw)


def segments(lines: list[dict], clips: dict, end_at: float) -> list[dict]:
    """Consecutive lines that show the same clip become one segment, so the clip plays on without a jump."""
    segs: list[dict] = []
    for kind in ("bg", "card"):
        cur = None
        for ln in lines:
            name = ln.get(kind)
            if cur and name == cur["name"]:
                cur["to"] = ln["to"]
                continue
            if cur:
                segs.append(cur)
                cur = None
            if name:
                cur = {"kind": kind, "name": name, "src": clips[name]["src"], "aspect": clips[name]["aspect"], "from": ln["from"], "to": ln["to"]}
        if cur:
            segs.append(cur)
    segs.sort(key=lambda s: s["from"])
    cursor: dict[str, float] = {}
    for s in segs:   # a clip shown again later goes on where it stopped (and starts over when it would run out)
        s["to"] = min(s["to"] + GAP, end_at)
        dur = s["to"] - s["from"]
        start = cursor.get(s["name"], 0.0)
        if start + dur > clips[s["name"]]["seconds"]:
            start = 0.0
        s["startFrom"] = round(start, 3)
        cursor[s["name"]] = start + dur
    return segs


def main(path: str) -> None:
    spec = json.load(open(path, encoding="utf-8"))
    out = os.path.join(ROOT, "public", "build", spec["id"])
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    clips = footage(spec, out)
    voice, words, lines = speak(spec, out)
    talk_end = len(voice) / SR
    seconds = talk_end + spec.get("end", {}).get("seconds", 2.5)
    cues = mouth(spec, out)
    segs = segments(lines, clips, talk_end)
    mix(voice, words, segs, seconds, out)
    brand = dict(spec["brand"])
    logo = os.path.join(out, "logo" + os.path.splitext(brand["logo"])[1])
    shutil.copy(os.path.join(ROOT, brand["logo"]), logo)
    brand["logo"] = f"build/{spec['id']}/" + os.path.basename(logo)
    props = {
        "id": spec["id"], "fps": FPS, "durationInFrames": int(round(seconds * FPS)),
        "audio": f"build/{spec['id']}/mix.wav", "words": words, "lines": lines, "mouth": cues, "segments": segs,
        "brand": brand, "mascot": spec.get("mascot", {"kind": "skeleton", "color": brand["accent"]}),
        "end": {"from": round(talk_end, 3), "gesture": spec.get("end", {}).get("gesture", "cheer")},
    }
    json.dump(props, open(os.path.join(out, "props.json"), "w"), indent=1)
    print(f"{spec['id']}: {seconds:.2f} s, {len(words)} words, {len(cues)} mouth cues, {len(segs)} footage segments")


if __name__ == "__main__":
    main(sys.argv[1])
