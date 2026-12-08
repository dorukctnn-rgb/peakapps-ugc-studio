"""Makes the talking clips of one presenter spec on a GPU: Modal by default (BACKEND=modal), Kaggle as the free fallback.

    python tools/presenter_push.py specs-presenter/<slug>/<id>.json      -> kaggle-out/<id>/{clip_XX.mp4, persona.jpg, report.json}

Needs KAGGLE_USERNAME and KAGGLE_KEY (GitHub secrets). The kernel is private and is pushed as a new version each time.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def kaggle(*args: str, check: bool = True) -> str:
    r = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    print("kaggle", " ".join(args)[:120], "->", out[-400:], flush=True)
    if check and r.returncode != 0:
        raise RuntimeError(out[-600:])
    return out


def keep_face(out: str, saved: str) -> None:
    """The presenter's face is made once and reused by every later video of the app."""
    face = os.path.join(out, "persona.jpg")
    if not os.path.exists(saved) and os.path.exists(face):
        os.makedirs(os.path.dirname(saved), exist_ok=True)
        shutil.copy(face, saved)


def main(path: str) -> None:
    spec = json.load(open(path, encoding="utf-8"))
    personas = json.load(open(os.path.join(ROOT, "presenter", "personas.json"), encoding="utf-8"))
    p = personas[spec["app"]]
    repo = os.environ.get("GITHUB_REPOSITORY", "dorukctnn-rgb/peakapps-ugc-studio")
    saved = os.path.join(ROOT, "presenter", "faces", f"{p['key']}.jpg")
    url = p.get("url") or (f"https://raw.githubusercontent.com/{repo}/main/presenter/faces/{p['key']}.jpg" if os.path.exists(saved) else "")
    job = {"id": spec["id"], "lines": [{"text": l["text"]} for l in spec["lines"]],
           "persona": {"url": url, "prompt": p["prompt"], "negative": p.get("negative", ""), "seed": p.get("seed", 7)},
           "voice": p.get("voice", {}), "prompt": p.get("motion", "")}
    vdir = os.path.join(ROOT, "voice-out", spec["id"])
    if os.path.isdir(vdir):                                 # voices made and checked on the CPU runner (presenter_voice.py)
        base = f"https://github.com/{repo}/releases/download/voice-{spec['id']}"
        job["wavs"] = [f"{base}/line_{i:02d}.wav" for i in range(len(spec["lines"]))]
    for k in ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET", "KAGGLE_USERNAME", "KAGGLE_KEY"):
        if k in os.environ:                                   # a secret saved from PowerShell can start with a BOM
            os.environ[k] = os.environ[k].strip().lstrip("﻿")
    backend = os.environ.get("BACKEND", "modal")
    if backend == "colab":                                  # queue the job for the Colab notebook (presenter/colab.ipynb)
        os.makedirs(os.path.join(ROOT, "queue"), exist_ok=True)
        job.update(app=spec["app"], spec=os.path.relpath(path, ROOT).replace(os.sep, "/"))
        json.dump(job, open(os.path.join(ROOT, "queue", spec["id"] + ".json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print("QUEUED for Colab:", spec["id"])
        return
    if backend == "release":                                # the clips were made elsewhere (Colab) and uploaded as a release
        out = os.path.join(ROOT, "kaggle-out", spec["id"])
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        subprocess.run(["gh", "release", "download", "clips-" + spec["id"], "-D", out, "--clobber"], check=True)
        report = json.load(open(os.path.join(out, "report.json")))
        if not report.get("ok"):
            sys.exit("the clips release says the job did not finish well")
        keep_face(out, saved)
        print("CLIPS", sorted(f for f in os.listdir(out) if f.startswith("clip_")))
        return
    if backend == "modal":                                  # Modal: GPUs on demand, no queue (needs a card on the account)
        out = os.path.join(ROOT, "kaggle-out", spec["id"])
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        jf = os.path.join(out, "job.json")
        json.dump(job, open(jf, "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run(["modal", "run", os.path.join(ROOT, "presenter", "modal_job.py"), "--job", jf, "--out", out])
        rep = os.path.join(out, "report.json")
        report = json.load(open(rep)) if os.path.exists(rep) else {}
        print(json.dumps(report, indent=1)[:2000])
        if r.returncode != 0 or not report.get("ok"):
            sys.exit("modal job did not finish well")
        keep_face(out, saved)
        print("CLIPS", sorted(f for f in os.listdir(out) if f.startswith("clip_")))
        return
    user = os.environ["KAGGLE_USERNAME"]
    kdir = os.path.join(ROOT, "kaggle-push")
    shutil.rmtree(kdir, ignore_errors=True)
    os.makedirs(kdir)
    code = open(os.path.join(ROOT, "presenter", "kaggle_job.py"), encoding="utf-8").read()
    open(os.path.join(kdir, "job.py"), "w", encoding="utf-8").write(code.replace("__JOB_JSON__", json.dumps(job, ensure_ascii=False)))
    slug = f"ugc-presenter-{spec['app']}"          # one kernel per app, so apps can run side by side
    meta = {"id": f"{user}/{slug}", "title": slug, "code_file": "job.py", "language": "python", "kernel_type": "script",
            "is_private": "true", "enable_gpu": "true", "enable_tpu": "false", "enable_internet": "true",
            "machine_shape": os.environ.get("KAGGLE_MACHINE", "NvidiaTeslaT4"),
            "dataset_sources": [], "competition_sources": [], "kernel_sources": [], "model_sources": []}
    json.dump(meta, open(os.path.join(kdir, "kernel-metadata.json"), "w"), indent=1)
    try:
        kaggle("kernels", "push", "-p", kdir)
    except RuntimeError:
        meta.pop("machine_shape")                 # an older CLI or a rejected shape: the account's default GPU
        json.dump(meta, open(os.path.join(kdir, "kernel-metadata.json"), "w"), indent=1)
        kaggle("kernels", "push", "-p", kdir)
    time.sleep(60)
    deadline = time.time() + float(os.environ.get("KAGGLE_WAIT_HOURS", "5")) * 3600
    status = ""
    while time.time() < deadline:
        status = kaggle("kernels", "status", f"{user}/{slug}", check=False).lower()
        if any(s in status for s in ("complete", "error", "cancel")):
            break
        time.sleep(90)
    out = os.path.join(ROOT, "kaggle-out", spec["id"])
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    kaggle("kernels", "output", f"{user}/{slug}", "-p", out, check=False)
    rep = os.path.join(out, "report.json")
    report = json.load(open(rep)) if os.path.exists(rep) else {}
    print(json.dumps({k: report.get(k) for k in ("ok", "lines", "error")}, indent=1)[:4000])
    if "complete" not in status or not report.get("ok"):
        log = [f for f in os.listdir(out) if f.endswith(".log")]
        for f in log:
            print(open(os.path.join(out, f), encoding="utf-8", errors="replace").read()[-6000:])
        sys.exit(f"kaggle job did not finish well: {status}")
    keep_face(out, saved)
    print("CLIPS", sorted(f for f in os.listdir(out) if f.startswith("clip_")))


if __name__ == "__main__":
    main(sys.argv[1])
