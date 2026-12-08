"""Writes one presenter video script for an app with Gemini (free AI Studio key), checked against the store text.

    python tools/presenter_script.py <slug> [--n 1]      -> specs-presenter/<slug>/<slug>-p-NN.json

The presenter is a fictional creator who shows the app on camera and reacts to it. She never claims to be a customer
or a long-time user (no testimonial); every fact comes from the App Store description; nothing says how it was made.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from write_specs import BANNED, check  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
TESTIMONIAL = re.compile(r"(i've been using|i have been using|been using it for|changed my life|my favorite app|i use it every|"
                         r"i swear by|five stars|5 stars|best app|i paid|my subscription|after \d+ (days|weeks|months))", re.I)
# The format is copied from the reference ads Doruk chose (marketing/ugc/_work/refs, measured 8 Dec 2026): the Muse
# creator ad (33.8 s, 3.9 words/s, a cut every 1.4 s, speech from frame 0) and the Nex/Sonic creator ad (2.9 words/s).
HOOKS = [
    "a pain hook like the Muse ad ('I have over 40 save folders on Instagram and I never opened a single one'): "
    "the target user's everyday problem said as a confession, concrete and a little funny",
    "a 'stop doing X the hard way' hook, then the app as the easy way",
    "a 'POV: you ...' hook about a moment the target user knows well, then the fix",
    "a reaction hook: 'okay, this app just did something I didn't expect', then the problem it solves",
]

SYSTEM = """You write a 28-34 second vertical creator ad (TikTok, Reels, Shorts) copying the structure of this proven
creator ad for the Muse app, line by line:
  "I have over 40 save folders on Instagram and I never opened a single one."      <- hook: concrete everyday pain
  "So, I use the new Muse app from Meta to actually fix it."                       <- the app named in line 2
  "You get to build your own personal agent inside Muse."                          <- what the app is, plainly
  "Hey Iris, my saves are scattered everywhere... pull them all into one place."  <- the demo, step by step, what
  "Then Iris asks me before touching anything. Once approved, Iris got to work."     you do and what the app does
  "Now every save folder lives in one dashboard."                                  <- the result
  "Muse keeps me updated and even flags the old ones I never went back to."        <- one more payoff detail
  "There's no more digging and searching. Muse just handles it."                   <- the relief
  "Download Muse from Meta and build your own agent today."                        <- call to action
A friendly, energetic young woman (a creator) talks fast and naturally to the camera, about 4 words per second, no
pauses, casual spoken American English with contractions.

Hard rules:
- 7 or 8 lines; each line 9 to 20 words (one or two short sentences); 95 to 125 words in total.
- Line 1 is the hook (no app name). Line 2 names the app. The middle lines walk through actually using the app, step by
  step, in the present tense ("I paste my script, hit record, and look, the text follows my voice"). Then the result and
  the relief. The last line: "Download <app name> on the App Store" plus one short reason.
- She demonstrates in the present tense; she must NOT claim past or long-term use or results: no "I've been using",
  "for months", "changed my life", "my favorite", no reviews or stars, no prices paid.
- Only app features the store description states; list each feature under "claims" with an exact quote from the
  description. Never say free unless the description says it. No numbers anywhere unless they are in the description.
- Never mention how anything was made: no AI, artificial, intelligence, algorithm, generated, GPT.
- No superlatives (best, #1, guaranteed), no hashtags, no emojis.
- "card": the store screenshot ("s1".."s6") floating next to her while that line is spoken, showing what the line
  describes. Line 1 has no card; demo and result lines have cards; use 3 to 5 different screenshots.
- "hot": 1 to 3 words copied exactly from the line (the key idea, the app name), shown huge in the brand colour.
Return only JSON: {"title": "...", "lines": [{"text": "...", "card": "s2" or null, "hot": ["..."]}],
"claims": {"...": "exact quote"}}"""

# write_specs.check is shared with the mascot videos (5-7 short lines); the presenter ads are longer
SHAPE = ("lines, need", " words in total", "has ", "the first line has no card", "the last line must name")


def presenter_check(spec: dict, facts: dict) -> list[str]:
    errs = [e for e in check(spec, facts) if not any(k in e for k in SHAPE)]
    lines = spec.get("lines") or []
    if not 7 <= len(lines) <= 8:
        errs.append(f"{len(lines)} lines, need 7-8")
    total = 0
    for i, l in enumerate(lines):
        n = len(l.get("text", "").split())
        total += n
        if not 8 <= n <= 20:
            errs.append(f"line {i + 1} has {n} words, need 9-20")
        if TESTIMONIAL.search(l.get("text", "")):
            errs.append(f"line {i + 1} sounds like a customer testimonial: {TESTIMONIAL.search(l['text']).group(0)}")
    if not 92 <= total <= 128:
        errs.append(f"{total} words in total, need 95-125")
    name = facts["name"].lower()
    if len(lines) > 1 and name not in lines[1].get("text", "").lower():
        errs.append("line 2 must name the app")
    if lines and not (name in lines[-1].get("text", "").lower() and "app store" in lines[-1]["text"].lower()):
        errs.append("the last line must say Download <app> on the App Store")
    if lines and lines[0].get("card"):
        errs.append("line 1 has no card")
    if len({l.get("card") for l in lines if l.get("card")}) < 3:
        errs.append("use at least 3 different screenshots")
    return errs


def b64(path: str) -> str:
    from PIL import Image

    im = Image.open(path).convert("RGB")
    im.thumbnail((400, 860))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=72)
    return base64.b64encode(buf.getvalue()).decode()


def gemini(contents: list[dict]) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body = json.dumps({"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
                       "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"}}).encode()
    req = urllib.request.Request(url, data=body, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip().lstrip("﻿"), "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.loads(r.read())
            text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            return json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 3:
                time.sleep(40)
                continue
            raise RuntimeError(f"Gemini {e.code}: {e.read()[:300]!r}")
    raise RuntimeError("Gemini: no answer")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--n", type=int, default=1, help="number of the video (picks the hook)")
    a = ap.parse_args()
    facts = json.load(open(os.path.join(ROOT, "apps", a.slug, "facts.json"), encoding="utf-8"))
    hook = HOOKS[(a.n - 1) % len(HOOKS)]
    parts = [{"text": f"App: {facts['fullName']} ({facts['genre']}). Hook for this video: {hook}.\n\nStore description:\n"
                      f"{facts['description'][:3500]}\n\nThe store screenshots follow, in order {', '.join(facts['shots'])}."}]
    for s in facts["shots"]:
        parts.append({"text": f"Screenshot {s}:"})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64(os.path.join(ROOT, "apps", a.slug, s + ".jpg"))}})
    contents = [{"role": "user", "parts": parts}]
    for attempt in range(4):
        spec = gemini(contents)
        for l in spec.get("lines", []):
            l["gesture"] = "idle"
        spec.setdefault("claims", {})
        errs = presenter_check(spec, facts)
        if not errs:
            break
        print(f"try {attempt + 1}: {errs}", flush=True)
        contents += [{"role": "model", "parts": [{"text": json.dumps(spec)}]},
                     {"role": "user", "parts": [{"text": "Fix these problems and return the whole JSON again:\n- " + "\n- ".join(errs)}]}]
    else:
        sys.exit("no valid script after 4 tries")
    sid = f"{a.slug}-p-{a.n:02d}"
    out = {"id": sid, "app": a.slug, "title": spec.get("title", ""), "hook": hook.split(":")[0],
           "brand": {"accent": facts["accent"], "bg": "#0B0B0F", "logo": f"apps/{a.slug}/icon.png", "logoKind": "icon",
                     "name": facts["name"], "cta": "DOWNLOAD", "url": f"Search “{facts['name']}” on the App Store"},
           "footage": {s: {"image": f"apps/{a.slug}/{s}.jpg"} for s in facts["shots"]},
           "lines": [{"text": l["text"], "card": l.get("card"), "hot": l.get("hot", [])} for l in spec["lines"]],
           "end": {"seconds": 2.6}, "claims": spec["claims"], "source": {"store": facts["url"], "writer": MODEL}}
    d = os.path.join(ROOT, "specs-presenter", a.slug)
    os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, sid + ".json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(json.dumps(out["lines"], ensure_ascii=False, indent=1))
    print("SPEC", os.path.join("specs-presenter", a.slug, sid + ".json"))


if __name__ == "__main__":
    main()
