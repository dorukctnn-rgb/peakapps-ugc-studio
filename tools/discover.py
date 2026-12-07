"""Finds our live App Store apps and stores, per app, the facts a script may use: the store description, the store
screenshots (real app screens), the icon and a brand colour taken from it.

    python tools/discover.py            -> apps/<slug>/facts.json, apps/<slug>/s1.jpg ..., apps/<slug>/icon.png
"""
from __future__ import annotations

import colorsys
import io
import json
import os
import re
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARTIST = 1871832214                    # the developer account on the App Store
SKIP = {6779541340}                    # Kopilot: frozen (Doruk, 4 Dec 2026), never promoted
UA = {"User-Agent": "Mozilla/5.0 (peakapps-ugc-studio)"}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def accent_of(png: bytes) -> str:
    """The most frequent saturated colour of the icon (white, black and greys left out)."""
    from PIL import Image

    im = Image.open(io.BytesIO(png)).convert("RGB").resize((64, 64))
    best: dict[tuple, int] = {}
    for r, g, b in im.getdata():
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if s < 0.35 or l < 0.18 or l > 0.85:
            continue
        key = (r // 24, g // 24, b // 24)
        best[key] = best.get(key, 0) + 1
    if not best:
        return "#D7FF1F"
    r, g, b = (c * 24 + 12 for c in max(best, key=best.get))
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    r, g, b = colorsys.hls_to_rgb(h, max(0.5, min(0.62, l)), max(0.7, s))   # bright enough to read on dark
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def slug_of(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.split(":")[0].lower()).strip("-")


def main() -> None:
    data = json.loads(get(f"https://itunes.apple.com/lookup?id={ARTIST}&entity=software&limit=200&country=us"))
    apps = [r for r in data["results"] if r.get("wrapperType") == "software" and r["trackId"] not in SKIP]
    index = []
    for r in apps:
        slug = slug_of(r["trackName"])
        d = os.path.join(ROOT, "apps", slug)
        os.makedirs(d, exist_ok=True)
        icon = get(r["artworkUrl512"])
        open(os.path.join(d, "icon.png"), "wb").write(icon)
        shots = []
        for i, u in enumerate(r.get("screenshotUrls", [])[:6], 1):
            p = os.path.join(d, f"s{i}.jpg")
            if not os.path.exists(p):
                open(p, "wb").write(get(u))
            shots.append(f"s{i}")
        facts = {
            "slug": slug, "name": r["trackName"].split(":")[0].strip(), "fullName": r["trackName"], "id": r["trackId"],
            "store": "App Store", "url": r["trackViewUrl"].split("?")[0], "genre": r.get("primaryGenreName"),
            "price": r.get("formattedPrice"), "description": r.get("description", ""), "shots": shots,
            "accent": accent_of(icon), "rating": r.get("averageUserRating"), "ratings": r.get("userRatingCount"),
        }
        json.dump(facts, open(os.path.join(d, "facts.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        index.append({"slug": slug, "name": facts["name"], "id": r["trackId"], "shots": len(shots), "accent": facts["accent"]})
        print(slug, facts["accent"], len(shots), "screens")
    json.dump(index, open(os.path.join(ROOT, "apps", "index.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
