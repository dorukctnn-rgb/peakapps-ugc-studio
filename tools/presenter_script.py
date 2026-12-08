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
HOOKS = [
    "a reaction hook: the presenter is surprised by what the app does ('wait, it does WHAT?')",
    "a problem hook: name the exact pain of the target user in their words, then show the fix",
    "a POV hook: 'POV: ...' a moment the target user knows well",
    "a challenge hook: 'stop doing X the hard way' then show the app",
]

SYSTEM = """You write 15-22 second vertical videos for TikTok, Reels and Shorts. A friendly, excited young woman (a
content creator, fictional) talks straight to the camera and shows a small mobile app, reacting to it like the best
creator ads: scroll-stopping first line, fast and energetic, casual spoken American English, contractions, short
sentences, real reactions ("wait", "okay", "no way", "look"), then the app screens, then a call to action.

Hard rules:
- 5 to 7 lines; each line at most 12 words; the first line at most 9 words; at most 70 words in total.
- She demonstrates and reacts; she must NOT claim to be a customer or a long-time user: no "I've been using",
  no "changed my life", no "my favorite", no reviews or stars, no prices paid.
- Only facts that the store description states; list each one under "claims" with an exact quote from the description.
  Never say free unless the description says it. No numbers that are not in the description.
- Never mention how anything was made: no AI, artificial, intelligence, algorithm, generated, GPT.
- No superlatives (best, #1, guaranteed), no hashtags, no emojis.
- The last line names the app and says to search for it on the App Store.
- "card": the store screenshot ("s1".."s6") shown while that line is spoken, matching what the line says; the first
  line has no card; use 3 to 4 different screenshots.
- "hot": 1 to 3 words copied exactly from the line, shown big in the brand colour.
Return only JSON: {"title": "...", "lines": [{"text": "...", "card": "s2" or null, "hot": ["..."]}], "claims": {"...": "exact quote"}}"""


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
        errs = check(spec, facts)
        for i, l in enumerate(spec.get("lines", [])):
            if TESTIMONIAL.search(l.get("text", "")):
                errs.append(f"line {i + 1} sounds like a customer testimonial: {TESTIMONIAL.search(l['text']).group(0)}")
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
