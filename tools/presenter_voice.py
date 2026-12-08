"""The presenter's voice for one spec, on a plain CPU runner, checked before any GPU time is spent.

    python tools/presenter_voice.py specs-presenter/<slug>/<id>.json      -> voice-out/<id>/line_XX.wav, voice.json

1. The presenter's own voice sample (presenter/voices/<key>.wav): made once with Kokoro (an American female voice per
   persona) and reused by every later video of that presenter, so she always sounds the same.
2. Every line spoken by Chatterbox, cloned from that sample (more expressive than the sample itself).
3. Gates on every line: a female pitch, the words understood by a speech recogniser. A line that fails is spoken
   again with another seed (the best of the tries is kept); then its tempo is nudged toward PACE (pitch kept).
4. Only a sliver of silence around each line: the reference ads talk without pauses.

Engines (persona voice.engine, or VOICE_ENGINE):
  qwen        Qwen3-TTS (Apache-2.0). Her voice is designed once from a written description (VoiceDesign 1.7B) and every line
              is cloned from that clip (Base 1.7B). Sounds like a person talking to her phone, not a narrator (Doruk, 8 Dec:
              the Chatterbox voice cloned from a Kokoro sample "sounded very AI").
  chatterbox  the first engine: Chatterbox cloned from a Kokoro sample.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import sys

import numpy as np
import soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACE = 3.9             # words per second, the pace of the Muse creator ad Doruk picked (measured 3.93)
MIN_F0 = 175.0         # median pitch in Hz; below it the voice reads as male
MAX_SEC = 6.2          # EchoMimic makes at most 161 frames (6.4 s) per clip
SAMPLE_TEXT = ("Okay, so I have to show you something, because this honestly made my morning. "
               "You open it, you tap once, and it just works. Isn't that kind of amazing? I really think you'll love it.")


def f0_median(y: np.ndarray, sr: int) -> float:
    if sr != 16000:
        y = np.interp(np.linspace(0, len(y), int(len(y) * 16000 / sr), endpoint=False), np.arange(len(y)), y)
        sr = 16000
    fs = []
    for s in range(0, len(y) - 640, 160):
        fr = y[s:s + 640] * np.hanning(640)
        if np.sqrt(np.mean(fr ** 2)) < 0.02:
            continue
        ac = np.correlate(fr, fr, "full")[639:]
        lo, hi = sr // 400, sr // 70
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.4 * ac[0]:
            fs.append(sr / k)
    return float(np.median(fs)) if fs else 0.0


def trim(y: np.ndarray, sr: int, thr: float = 0.012) -> np.ndarray:
    env = np.convolve(np.abs(y), np.ones(int(sr * 0.02)) / int(sr * 0.02), "same")
    idx = np.where(env > thr)[0]
    if not len(idx):
        return y
    a = max(0, idx[0] - int(0.04 * sr))
    b = min(len(y), idx[-1] + int(0.08 * sr))
    return y[a:b]


def bare(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def make_sample(path: str, kokoro_voice: str) -> None:
    from kokoro import KPipeline

    pipe = KPipeline(lang_code="a")
    parts = [r.audio.cpu().numpy() if hasattr(r.audio, "cpu") else np.asarray(r.audio) for r in pipe(SAMPLE_TEXT, voice=kokoro_voice, speed=1.05)]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sf.write(path, np.concatenate(parts).astype(np.float32), 24000, subtype="PCM_16")
    print("voice sample made with", kokoro_voice, flush=True)


QWEN_SAMPLE_TEXT = ("Okay wait, I have to show you this, because it honestly changed my whole morning. "
                    "Like, I open it, I tap one thing, and it just... works? I'm kind of obsessed, not gonna lie.")
QWEN_DESIGN = ("A 25 year old American woman filming a casual video on her phone for her followers. Bright, warm, genuinely "
               "excited and smiling while she talks, quick conversational pace, natural breaths and small laughs, relaxed "
               "everyday intonation with real ups and downs. Close to the microphone, a little informal, not a narrator, "
               "not an announcer, not reading a script.")


class QwenVoice:
    """Designed once per presenter, cloned for every line, all on the CPU."""

    def __init__(self, key: str, v: dict):
        import torch
        from qwen_tts import Qwen3TTSModel

        self.torch = torch
        vdir = os.path.join(ROOT, "presenter", "voices")
        sample = os.path.join(vdir, f"{key}-qwen.wav")
        if not os.path.exists(sample):
            torch.manual_seed(int(v.get("seed", 11)))
            design = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", device_map="cpu", dtype=torch.float32)
            wavs, sr = design.generate_voice_design(text=QWEN_SAMPLE_TEXT, language="English", instruct=v.get("design", QWEN_DESIGN))
            os.makedirs(vdir, exist_ok=True)
            sf.write(sample, np.asarray(wavs[0], dtype=np.float32), sr, subtype="PCM_16")
            del design
            import gc
            gc.collect()
            print("voice designed:", sample, flush=True)
        self.sample = sample
        self.model = Qwen3TTSModel.from_pretrained(v.get("qwen_base", "Qwen/Qwen3-TTS-12Hz-1.7B-Base"), device_map="cpu", dtype=torch.float32)
        self.prompt = self.model.create_voice_clone_prompt(ref_audio=sample, ref_text=QWEN_SAMPLE_TEXT, x_vector_only_mode=False)
        self.sr = 24000

    def __call__(self, text: str, seed: int) -> tuple[np.ndarray, int]:
        self.torch.manual_seed(seed)
        wavs, sr = self.model.generate_voice_clone(text=text, language="English", voice_clone_prompt=self.prompt)
        self.sr = sr
        return np.asarray(wavs[0], dtype=np.float32), sr


class ChatterboxVoice:
    def __init__(self, key: str, v: dict):
        sample = os.path.join(ROOT, "presenter", "voices", f"{key}.wav")
        if not os.path.exists(sample):
            make_sample(sample, v.get("kokoro", "af_heart"))
        import perth
        if getattr(perth, "PerthImplicitWatermarker", None) is None:
            perth.PerthImplicitWatermarker = perth.DummyWatermarker
        import torch
        from chatterbox.tts import ChatterboxTTS

        self.torch, self.v, self.sample = torch, v, sample
        self.tts = ChatterboxTTS.from_pretrained(device="cpu")

    def __call__(self, text: str, seed: int) -> tuple[np.ndarray, int]:
        self.torch.manual_seed(seed)
        wav = self.tts.generate(text, audio_prompt_path=self.sample, exaggeration=float(self.v.get("exaggeration", 0.55)),
                                cfg_weight=float(self.v.get("cfg_weight", 0.45)))
        return wav.squeeze(0).cpu().numpy().astype(np.float32), self.tts.sr


def done_before(spec: dict, engine: str) -> bool:
    """The voice of this exact script with this engine was made and checked already (a finished step never runs twice)."""
    f = os.path.join(ROOT, "voice-out", spec["id"], "voice.json")
    if not os.path.exists(f):
        return False
    r = json.load(open(f, encoding="utf-8"))
    return r.get("engine") == engine and r.get("texts") == [l["text"] for l in spec["lines"]]


def main(path: str) -> None:
    spec = json.load(open(path, encoding="utf-8"))
    if done_before(spec, os.environ.get("VOICE_ENGINE") or "qwen"):
        print("voice already made for this script, kept")
        return
    personas = json.load(open(os.path.join(ROOT, "presenter", "personas.json"), encoding="utf-8"))
    p = personas[spec["app"]]
    v = p.get("voice", {})
    engine = os.environ.get("VOICE_ENGINE") or v.get("engine", "qwen")
    import torch
    from faster_whisper import WhisperModel

    torch.set_num_threads(os.cpu_count() or 4)
    speak = QwenVoice(p["key"], v) if engine == "qwen" else ChatterboxVoice(p["key"], v)
    sample = speak.sample
    print("engine:", engine, flush=True)
    asr = WhisperModel("small.en", device="cpu", compute_type="int8")
    out = os.path.join(ROOT, "voice-out", spec["id"])
    os.makedirs(out, exist_ok=True)
    report = {"id": spec["id"], "engine": engine, "texts": [l["text"] for l in spec["lines"]], "sample": os.path.relpath(sample, ROOT).replace(os.sep, "/"), "lines": []}
    for i, line in enumerate(spec["lines"]):
        text = line["text"]
        n_words = len(text.split())
        best = None
        for attempt in range(3):
            y, sr = speak(text, int(v.get("seed", 11)) + 100 * attempt + i)
            y = trim(y, sr)
            sec = len(y) / sr
            f0 = f0_median(y, sr)
            tmp = os.path.join(out, "try.wav")
            sf.write(tmp, y, sr)
            segs, _ = asr.transcribe(tmp, language="en", vad_filter=False)
            heard = " ".join(s.text for s in segs)
            match = difflib.SequenceMatcher(a=[bare(w) for w in heard.split()], b=[bare(w) for w in text.split()]).ratio()
            score = match + (0.3 if f0 >= MIN_F0 else 0)
            row = {"engine": engine, "try": attempt + 1, "sec": round(sec, 2), "f0": round(f0, 1), "wps": round(n_words / sec, 2),
                   "match": round(match, 2), "heard": heard.strip()}
            print(f"line {i}: {row}", flush=True)
            if best is None or score > best[0]:
                best = (score, y, row, sr)
            if f0 >= MIN_F0 and match >= 0.85:
                break
        _, y, row, sr = best
        if row["f0"] < MIN_F0 or row["match"] < 0.7:
            sys.exit(f"line {i} failed the voice gates after 3 tries: {row}")
        raw = os.path.join(out, "raw.wav")
        dst = os.path.join(out, f"line_{i:02d}.wav")
        sf.write(raw, y, sr)
        wps = n_words / (len(y) / sr)
        # toward the reference pace, within what still sounds natural (a real voice sped up past ~10 % sounds processed)
        tempo = max(0.92, min(1.10 if engine == "qwen" else 1.18, PACE / wps))
        tempo = max(tempo, min(1.25, (len(y) / sr) / (MAX_SEC - 0.25)))   # and short enough for one clip
        # breath before and after; 16 kHz mono is what EchoMimic's audio encoder reads anyway, keep 24 kHz for quality
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-af",
                        f"atempo={tempo:.3f},adelay=60|60,apad=pad_dur=0.12", "-ar", "24000", "-ac", "1", dst], check=True)
        sec = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", dst]).decode())
        if sec > MAX_SEC:
            sys.exit(f"line {i} is {sec:.1f} s, longer than one clip can be ({MAX_SEC} s): shorten it")
        row.update(tempo=round(tempo, 3), final_sec=round(sec, 2), final_wps=round(n_words / (sec - 0.18), 2))
        report["lines"].append(row)
    for f in ("try.wav", "raw.wav"):
        if os.path.exists(os.path.join(out, f)):
            os.remove(os.path.join(out, f))
    # all lines in a row, to listen to the voice alone
    lst = os.path.join(out, "list.txt")
    open(lst, "w").write("".join(f"file '{os.path.abspath(os.path.join(out, f'line_{i:02d}.wav'))}'\n" for i in range(len(spec["lines"]))))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c:a", "libmp3lame", "-q:a", "3",
                    os.path.join(out, "voice-preview.mp3")], check=True)
    os.remove(lst)
    report["total_sec"] = round(sum(l["final_sec"] for l in report["lines"]), 2)
    json.dump(report, open(os.path.join(out, "voice.json"), "w"), indent=1)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
