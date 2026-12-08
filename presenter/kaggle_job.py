# Runs on a Kaggle GPU (T4, 15 GB): turns the lines of one presenter script into talking-person clips.
#   1. the presenter's portrait: downloaded when the persona already exists, otherwise made once with RealVisXL (SDXL)
#   2. each line spoken with Chatterbox (its own virtualenv, so its pinned torch never touches the main one)
#   3. each line animated with EchoMimicV3-Flash (portrait + voice -> half-body talking clip, 832x480 portrait)
# Everything lands in /kaggle/working: persona.jpg, line_XX.wav, clip_XX.mp4, report.json.
# The JOB placeholder below is replaced by tools/presenter_push.py with the script of the video.
import json, os, subprocess, sys, time, glob, shutil, traceback, urllib.request

_RAW = r'''__JOB_JSON__'''
JOB = json.load(open(os.environ["JOB_FILE"], encoding="utf-8")) if _RAW.startswith("__JOB") else json.loads(_RAW)
W = os.environ.get("WORK_DIR", "/kaggle/working")          # Kaggle by default; Colab sets WORK_DIR and JOB_FILE
T = os.environ.get("TMP_DIR", "/kaggle/tmp" if os.path.isdir("/kaggle/tmp") else "/tmp")
REPORT = {"job": JOB["id"], "steps": [], "lines": []}
t0 = time.time()


def log(msg):
    print(f"[{time.time() - t0:7.1f}s] {msg}", flush=True)
    REPORT["steps"].append([round(time.time() - t0, 1), msg])
    json.dump(REPORT, open(f"{W}/report.json", "w"), indent=1)


def sh(cmd, **kw):
    log("$ " + (cmd if isinstance(cmd, str) else " ".join(cmd))[:300])
    subprocess.run(cmd, shell=isinstance(cmd, str), check=True, **kw)


try:
    if shutil.which("nvidia-smi") is None:
        raise RuntimeError("no GPU attached to this session (only the free T4 shape gives one)")
    sh("nvidia-smi --query-gpu=name,memory.total --format=csv")
    os.makedirs(W, exist_ok=True)

    # ---- 1. the portrait -------------------------------------------------------------------------------------------
    persona = JOB["persona"]
    pimg = f"{W}/persona.jpg"
    if persona.get("url"):
        urllib.request.urlretrieve(persona["url"], pimg)
        log("persona downloaded")
    else:
        # in its own process, so its memory is gone before the video model loads (Colab has 12.7 GB of RAM)
        sh([sys.executable, "-m", "pip", "install", "-q", "diffusers>=0.30.1", "accelerate"])
        face_py = f"{T}/face.py"
        os.makedirs(T, exist_ok=True)
        open(face_py, "w").write(r'''
import json, sys, torch
from diffusers import StableDiffusionXLPipeline
p = json.load(open(sys.argv[1]))
pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V5.0", torch_dtype=torch.float16, variant="fp16").to("cuda")
g = torch.Generator("cuda").manual_seed(int(p.get("seed", 7)))
img = pipe(prompt=p["prompt"], negative_prompt=p.get("negative", ""), width=832, height=1216,
           num_inference_steps=30, guidance_scale=5.0, generator=g).images[0]
# EchoMimic works at 480x832 (portrait): crop the SDXL frame to that shape around the upper body
w, h = img.size
cw = min(w, int(h * 480 / 832))          # the widest 480:832 window that fits, centred (never outside the image)
left = (w - cw) // 2
img.crop((left, 0, left + cw, int(cw * 832 / 480))).resize((480, 832)).save(sys.argv[2], quality=95)
''')
        json.dump(persona, open(f"{T}/persona.json", "w"))
        sh([sys.executable, face_py, f"{T}/persona.json", pimg])
        log("persona generated")

    # ---- 2. the voice, line by line --------------------------------------------------------------------------------
    # Kaggle's own Python is 3.13; Chatterbox and EchoMimic want 3.11: each gets its own uv environment
    sh([sys.executable, "-m", "pip", "install", "-q", "uv"])
    UV = f"{sys.executable} -m uv"
    if JOB.get("wavs"):        # made and checked beforehand on the CPU runner (tools/presenter_voice.py)
        for i, u in enumerate(JOB["wavs"]):
            urllib.request.urlretrieve(u, f"{W}/line_{i:02d}.wav")
        log(f"voices downloaded ({len(JOB['wavs'])})")
    else:
        cb = f"{T}/cbenv"
        sh(f"{UV} venv -q --allow-existing -p 3.11 {cb} && {UV} pip install -q -p {cb}/bin/python chatterbox-tts 'setuptools<81' peft")
        tts = f"{T}/tts.py"
        open(tts, "w").write(r'''
import json, sys, torch, torchaudio
import perth
if perth.PerthImplicitWatermarker is None:        # its optional import failed: keep running with the plain marker
    print("perth implicit watermarker unavailable, using DummyWatermarker", flush=True)
    perth.PerthImplicitWatermarker = perth.DummyWatermarker
from chatterbox.tts import ChatterboxTTS
job = json.load(open(sys.argv[1]))
m = ChatterboxTTS.from_pretrained(device="cuda")
v = job.get("voice", {})
for i, line in enumerate(job["lines"]):
    torch.manual_seed(int(v.get("seed", 11)) + i)
    kw = dict(exaggeration=float(v.get("exaggeration", 0.7)), cfg_weight=float(v.get("cfg_weight", 0.4)))
    if v.get("ref"):
        kw["audio_prompt_path"] = v["ref"]
    wav = m.generate(line["text"], **kw)
    torchaudio.save(f"{sys.argv[2]}/line_{i:02d}.wav", wav, m.sr)
    print("voice", i, wav.shape[-1] / m.sr, flush=True)
''')
        json.dump(JOB, open(f"{T}/job.json", "w"))
        if JOB.get("voice", {}).get("ref_url"):
            urllib.request.urlretrieve(JOB["voice"]["ref_url"], f"{T}/ref.wav")
            JOB["voice"]["ref"] = f"{T}/ref.wav"
            json.dump(JOB, open(f"{T}/job.json", "w"))
        sh([f"{cb}/bin/python", tts, f"{T}/job.json", W])
        log("voices done")

    # ---- 3. the talking clips --------------------------------------------------------------------------------------
    em = f"{T}/echomimic_v3"
    if not os.path.isdir(em):
        sh(f"git clone -q --depth 1 https://github.com/antgroup/echomimic_v3 {em}")
    ev = f"{T}/emenv"
    sh(f"{UV} venv -q --allow-existing -p 3.11 {ev} && {UV} pip install -q -p {ev}/bin/python torch==2.5.1 torchvision==0.20.1 torchaudio==2.5.1 "
       f"--index-url https://download.pytorch.org/whl/cu121")
    sh(f"{UV} pip install -q -p {ev}/bin/python diffusers==0.31.0 transformers==4.46.3 accelerate einops omegaconf decord librosa "
       f"moviepy==2.2.1 pyloudnorm ftfy func_timeout torchdiffeq torchsde tomesd sentencepiece 'imageio[ffmpeg]' safetensors timm "
       f"opencv-python-headless scikit-image huggingface_hub 'numpy<2'")
    from huggingface_hub import snapshot_download
    mdir = f"{T}/models"
    wan = snapshot_download("alibaba-pai/Wan2.1-Fun-V1.1-1.3B-InP", local_dir=f"{mdir}/Wan2.1-Fun-V1.1-1.3B-InP")
    flash = snapshot_download("BadToBest/EchoMimicV3", allow_patterns=["echomimicv3-flash-pro/*"], local_dir=f"{mdir}/ev3")
    fdir = f"{mdir}/ev3/echomimicv3-flash-pro"
    tr = glob.glob(f"{fdir}/**/diffusion_pytorch_model.safetensors", recursive=True)
    w2v = [d for d in glob.glob(f"{fdir}/**/", recursive=True) if "wav2vec" in d.lower()]
    log(f"weights: transformer {tr[:1]} wav2vec {w2v[:1]}")
    if not w2v:
        w2v = [snapshot_download("TencentGameMate/chinese-wav2vec2-base", local_dir=f"{mdir}/chinese-wav2vec2-base")]
    # The text encoder (umT5-XXL, about 11 GB) is needed only for the motion prompt, the same for every line: encode it
    # once in its own process, then run EchoMimic without it (fits Colab's 12.7 GB RAM and a 15 GB T4).
    motion = JOB.get("prompt", "A young woman talks excitedly to the camera, natural hand gestures, smiling.")
    import hashlib
    pe = f"{T}/prompt_embeds_{hashlib.md5(motion.encode()).hexdigest()[:10]}.pt"     # cached per motion prompt
    enc_py = f"{T}/encode_prompt.py"
    open(enc_py, "w").write(r'''
import os, sys, torch
from omegaconf import OmegaConf
from transformers import AutoTokenizer
sys.path.insert(0, os.getcwd())
from src.wan_text_encoder import WanT5EncoderModel
model_name, prompt, out = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = OmegaConf.load("config/config.yaml")
kw = cfg["text_encoder_kwargs"]
tok = AutoTokenizer.from_pretrained(os.path.join(model_name, kw.get("tokenizer_subpath", "tokenizer")))
neg = ("Gesture is bad. Gesture is unclear. Strange and twisted hands. Bad hands. Bad fingers. Unclear and blurry hands. "
       "Fast movements, flickering, distorted face, deformed mouth, static, still image.")
def encode(device, dtype):
    # build on the meta device and memory-map the 11 GB checkpoint, so it streams from disk to the GPU without
    # ever sitting in RAM (Colab's 12.7 GB is not enough to hold it)
    import inspect
    import accelerate
    ok = set(inspect.signature(WanT5EncoderModel.__init__).parameters) - {"self", "cls"}
    with accelerate.init_empty_weights():
        te = WanT5EncoderModel(**{k: v for k, v in OmegaConf.to_container(kw).items() if k in ok})
    sd = torch.load(os.path.join(model_name, kw.get("text_encoder_subpath", "text_encoder")), map_location="cpu", mmap=True, weights_only=True)
    te.load_state_dict(sd, assign=True)
    te = te.to(device=device, dtype=dtype).eval()
    res = {}
    for key, text in (("pos", prompt), ("neg", neg)):
        t = tok([text], padding="max_length", max_length=512, truncation=True, add_special_tokens=True, return_attention_mask=True, return_tensors="pt")
        with torch.no_grad():
            e = te(t.input_ids.to(device), attention_mask=t.attention_mask.to(device))[0].float().cpu()
        n = int(t.attention_mask.gt(0).sum())
        z = torch.zeros_like(e); z[:, :n] = e[:, :n]          # what the pipeline does: keep the real tokens, zeros after
        res[key] = z
    return res
try:
    res = encode("cuda", torch.bfloat16)
    if any(not torch.isfinite(v).all() for v in res.values()):
        raise RuntimeError("non-finite embeddings on the GPU")
except Exception as e:
    print("bf16 on the GPU failed, fp16 instead:", e, flush=True)
    torch.cuda.empty_cache()
    res = encode("cuda", torch.float16)
    if any(not torch.isfinite(v).all() for v in res.values()):
        raise RuntimeError("non-finite prompt embeddings in fp16 too")
torch.save(res, out)
print("prompt embeds", {k: tuple(v.shape) for k, v in res.items()}, flush=True)
''')
    if not os.path.exists(pe):
        sh([f"{ev}/bin/python", enc_py, wan, motion, pe], cwd=em)
    log("motion prompt encoded")
    # EchoMimic's script without the text encoder: a stand-in that only reports a dtype, and the embeddings passed in
    src_py = open(f"{em}/infer_flash.py", encoding="utf-8").read()
    load_te = src_py[src_py.index("    text_encoder = WanT5EncoderModel.from_pretrained("):]
    load_te = load_te[:load_te.index("    )\n") + len("    )\n")]
    lowram = src_py.replace(load_te, '''    class _NoT5(torch.nn.Module):
        def __init__(self, dt):
            super().__init__()
            self.register_buffer("_d", torch.zeros(1, dtype=dt))
        @property
        def dtype(self):
            return self._d.dtype
        def forward(self, *a, **k):
            raise RuntimeError("text encoder not loaded: pass prompt embeddings")
    text_encoder = _NoT5(weight_dtype)
    _PE = torch.load(os.environ["PROMPT_EMBEDS"])
''')
    call_old = "            prompt, \n            num_frames = video_length_actual,\n            negative_prompt = negative_prompt,"
    if call_old not in lowram:
        call_old = "            prompt,\n            num_frames = video_length_actual,\n            negative_prompt = negative_prompt,"
    assert call_old in lowram, "EchoMimic's pipeline call changed: update the low-RAM patch"
    lowram = lowram.replace(call_old, "            prompt_embeds = _PE['pos'].to(device, weight_dtype),\n            num_frames = video_length_actual,\n"
                                      "            negative_prompt_embeds = _PE['neg'].to(device, weight_dtype),")
    # the weights go straight to the GPU and every CPU copy is dropped at once (Colab's 12.7 GB of RAM)
    for old, new in (
        ("            state_dict = load_file(transformer_path)\n",
         "            transformer = transformer.to(device)\n            state_dict = load_file(transformer_path, device=str(device))\n"),
        ("        m, u = transformer.load_state_dict(state_dict, strict=False)\n        print(f\"missing keys: {len(m)}, unexpected keys: {len(u)}\")\n",
         "        m, u = transformer.load_state_dict(state_dict, strict=False)\n        print(f\"missing keys: {len(m)}, unexpected keys: {len(u)}\")\n"
         "        del state_dict\n        import gc; gc.collect(); torch.cuda.empty_cache()\n    transformer = transformer.to(device)\n"),
        ("    ).to(weight_dtype)\n\n    if vae_path", "    ).to(device=device, dtype=weight_dtype)\n\n    if vae_path"),
        ("    ).to(weight_dtype)\n    clip_image_encoder = clip_image_encoder.eval()",
         "    ).to(device=device, dtype=weight_dtype)\n    clip_image_encoder = clip_image_encoder.eval()"),
    ):
        assert old in lowram, "EchoMimic's loading code changed: " + old[:60]
        lowram = lowram.replace(old, new, 1)
    # load the image encoder first and put it on the GPU, so it and the transformer never sit in RAM together
    clip_start = lowram.index("    # Get Clip Image Encoder")
    clip_end = lowram.index("    clip_image_encoder = clip_image_encoder.eval()\n") + len("    clip_image_encoder = clip_image_encoder.eval()\n")
    clip_block = lowram[clip_start:clip_end]
    lowram = lowram[:clip_start] + lowram[clip_end:]
    first = "    transformer = WanTransformer.from_pretrained("
    assert first in lowram, "EchoMimic's transformer loading changed"
    lowram = lowram.replace(first, clip_block + "    import gc; gc.collect()\n" + first, 1)
    open(f"{em}/infer_flash_lowram.py", "w", encoding="utf-8").write(lowram)
    os.environ["PROMPT_EMBEDS"] = pe
    dtype = JOB.get("dtype", "bfloat16")
    for i, line in enumerate(JOB["lines"]):
        out = f"{T}/clip_{i:02d}"
        os.makedirs(out, exist_ok=True)
        cmd = [f"{ev}/bin/python", "infer_flash_lowram.py", "--image_path", pimg, "--audio_path", f"{W}/line_{i:02d}.wav",
               "--prompt", motion,
               "--num_inference_steps", "8", "--config_path", "config/config.yaml", "--model_name", wan,
               "--transformer_path", tr[0], "--save_path", out, "--wav2vec_model_dir", w2v[0].rstrip("/"),
               "--sampler_name", "Flow_Unipc", "--video_length", "161", "--guidance_scale", "6.0",
               "--audio_guidance_scale", "3.0", "--audio_scale", "1.0", "--seed", str(43 + i), "--enable_teacache",
               "--teacache_threshold", "0.1", "--num_skip_start_steps", "5", "--weight_dtype", dtype,
               "--sample_size", "832", "480", "--fps", "25", "--shift", "5.0", "--GPU_memory_mode", JOB.get("memory_mode", "model_cpu_offload")]
        ts = time.time()

        def run_em():
            rr = subprocess.run(cmd, cwd=em, capture_output=True, text=True)
            open(f"{W}/echomimic_{i:02d}.log", "a").write((rr.stdout or "")[-20000:] + "\n--- stderr ---\n" + (rr.stderr or "")[-20000:])
            if rr.returncode != 0:
                print((rr.stderr or rr.stdout or "")[-3000:], flush=True)
            return rr

        r = run_em()
        if r.returncode != 0:      # most likely out of GPU memory: move layers to the GPU one by one instead
            log(f"line {i}: retry with sequential_cpu_offload")
            cmd[cmd.index("--GPU_memory_mode") + 1] = "sequential_cpu_offload"
            JOB["memory_mode"] = "sequential_cpu_offload"
            r = run_em()
        if r.returncode != 0 and dtype == "bfloat16":
            log(f"line {i}: bfloat16 failed, retry float16")
            dtype = "float16"
            cmd[cmd.index("--weight_dtype") + 1] = dtype
            r = run_em()
        if r.returncode != 0:
            raise RuntimeError(f"EchoMimic failed on line {i}:\n" + (r.stderr or r.stdout or "")[-3000:])
        mp4 = glob.glob(f"{out}/*_output.mp4")[0]
        shutil.copy(mp4, f"{W}/clip_{i:02d}.mp4")
        REPORT["lines"].append({"i": i, "seconds": round(time.time() - ts, 1), "dtype": dtype})
        log(f"clip {i} done")
    REPORT["ok"] = True
    log("all done")
except Exception as e:
    REPORT["ok"] = False
    REPORT["error"] = traceback.format_exc()[-3000:]
    log("FAILED: " + str(e))
    json.dump(REPORT, open(f"{W}/report.json", "w"), indent=1)
    raise
