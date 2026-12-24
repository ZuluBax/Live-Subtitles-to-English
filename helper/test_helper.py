from types import SimpleNamespace as Seg

import numpy as np
import pytest
from fastapi.testclient import TestClient

import server
from filters import join_segments, keep_segment

H = {"X-TwitchSubs": "1"}
BASE = "http://127.0.0.1:8765"  # the helper only answers to local host names


def pcm(seconds=1.0, amp=0.3):
    t = np.arange(int(16000 * seconds)) / 16000
    return (np.sin(2 * np.pi * 220 * t) * amp * 32767).astype("<i2").tobytes()


@pytest.fixture
def client(monkeypatch):
    server.state["model"] = object()  # fake: skip real model load
    monkeypatch.setattr(server, "translate_audio", lambda audio, prompt=None, language="de", fast=False, **kw: "hello chat")
    with TestClient(server.app, base_url=BASE) as c:
        yield c


def test_translate_returns_text(client):
    r = client.post("/translate", content=pcm(), headers=H)
    assert r.status_code == 200 and r.json() == {"text": "hello chat"}


def test_missing_header_rejected(client):
    assert client.post("/translate", content=pcm()).status_code == 403


def test_oversize_rejected(client):
    assert client.post("/translate", content=pcm(21), headers=H).status_code == 413


def test_odd_length_rejected(client):
    assert client.post("/translate", content=b"\x00\x01\x02", headers=H).status_code == 400


def test_silence_skips_model(client, monkeypatch):
    def boom(_a, _p=None, language="de", fast=False, **kw):
        raise AssertionError("model must not run on silence")

    monkeypatch.setattr(server, "translate_audio", boom)
    r = client.post("/translate", content=pcm(1, amp=0.0), headers=H)
    assert r.json() == {"text": ""}


def test_model_not_ready_gives_503(client, monkeypatch):
    monkeypatch.setattr(server, "ensure_loading", lambda: None)  # don't really load the model in a test
    server.state["model"] = None
    r = client.post("/translate", content=pcm(), headers=H)
    server.state["model"] = object()
    assert r.status_code == 503


def test_cors_not_allowed_for_web_pages(client):
    r = client.options(
        "/translate",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "x-twitchsubs"},
    )
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("text", ["Untertitel der Amara.org-Community", "Thanks for watching!",
                                  "visit www.example.com", ""])
def test_hallucinations_dropped(text):
    assert keep_segment(text, 0.0, -0.2) is False


def test_real_speech_kept_and_joined():
    segs = [Seg(text=" Hello everyone.", no_speech_prob=0.01, avg_logprob=-0.2),
            Seg(text=" Thanks for watching", no_speech_prob=0.01, avg_logprob=-0.2),
            Seg(text=" mumble", no_speech_prob=0.9, avg_logprob=-1.5),
            Seg(text=" Let's go.", no_speech_prob=0.02, avg_logprob=-0.3)]
    assert join_segments(segs) == "Hello everyone. Let's go."


def test_signoff_phrase_inside_real_sentence_is_kept():
    # Regression: a real sentence containing "thank you very much" was wrongly dropped.
    text = "That was really a very good move, thank you very much for your support!"
    assert keep_segment(text, 0.0, -0.52) is True


@pytest.mark.parametrize("text", ["Thank you very much.", "Thanks for watching!", "Please subscribe."])
def test_standalone_signoff_still_dropped(text):
    assert keep_segment(text, 0.0, -0.3) is False


# ---- v0.2: context prompt, lazy model, idle unload ----
from filters import build_prompt, echoes_prompt


def test_prompt_empty_when_nothing_to_say():
    assert build_prompt([], "") is None


def test_prompt_contains_glossary_and_recent_text():
    p = build_prompt(["ExampleNick", "ExampleStreamer"], "We pulled the lever.")
    assert "ExampleNick" in p and "ExampleStreamer" in p and p.endswith("We pulled the lever.")


def test_prompt_keeps_only_the_tail_of_long_context():
    p = build_prompt([], "x" * 1000 + "END")
    assert len(p) <= 300 and p.endswith("END")


def test_prompt_echo_is_dropped():
    prompt = build_prompt(["ExampleNick"], "We pulled the lever.")
    assert echoes_prompt("We pulled the lever.", prompt) is True
    assert echoes_prompt("Names and terms: ExampleNick.", prompt) is True
    assert echoes_prompt("We pulled the lever again.", prompt) is False


def test_glossary_file_parsing(tmp_path):
    f = tmp_path / "g.txt"
    f.write_text("# comment\n\nExampleNick\n  ExampleStreamer  \n")
    assert server.read_glossary(f) == ["ExampleNick", "ExampleStreamer"]
    assert server.read_glossary(tmp_path / "missing.txt") == []


def test_context_is_passed_to_the_model(monkeypatch):
    seen = {}
    server.state["model"] = object()
    monkeypatch.setattr(server, "translate_audio", lambda a, prompt=None, language="de", fast=False, **kw: seen.setdefault("p", prompt) or "ok")
    monkeypatch.setattr(server, "read_glossary", lambda *a: ["ExampleNick"])
    with TestClient(server.app, base_url=BASE) as c:
        r = c.post("/translate?ctx=Hello%20chat", content=pcm(), headers=H)
    assert r.status_code == 200 and "ExampleNick" in seen["p"] and seen["p"].endswith("Hello chat")


def test_request_wakes_model_when_asleep(monkeypatch):
    woke = []
    monkeypatch.setattr(server, "ensure_loading", lambda: woke.append(1))
    server.state["model"] = None
    with TestClient(server.app, base_url=BASE) as c:
        r = c.post("/translate", content=pcm(), headers=H)
        assert r.status_code == 503 and woke == [1]
        assert c.post("/wake", headers=H).json()["ready"] is False and len(woke) == 2
        assert c.post("/wake").status_code == 403
    server.state["model"] = object()


def test_idle_model_is_unloaded_but_busy_one_is_not():
    server.state["model"] = object()
    server.state["last_used"] = 100.0
    assert server.unload_if_idle(now=100.0 + server.IDLE_SECONDS - 1) is False
    assert server.state["model"] is not None
    with server.gpu_lock:                      # a translation is running
        assert server.unload_if_idle(now=100.0 + server.IDLE_SECONDS + 1) is False
    assert server.unload_if_idle(now=100.0 + server.IDLE_SECONDS + 1) is True
    assert server.state["model"] is None
    server.state["model"] = object()


# ---- v0.3: language choice ----
import re
from pathlib import Path


def _lang_sent(monkeypatch, query):
    seen = []
    server.state["model"] = object()
    monkeypatch.setattr(server, "translate_audio", lambda a, prompt=None, language="de", fast=False, **kw: seen.append(language) or "ok")
    with TestClient(server.app, base_url=BASE) as c:
        r = c.post("/translate" + query, content=pcm(), headers=H)
    return r, seen


def test_language_defaults_to_german(monkeypatch):
    r, seen = _lang_sent(monkeypatch, "")
    assert r.status_code == 200 and seen == ["de"]


@pytest.mark.parametrize("code", ["es", "fr", "ja", "tr"])
def test_chosen_language_reaches_the_model(monkeypatch, code):
    r, seen = _lang_sent(monkeypatch, f"?lang={code}")
    assert r.status_code == 200 and seen == [code]


def test_auto_means_let_whisper_detect(monkeypatch):
    r, seen = _lang_sent(monkeypatch, "?lang=auto")
    assert r.status_code == 200 and seen == [None]


@pytest.mark.parametrize("bad", ["xx", "../etc", "DE", "de;rm", ""])
def test_unknown_language_rejected(monkeypatch, bad):
    r, seen = _lang_sent(monkeypatch, f"?lang={bad}")
    assert r.status_code == 400 and seen == []


def test_every_popup_language_is_supported_by_the_helper():
    html = (Path(__file__).resolve().parent.parent / "extension" / "popup.html").read_text()
    block = re.search(r'<select id="lang">(.*?)</select>', html, re.S).group(1)
    codes = set(re.findall(r'value="([a-z]+)"', block))
    assert len(codes) >= 20 and "auto" in codes and "de" in codes
    assert codes - {"auto"} <= server.LANGUAGES


# ---- v0.4: live preview uses a faster, rougher decode ----
def test_partial_requests_use_fast_mode_and_finals_do_not(monkeypatch):
    seen = []
    server.state["model"] = object()
    monkeypatch.setattr(server, "translate_audio",
                        lambda a, prompt=None, language="de", fast=False, **kw: seen.append(fast) or "ok")
    with TestClient(server.app, base_url=BASE) as c:
        c.post("/translate?partial=1", content=pcm(), headers=H)
        c.post("/translate", content=pcm(), headers=H)
    assert seen == [True, False]


def test_fast_mode_uses_a_smaller_beam(monkeypatch):
    beams = []

    class FakeModel:
        def transcribe(self, audio, **kw):
            beams.append(kw["beam_size"])
            return iter([]), None

    server.state["model"] = FakeModel()
    server.translate_audio(np.zeros(16000, dtype=np.float32), None, "de", fast=True)
    server.translate_audio(np.zeros(16000, dtype=np.float32), None, "de", fast=False)
    assert beams == [1, 5]
    server.state["model"] = object()


from filters import trim_cut_word


@pytest.mark.parametrize("raw,expected", [
    ("Hello everyone, welcome to the-", "Hello everyone, welcome to"),
    ("Today we are going to play U-", "Today we are going to play"),
    ("Today...", "Today..."),
    ("A well-known game", "A well-known game"),
    ("Wait-", "Wait"),
    ("", ""),
])
def test_half_word_at_the_end_of_a_preview_is_trimmed(raw, expected):
    assert trim_cut_word(raw) == expected


def test_only_previews_are_trimmed(monkeypatch):
    server.state["model"] = object()
    monkeypatch.setattr(server, "translate_audio", lambda *a, **k: "We went to the-")
    with TestClient(server.app, base_url=BASE) as c:
        assert c.post("/translate?partial=1", content=pcm(), headers=H).json()["text"] == "We went to"
        assert c.post("/translate", content=pcm(), headers=H).json()["text"] == "We went to the-"


# ---- v0.5: save samples for accuracy checks; transcribe-only mode for comparison ----
import json
import wave


@pytest.fixture
def samples(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "SAMPLES_DIR", tmp_path / "samples")
    server.state["model"] = object()
    monkeypatch.setattr(server, "translate_audio", lambda a, prompt=None, language="de", fast=False, **kw: "Hello chat")
    return tmp_path / "samples"


def _lines(folder):
    return [json.loads(l) for f in folder.rglob("samples.jsonl") for l in f.read_text().splitlines()]


def test_nothing_is_saved_unless_asked(samples):
    with TestClient(server.app, base_url=BASE) as c:
        c.post("/translate?lang=de", content=pcm(), headers=H)
    assert not samples.exists()


def test_saved_sample_has_audio_text_and_language(samples):
    audio = pcm(1.5)
    with TestClient(server.app, base_url=BASE) as c:
        c.post("/translate?lang=de&save=1&ctx=Previous%20line", content=audio, headers=H)
    [rec] = _lines(samples)
    assert rec["text"] == "Hello chat" and rec["lang"] == "de" and rec["ctx"] == "Previous line"
    assert rec["seconds"] == 1.5
    wav = next(samples.rglob(rec["file"]))
    with wave.open(str(wav)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert w.readframes(w.getnframes()) == audio       # exact audio, not altered


def test_previews_and_empty_results_are_not_saved(samples, monkeypatch):
    with TestClient(server.app, base_url=BASE) as c:
        c.post("/translate?save=1&partial=1", content=pcm(), headers=H)
        monkeypatch.setattr(server, "translate_audio", lambda *a, **k: "")
        c.post("/translate?save=1", content=pcm(), headers=H)
    assert not samples.exists() or _lines(samples) == []


def test_saving_stops_at_the_size_limit(samples, monkeypatch):
    monkeypatch.setattr(server, "MAX_SAMPLE_BYTES", 100_000)   # about 3 s of audio
    with TestClient(server.app, base_url=BASE) as c:
        for _ in range(5):
            c.post("/translate?save=1", content=pcm(1.0), headers=H)   # 32 KB each
    assert 1 <= len(_lines(samples)) <= 4


def test_transcribe_mode_is_passed_through_and_validated(samples, monkeypatch):
    seen = []
    monkeypatch.setattr(server, "translate_audio",
                        lambda a, prompt=None, language="de", fast=False, task="translate": seen.append(task) or "x")
    with TestClient(server.app, base_url=BASE) as c:
        assert c.post("/translate?task=transcribe", content=pcm(), headers=H).status_code == 200
        assert c.post("/translate", content=pcm(), headers=H).status_code == 200
        assert c.post("/translate?task=evil", content=pcm(), headers=H).status_code == 400
    assert seen == ["transcribe", "translate"]


# ---- security: DNS rebinding, streamed body size, security log ----
import json as _json


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "127.0.0.1.evil.example", "10.0.0.5:8765", ""])
def test_requests_for_other_host_names_are_refused(monkeypatch, host):
    # DNS rebinding: a web page can make its own host name resolve to 127.0.0.1; the Host header gives it away.
    server.state["model"] = object()
    monkeypatch.setattr(server, "translate_audio", lambda *a, **k: "should never run")
    with TestClient(server.app, base_url=BASE) as c:
        for path, method in (("/translate", "post"), ("/wake", "post"), ("/health", "get")):
            r = c.request(method.upper(), path, content=pcm() if path == "/translate" else None, headers={**H, "Host": host})
            assert r.status_code == 403, (path, host)


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "localhost", "[::1]:8765"])
def test_local_host_names_are_accepted(monkeypatch, host):
    server.state["model"] = object()
    with TestClient(server.app, base_url=BASE) as c:
        assert c.get("/health", headers={"Host": host}).status_code == 200


def test_body_size_is_capped_while_reading_not_after(monkeypatch):
    import asyncio
    server.state["model"] = object()
    monkeypatch.setattr(server, "MAX_BYTES", 64_000)
    requested = {"chunks": 0}
    sent = []

    async def receive():                       # an endless chunked upload, no Content-Length
        requested["chunks"] += 1
        return {"type": "http.request", "body": b"\x01\x00" * 5_000, "more_body": True}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": "/translate", "raw_path": b"/translate", "query_string": b"", "root_path": "",
             "headers": [(b"host", b"127.0.0.1:8765"), (b"x-twitchsubs", b"1")],
             "client": ("127.0.0.1", 5000), "server": ("127.0.0.1", 8765)}
    asyncio.run(asyncio.wait_for(server.app(scope, receive, send), timeout=5))
    assert sent[0]["status"] == 413
    assert requested["chunks"] <= 10, f"read {requested['chunks']} chunks of an upload that was already too big"


def test_refusals_are_logged_without_audio_or_secrets(capsys):
    server.state["model"] = object()
    with TestClient(server.app, base_url=BASE) as c:
        c.post("/translate", content=pcm(), headers={"Host": "evil.example", "X-TwitchSubs": "1"})
        c.post("/translate", content=pcm())            # missing client header
    lines = [_json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]
    events = [l["event"] for l in lines if l.get("tag") == "security"]
    assert events == ["bad_host", "missing_header"]
    assert all("audio" not in l and "body" not in l for l in lines)


def test_responses_carry_safe_headers_and_no_cors(client):
    for r in (client.get("/health"), client.post("/translate", content=pcm(), headers=H), client.post("/translate", content=pcm())):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["cache-control"] == "no-store"
        assert not any(h.lower().startswith("access-control-") for h in r.headers)
