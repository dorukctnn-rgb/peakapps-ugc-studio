"""Writes new talking-mascot specs for our apps, on GitHub Actions, with GitHub Models (no desktop, no paid key).

    python tools/write_specs.py [--per-app 1] [--max 12] [--only slug]

For every app in apps/index.json that has fewer than --per-app specs, the model gets the store description and the
store screenshots and returns a script in our format. A script is kept only if it passes check(): only facts from the
description, no wording about how it was made, short lines, a closing line that names the app and the store.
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://models.github.ai/inference/chat/completions"
MODEL = os.environ.get("SPEC_MODEL", "openai/gpt-4.1")
GESTURES = {"idle", "wave", "point", "shrug", "cheer", "squat"}
ACCESSORIES = ["none", "cap", "headphones", "glasses", "chef-hat", "owl-ears", "bow", "helmet", "beanie", "crown"]
VOICES = ["af_heart", "af_bella", "am_michael", "am_fenrir", "bf_emma", "am_puck"]
ANGLES = [
    "problem-solution story: the mascot names one painful everyday problem of the user in the first line, then shows how the app ends it",
    "POV skit: 'POV: you just ...' moment the target user knows, the mascot reacts and shows the screen that fixes it",
    "three quick things the app does that people do not expect, counted out loud (one, two, three)",
    "myth vs fact: the mascot busts one wrong belief about the task, then shows the app",
    "before/after: how the task feels without the app, then with it, one screen at a time",
]
BANNED = re.compile(r"\b(ai|a\.i\.|artificial|intelligen\w*|gpt|chatgpt|machine learning|neural|algorithm\w*|generated|"
                    r"best|#1|number one|guarantee\w*|100%|forever free|completely free|totally free|cheapest|\$)", re.I)

SYSTEM = """You write scripts for 15-25 second vertical videos (TikTok, Reels, Shorts) for small mobile apps.
The speaker is the app's own cartoon mascot, talking to the viewer in the first person, like Duolingo's owl or a
creator telling a short story: casual spoken American English, contractions, short punchy sentences, a little humour.
The style copies the best creator ads: a scroll-stopping first line about a real problem of the target user, then the
app screens that solve it, then a call to action. Each spoken word appears on screen as it is said, so lines must read
well as big captions.

Hard rules:
- 5 to 7 lines. Each line at most 12 words. The first line at most 9 words and it must hook (a problem, a POV, a bold
  surprising fact from the description). Total at most 70 words.
- Only facts that the store description states. Do not invent features, numbers, ratings, prices, awards or reviews.
  Never say free unless the description says it. List every fact you use under "claims" with an exact quote from the
  description.
- Never mention how the video, voice or app was made: no AI, artificial, intelligence, algorithm, generated, GPT.
- No superlatives like best, #1, guaranteed. No hashtags, no emojis.
- The last line names the app and says to search for it on the App Store, e.g. "Search Owlday on the App Store."
- Each line may show one store screenshot as a floating card ("card": "s1".."s6") that matches what the line says;
  look at the screenshots. Use 3 to 5 different screenshots. The first line has no card.
- "hot" lists 1 to 3 key words copied exactly from that line (they appear big in the brand colour).
- "gesture" per line: wave (greeting), point (at the screen card), shrug (problem, annoyance), cheer (result, CTA),
  idle, squat (only for exercise).
Return only JSON."""

SCHEMA = """{"title": "short internal title", "persona": "who the mascot is, one sentence",
 "accessory": one of %s, "voice": one of %s,
 "lines": [{"text": "...", "gesture": "...", "card": "s2" or null, "hot": ["..."]}],
 "claims": {"what the script says": "exact quote from the description"}}""" % (ACCESSORIES, VOICES)


def small_jpeg(path: str) -> str:
    from PIL import Image

    im = Image.open(path).convert("RGB")
    im.thumbnail((360, 780))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def ask(messages: list[dict]) -> dict:
    body = json.dumps({"model": MODEL, "messages": messages, "temperature": 0.85, "response_format": {"type": "json_object"}}).encode()
    req = urllib.request.Request(API, data=body, headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                                         "Content-Type": "application/json", "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                raw = r.read().decode("utf-8", "replace")
            try:
                content = json.loads(raw)["choices"][0]["message"]["content"] or ""
            except Exception:
                raise RuntimeError(f"models API answer is not JSON: {raw[:300]!r}")
            m = re.search(r"\{.*\}", content, re.S)          # tolerate ```json fences or text around the object
            if not m:
                raise RuntimeError(f"no JSON object in the answer: {content[:300]!r}")
            return json.loads(m.group(0))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                time.sleep(65)
                continue
            raise RuntimeError(f"models API {e.code}: {e.read()[:300]!r}")
    raise RuntimeError("models API: no answer")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("’", "'").replace("“", '"').replace("”", '"')).strip()


def check(spec: dict, facts: dict) -> list[str]:
    errs = []
    desc = norm(facts["description"])
    lines = spec.get("lines") or []
    if not 5 <= len(lines) <= 7:
        errs.append(f"{len(lines)} lines, need 5-7")
    words = 0
    for i, l in enumerate(lines):
        t = l.get("text", "")
        n = len(t.split())
        words += n
        if n > 12 or (i == 0 and n > 9):
            errs.append(f"line {i + 1} has {n} words")
        if BANNED.search(t):
            errs.append(f"line {i + 1} uses a banned word: {BANNED.search(t).group(0)}")
        for num in re.findall(r"\d[\d,.]*", t):
            if num.strip(".,") not in facts["description"]:
                errs.append(f"line {i + 1}: the number {num} is not in the description")
        if l.get("gesture") not in GESTURES:
            errs.append(f"line {i + 1}: gesture {l.get('gesture')!r}")
        c = l.get("card")
        if c and c not in facts["shots"]:
            errs.append(f"line {i + 1}: card {c!r} does not exist")
        for h in l.get("hot", []):
            if h.lower() not in t.lower():
                errs.append(f"line {i + 1}: hot word {h!r} is not in the line")
    if words > 70:
        errs.append(f"{words} words in total, at most 70")
    if lines and not (facts["name"].lower() in lines[-1].get("text", "").lower() and "app store" in lines[-1]["text"].lower()):
        errs.append("the last line must name the app and the App Store")
    if lines and lines[0].get("card"):
        errs.append("the first line has no card")
    for k, q in (spec.get("claims") or {}).items():
        if norm(q) not in desc:
            errs.append(f"claim quote not found in the description: {q[:80]!r}")
    if not spec.get("claims"):
        errs.append("no claims listed")
    if "free" in " ".join(l.get("text", "") for l in lines).lower() and "free" not in desc:
        errs.append("says free, the description does not")
    return errs


def write_one(facts: dict, n: int) -> str | None:
    slug = facts["slug"]
    angle = ANGLES[(n - 1) % len(ANGLES)]
    content = [{"type": "text", "text": f"App: {facts['fullName']} ({facts['genre']}). Angle for this video: {angle}.\n\n"
                                        f"Store description:\n{facts['description'][:3500]}\n\nScreenshots follow, in order "
                                        f"{', '.join(facts['shots'])}.\n\nReturn JSON in this shape:\n{SCHEMA}"}]
    for s in facts["shots"]:
        content.append({"type": "text", "text": f"Screenshot {s}:"})
        content.append({"type": "image_url", "image_url": {"url": small_jpeg(os.path.join(ROOT, 'apps', slug, s + '.jpg')), "detail": "low"}})
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]
    for attempt in range(3):
        spec = ask(messages)
        errs = check(spec, facts)
        if not errs:
            break
        print(f"  {slug} try {attempt + 1}: {errs}")
        messages += [{"role": "assistant", "content": json.dumps(spec)},
                     {"role": "user", "content": "Fix these problems and return the whole JSON again:\n- " + "\n- ".join(errs)}]
    else:
        print(f"  {slug}: gave up")
        return None
    sid = f"{slug}-talk-{n:02d}"
    out = {
        "id": sid, "app": slug, "title": spec.get("title", ""), "angle": angle.split(":")[0],
        "voice": spec.get("voice") if spec.get("voice") in VOICES else "af_heart", "speed": 1.05,
        "brand": {"accent": facts["accent"], "bg": "#0B0B0F", "logo": f"apps/{slug}/icon.png", "logoKind": "icon",
                  "name": facts["name"], "cta": "DOWNLOAD", "url": f"Search “{facts['name']}” on the App Store"},
        "mascot": {"kind": "buddy", "color": facts["accent"],
                   "accessory": spec.get("accessory") if spec.get("accessory") in ACCESSORIES else "none",
                   "persona": spec.get("persona", "")},
        "footage": {s: {"image": f"apps/{slug}/{s}.jpg"} for s in facts["shots"]},
        "lines": [{k: v for k, v in l.items() if k in ("text", "gesture", "card", "hot")} for l in spec["lines"]],
        "end": {"seconds": 2.6, "gesture": "cheer"},
        "claims": spec.get("claims", {}),
        "source": {"store": facts["url"], "writer": MODEL},
    }
    os.makedirs(os.path.join(ROOT, "specs", slug), exist_ok=True)
    path = os.path.join(ROOT, "specs", slug, sid + ".json")
    json.dump(out, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"  wrote {path}")
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-app", type=int, default=1)
    ap.add_argument("--max", type=int, default=12)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    made = 0
    for app in json.load(open(os.path.join(ROOT, "apps", "index.json"))):
        if a.only and app["slug"] != a.only:
            continue
        facts = json.load(open(os.path.join(ROOT, "apps", app["slug"], "facts.json"), encoding="utf-8"))
        have = len([f for f in os.listdir(os.path.join(ROOT, "specs", app["slug"]))]) if os.path.isdir(os.path.join(ROOT, "specs", app["slug"])) else 0
        while have < a.per_app and made < a.max:
            have += 1
            try:
                if write_one(facts, have):
                    made += 1
            except Exception as e:      # one app failing must not stop the others
                print(f"  {app['slug']}: {e}")
                break
    print(f"new specs: {made}")
    if made == 0 and not a.only:
        sys.exit(0)


if __name__ == "__main__":
    main()
