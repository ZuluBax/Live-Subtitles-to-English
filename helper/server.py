"""Local Speech->English speech translation helper for the Chrome extension.

Listens on 127.0.0.1 only. Receives 16 kHz mono 16-bit PCM audio, returns English text.
"""
import gc
import json
import os
import wave
from datetime import datetime
import threading
import time
from pathlib import Path
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from filters import MIN_RMS, build_prompt, join_segments, trim_cut_word

HOST, PORT = "127.0.0.1", 8765
# turbo variants are not trained for translation, so use full large-v3.
# Prefer the local copy (downloaded with helper/download_model.sh); else fetch by name.
LOCAL_MODEL = Path(__file__).resolve().parent.parent / "models" / "large-v3"
MODEL_NAME = str(LOCAL_MODEL) if (LOCAL_MODEL / "model.bin").exists() else "large-v3"
SAMPLE_RATE = 16000
MAX_SECONDS = 20
MAX_BYTES = SAMPLE_RATE * MAX_SECONDS * 2
REQUIRED_HEADER = "x-twitchsubs"  # custom header forces a CORS preflight, which we never allow,
# so ordinary web pages can't send audio to this helper.

GLOSSARY_FILE = Path(__file__).resolve().parent / "glossary.txt"
# The model holds ~8 GB of graphics memory, which games need. Release it when idle.
IDLE_SECONDS = float(os.environ.get("TWITCHSUBS_IDLE_SECONDS", 600))
MAX_CONTEXT_CHARS = 300
DEFAULT_LANGUAGE = "de"
# Whisper language codes offered in the popup. "auto" (let Whisper detect) is handled separately.
LANGUAGES = {
    "de", "es", "fr", "it", "pt", "nl", "pl", "ru", "uk", "tr", "ar", "hi", "ja", "ko", "zh",
    "sv", "no", "da", "fi", "cs", "ro", "hu", "el", "id", "th", "vi", "he",
}

# Optional: keep each finished chunk + its subtitle on this PC so accuracy can be checked later.
# Only when the popup's "Save samples" switch is on. Stays local (not in Drive, not in git).
SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"
MAX_SAMPLE_BYTES = 300 * 1024 * 1024
sample_lock = threading.Lock()
TASKS = {"translate", "transcribe"}  # "transcribe" = write down the original language (for comparing)

state = {"model": None, "loading": False, "last_used": time.monotonic()}
gpu_lock = threading.Lock()   # held while a translation runs
load_lock = threading.Lock()  # held while the model loads


def read_glossary(path=GLOSSARY_FILE):
    """One name or term per line; blank lines and # comments ignored."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]


def _folder_size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.exists() else 0


def save_sample(pcm: bytes, lang: str, ctx: str, text: str) -> bool:
    """Write the audio (16 kHz mono WAV) and one line of details. Returns False if the size limit is reached."""
    with sample_lock:
        if _folder_size(SAMPLES_DIR) + len(pcm) > MAX_SAMPLE_BYTES:
            return False
        now = datetime.now()
        day = SAMPLES_DIR / now.strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        os.chmod(SAMPLES_DIR, 0o700)  # her voice: readable by this user only
        os.chmod(day, 0o700)
        name = now.strftime("%H%M%S-%f")[:-3] + ".wav"
        with wave.open(str(day / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLE_RATE)
            w.writeframes(pcm)
        record = {"file": name, "time": now.isoformat(timespec="seconds"), "lang": lang,
                  "seconds": round(len(pcm) / 2 / SAMPLE_RATE, 2), "ctx": ctx, "text": text}
        with open(day / "samples.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True


def load_model():
    from faster_whisper import WhisperModel

    try:
        return WhisperModel(MODEL_NAME, device="cuda", compute_type="float16")
    except Exception as err:  # no usable GPU libraries: fall back, but say so loudly
        print(f"WARNING: GPU failed ({err}); using CPU, expect big delays.")
        return WhisperModel(MODEL_NAME, device="cpu", compute_type="int8")


def _load_in_background():
    try:
        with load_lock:
            if state["model"] is None:
                state["model"] = load_model()
                state["last_used"] = time.monotonic()
                print("Model loaded.")
    except Exception as err:
        print(f"ERROR loading model: {err}")
    finally:
        state["loading"] = False


def ensure_loading():
    """Start loading the model in the background if it is asleep. Returns immediately."""
    if state["model"] is None and not state["loading"]:
        state["loading"] = True
        threading.Thread(target=_load_in_background, daemon=True).start()


def unload_if_idle(now=None):
    """Free the graphics memory after a quiet spell. Never interrupts a running translation."""
    now = time.monotonic() if now is None else now
    if state["model"] is None or state["loading"] or now - state["last_used"] < IDLE_SECONDS:
        return False
    if not gpu_lock.acquire(blocking=False):
        return False
    try:
        state["model"] = None
        gc.collect()
        print("Model released (idle).")
        return True
    finally:
        gpu_lock.release()


WATCH_SECONDS = float(os.environ.get("TWITCHSUBS_WATCH_SECONDS", 30))


def _idle_watcher():
    while True:
        time.sleep(WATCH_SECONDS)
        try:
            unload_if_idle()
        except Exception as err:  # keep watching even if one check fails
            print(f"idle watcher error: {err!r}")
        if os.environ.get("TWITCHSUBS_DEBUG"):
            print("watch tick", {k: v for k, v in state.items() if k != "model"}, "model" if state["model"] else "no-model",
                  "locked" if gpu_lock.locked() else "free", round(time.monotonic() - state["last_used"]))


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_idle_watcher, daemon=True).start()
    if os.environ.get("TWITCHSUBS_PRELOAD") == "1":
        ensure_loading()
    print("Helper ready on http://%s:%d (model loads when first needed)" % (HOST, PORT))
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}


def log_security(event: str, **details):
    """One JSON line per refused request. Never includes audio, text or keys."""
    print(json.dumps({"tag": "security", "event": event, **details}), flush=True)


def _host_name(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):                      # [::1]:8765
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class LocalHostOnly(BaseHTTPMiddleware):
    """Answer only to local host names. Stops DNS rebinding, where a web page makes its own
    host name point at 127.0.0.1 so the browser treats this helper as part of that page."""

    async def dispatch(self, request, call_next):
        host = request.headers.get("host", "")
        if _host_name(host) not in LOCAL_HOSTS:
            log_security("bad_host", host=host[:80])
            response = JSONResponse({"detail": "forbidden"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response


app.add_middleware(LocalHostOnly)


def translate_audio(audio: np.ndarray, prompt: str | None = None, language: str | None = DEFAULT_LANGUAGE,
                    fast: bool = False, task: str = "translate") -> str:
    # fast = live preview while she is still talking: rougher but quicker (greedy decoding)
    segments, _info = state["model"].transcribe(
        audio,
        task=task,
        language=language,  # None = Whisper detects it for each chunk
        beam_size=1 if fast else 5,
        temperature=0.0,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300},
        condition_on_previous_text=False,
        initial_prompt=prompt,
    )
    return join_segments(segments, prompt)


@app.get("/health")
def health():
    return {"ready": state["model"] is not None, "loading": state["loading"]}


@app.post("/wake")
def wake(x_twitchsubs: str | None = Header(default=None)):
    """Called when the popup opens, so the model is loading before the user presses Start."""
    if x_twitchsubs != "1":
        raise HTTPException(status_code=403, detail="missing client header")
    ensure_loading()
    return {"ready": state["model"] is not None, "loading": state["loading"]}


@app.post("/translate")
async def translate(request: Request, ctx: str = "", lang: str = DEFAULT_LANGUAGE, partial: int = 0, save: int = 0,
                    task: str = "translate", x_twitchsubs: str | None = Header(default=None)):
    if x_twitchsubs != "1":
        log_security("missing_header", path="/translate")
        raise HTTPException(status_code=403, detail="missing client header")
    if lang != "auto" and lang not in LANGUAGES:
        raise HTTPException(status_code=400, detail="unsupported language")
    if task not in TASKS:
        raise HTTPException(status_code=400, detail="unsupported task")
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_BYTES:
        log_security("too_large", path="/translate")
        raise HTTPException(status_code=413, detail="audio too long")
    chunks, size = [], 0
    async for chunk in request.stream():  # stop reading as soon as it is too big (chunked uploads have no length)
        size += len(chunk)
        if size > MAX_BYTES:
            log_security("too_large", path="/translate")
            raise HTTPException(status_code=413, detail="audio too long")
        chunks.append(chunk)
    body = b"".join(chunks)
    if len(body) < 2 or len(body) % 2:
        raise HTTPException(status_code=400, detail="expected 16-bit PCM")
    if state["model"] is None:
        ensure_loading()
        raise HTTPException(status_code=503, detail="model still loading")
    state["last_used"] = time.monotonic()

    audio = np.frombuffer(body, dtype="<i2").astype(np.float32) / 32768.0
    if float(np.sqrt(np.mean(audio**2))) < MIN_RMS:
        return {"text": ""}
    # Previous English subtitle is a poor hint for writing down the original language, so skip it then.
    prompt = build_prompt(read_glossary(), ctx[:MAX_CONTEXT_CHARS] if task == "translate" else "")
    language = None if lang == "auto" else lang
    with gpu_lock:
        text = translate_audio(audio, prompt, language, fast=bool(partial), task=task)
    if partial:
        text = trim_cut_word(text)
    elif save and text and task == "translate":
        save_sample(body, lang, ctx[:MAX_CONTEXT_CHARS], text)
    return JSONResponse({"text": text})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT, log_level="warning", server_header=False)
