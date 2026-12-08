# The talking-clip job on Modal GPUs (no queue): the same three steps as kaggle_job.py.
#   modal run presenter/modal_job.py --job job.json --out kaggle-out/<id>
# face   : RealVisXL portrait (only when the presenter has no saved face yet)          L4
# voices : Chatterbox, one wav per line                                                T4
# talk   : EchoMimicV3-Flash, one half-body talking clip per line (832x480 portrait)    L4
# Model weights live on the Modal volume "ugc-models", so only the first run downloads them.
import json
import os

import modal

app = modal.App("ugc-presenter")
vol = modal.Volume.from_name("ugc-models", create_if_missing=True)
MOD = "/models"

em_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0")
    .pip_install("torch==2.5.1", "torchvision==0.20.1", "torchaudio==2.5.1", index_url="https://download.pytorch.org/whl/cu121")
    .pip_install("diffusers==0.31.0", "transformers==4.46.3", "accelerate", "einops", "omegaconf", "decord", "librosa",
                 "moviepy==2.2.1", "pyloudnorm", "ftfy", "func_timeout", "torchdiffeq", "torchsde", "tomesd", "sentencepiece",
                 "imageio[ffmpeg]", "safetensors", "timm", "opencv-python-headless", "scikit-image", "huggingface_hub",
                 "hf_transfer", "numpy<2", "Pillow")
    .run_commands("git clone --depth 1 https://github.com/antgroup/echomimic_v3 /opt/echomimic_v3")
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "1", "HF_HOME": f"{MOD}/hf"})
)
tts_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg")
    .pip_install("chatterbox-tts", "setuptools<81", "peft")
    .env({"HF_HOME": f"{MOD}/hf"})
)


@app.function(image=em_image, gpu="L4", volumes={MOD: vol}, timeout=1200)
def face(prompt: str, negative: str, seed: int) -> bytes:
    import io

    import torch
    from diffusers import StableDiffusionXLPipeline

    pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V5.0", torch_dtype=torch.float16, variant="fp16").to("cuda")
    img = pipe(prompt=prompt, negative_prompt=negative, width=832, height=1216, num_inference_steps=30, guidance_scale=5.0,
               generator=torch.Generator("cuda").manual_seed(seed)).images[0]
    w, h = img.size
    cw = min(w, int(h * 480 / 832))
    left = (w - cw) // 2
    buf = io.BytesIO()
    img.crop((left, 0, left + cw, int(cw * 832 / 480))).resize((480, 832)).save(buf, "JPEG", quality=95)
    vol.commit()
    return buf.getvalue()


@app.function(image=tts_image, gpu="T4", volumes={MOD: vol}, timeout=1200)
def voices(lines: list, voice: dict) -> list:
    import io

    import perth
    if perth.PerthImplicitWatermarker is None:
        perth.PerthImplicitWatermarker = perth.DummyWatermarker
    import torch
    import torchaudio
    from chatterbox.tts import ChatterboxTTS

    m = ChatterboxTTS.from_pretrained(device="cuda")
    out = []
    for i, text in enumerate(lines):
        torch.manual_seed(int(voice.get("seed", 11)) + i)
        wav = m.generate(text, exaggeration=float(voice.get("exaggeration", 0.7)), cfg_weight=float(voice.get("cfg_weight", 0.4)))
        buf = io.BytesIO()
        torchaudio.save(buf, wav, m.sr, format="wav")
        out.append(buf.getvalue())
        print("voice", i, round(wav.shape[-1] / m.sr, 2), "s", flush=True)
    vol.commit()
    return out


@app.function(image=em_image, gpu="L4", volumes={MOD: vol}, timeout=3600)
def talk(face_jpg: bytes, wavs: list, motion: str) -> list:
    import glob
    import subprocess
    import time

    from huggingface_hub import snapshot_download

    wan = snapshot_download("alibaba-pai/Wan2.1-Fun-V1.1-1.3B-InP", local_dir=f"{MOD}/Wan2.1-Fun-V1.1-1.3B-InP")
    snapshot_download("BadToBest/EchoMimicV3", allow_patterns=["echomimicv3-flash-pro/*"], local_dir=f"{MOD}/ev3")
    fdir = f"{MOD}/ev3/echomimicv3-flash-pro"
    tr = glob.glob(f"{fdir}/**/diffusion_pytorch_model.safetensors", recursive=True)[0]
    w2v = [d for d in glob.glob(f"{fdir}/**/", recursive=True) if "wav2vec" in d.lower()]
    if not w2v:
        w2v = [snapshot_download("TencentGameMate/chinese-wav2vec2-base", local_dir=f"{MOD}/chinese-wav2vec2-base")]
    vol.commit()
    os.makedirs("/work", exist_ok=True)
    open("/work/face.jpg", "wb").write(face_jpg)
    clips = []
    for i, wav in enumerate(wavs):
        open(f"/work/line_{i:02d}.wav", "wb").write(wav)
        out = f"/work/clip_{i:02d}"
        os.makedirs(out, exist_ok=True)
        cmd = ["python", "infer_flash.py", "--image_path", "/work/face.jpg", "--audio_path", f"/work/line_{i:02d}.wav",
               "--prompt", motion or "A young woman talks excitedly to the camera, natural hand gestures, smiling.",
               "--num_inference_steps", "8", "--config_path", "config/config.yaml", "--model_name", wan,
               "--transformer_path", tr, "--save_path", out, "--wav2vec_model_dir", w2v[0].rstrip("/"),
               "--sampler_name", "Flow_Unipc", "--video_length", "161", "--guidance_scale", "6.0",
               "--audio_guidance_scale", "3.0", "--audio_scale", "1.0", "--seed", str(43 + i), "--enable_teacache",
               "--teacache_threshold", "0.1", "--num_skip_start_steps", "5", "--weight_dtype", "bfloat16",
               "--sample_size", "832", "480", "--fps", "25", "--shift", "5.0", "--GPU_memory_mode", "model_cpu_offload"]
        t = time.time()
        subprocess.run(cmd, cwd="/opt/echomimic_v3", check=True)
        mp4 = glob.glob(f"{out}/*_output.mp4")[0]
        clips.append(open(mp4, "rb").read())
        print(f"clip {i}: {time.time() - t:.0f} s", flush=True)
    return clips


@app.local_entrypoint()
def main(job: str, out: str):
    import time
    import urllib.request

    j = json.load(open(job, encoding="utf-8"))
    os.makedirs(out, exist_ok=True)
    rep = {"job": j["id"], "backend": "modal", "steps": []}
    t0 = time.time()
    p = j["persona"]
    if p.get("url"):
        fj = urllib.request.urlopen(p["url"]).read()
    else:
        fj = face.remote(p["prompt"], p.get("negative", ""), int(p.get("seed", 7)))
    open(f"{out}/persona.jpg", "wb").write(fj)
    rep["steps"].append(["face", round(time.time() - t0)])
    wavs = voices.remote([l["text"] for l in j["lines"]], j.get("voice", {}))
    for i, w in enumerate(wavs):
        open(f"{out}/line_{i:02d}.wav", "wb").write(w)
    rep["steps"].append(["voices", round(time.time() - t0)])
    clips = talk.remote(fj, wavs, j.get("prompt", ""))
    for i, c in enumerate(clips):
        open(f"{out}/clip_{i:02d}.mp4", "wb").write(c)
    rep["steps"].append(["talk", round(time.time() - t0)])
    rep["ok"] = len(clips) == len(j["lines"])
    json.dump(rep, open(f"{out}/report.json", "w"), indent=1)
    print("MODAL DONE", json.dumps(rep))
