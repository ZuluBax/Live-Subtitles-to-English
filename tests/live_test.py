"""End-to-end check against the RUNNING helper: German speech in, English text out.
Usage: .venv/bin/python tests/live_test.py
"""
import json, subprocess, sys, tempfile, time, urllib.request
import numpy as np

# (voice, language setting, spoken text, words of which at least one must appear in the English)
PHRASES = [
    ("de", "de", "Hallo zusammen, willkommen zum Stream. Heute spielen wir ein neues Spiel.", ["hello", "welcome", "stream"]),
    ("de", "de", "Das war wirklich ein sehr guter Zug, vielen Dank für eure Unterstützung.", ["thank", "support"]),
    ("es", "es", "Hola a todos, bienvenidos al directo. Hoy vamos a jugar un juego nuevo.", ["hello", "welcome", "game"]),
    ("fr", "fr", "Bonjour tout le monde, bienvenue dans le stream. Aujourd'hui nous jouons à un nouveau jeu.", ["hello", "welcome", "game"]),
    ("it", "it", "Ciao a tutti, benvenuti allo stream. Oggi giochiamo a un gioco nuovo.", ["hello", "welcome", "game"]),
    ("fr", "auto", "Bonjour tout le monde, bienvenue dans le stream. Aujourd'hui nous jouons à un nouveau jeu.", ["hello", "welcome", "game"]),
    ("es", "auto", "Hola a todos, bienvenidos al directo. Hoy vamos a jugar un juego nuevo.", ["hello", "welcome", "game"]),
]

def speak(text, voice):
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["espeak-ng", "-v", voice, "-s", "150", "-w", f.name, text], check=True)
        raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", f.name, "-f", "s16le", "-ar", "16000", "-ac", "1", "-"],
                             check=True, capture_output=True).stdout
    return raw

fails = 0
for voice, lang, german, expect in PHRASES:
    pcm = speak(german, voice)
    req = urllib.request.Request(f"http://127.0.0.1:8765/translate?lang={lang}", data=pcm, headers={"X-TwitchSubs": "1"})
    t = time.time()
    text = json.load(urllib.request.urlopen(req, timeout=60))["text"]
    dt = time.time() - t
    ok = any(w in text.lower() for w in expect)
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  [{lang}] {len(pcm)/32000:.1f}s audio, {dt:.2f}s\n  IN: {german}\n  EN: {text}")
sys.exit(1 if fails else 0)
