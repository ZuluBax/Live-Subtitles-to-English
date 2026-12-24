"""Replays saved samples through the running helper and writes a side-by-side report.

For each saved sample it shows: the subtitle you saw, the subtitle produced now, and what Whisper
hears in the ORIGINAL language (so a human can tell whether the mistake is in hearing or in translating).

Usage: .venv/bin/python tests/compare_samples.py [samples_folder] [--limit 60]
"""
import argparse, json, sys, time, urllib.parse, urllib.request, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8765/translate"


def call(pcm, lang, ctx="", task="translate"):
    q = urllib.parse.urlencode({"lang": lang, "ctx": ctx, "task": task})
    req = urllib.request.Request(f"{BASE}?{q}", data=pcm, headers={"X-TwitchSubs": "1"})
    return json.load(urllib.request.urlopen(req, timeout=120))["text"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?", default=str(ROOT / "samples"))
    ap.add_argument("--limit", type=int, default=60)
    args = ap.parse_args()
    folder = Path(args.folder)
    records = []
    for jl in sorted(folder.rglob("samples.jsonl")):
        for line in jl.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            r["path"] = jl.parent / r["file"]
            records.append(r)
    if not records:
        sys.exit(f"No samples found in {folder}. Turn on 'Save samples' in the popup and watch a stream first.")
    records = records[-args.limit:]

    rows, changed = [], 0
    for i, r in enumerate(records, 1):
        with wave.open(str(r["path"])) as w:
            pcm = w.readframes(w.getnframes())
        now = call(pcm, r["lang"], r["ctx"])
        heard = call(pcm, r["lang"], task="transcribe")
        changed += now.strip() != r["text"].strip()
        rows.append((i, r["time"][11:], r["seconds"], r["text"], now, heard))
        print(f"{i}/{len(records)}", end="\r", flush=True)

    out = folder / f"report-{time.strftime('%Y%m%d-%H%M%S')}.md"
    esc = lambda t: t.replace("|", "\\|").replace("\n", " ")
    lines = [f"# Accuracy report: {len(rows)} samples", "",
             f"Replaying now gave a different subtitle for {changed} of {len(rows)} (small differences are normal).", "",
             "| # | time | secs | subtitle you saw | subtitle now | what Whisper heard (original language) |", "|---|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {esc(d)} | {esc(e)} | {esc(f)} |" for a, b, c, d, e, f in rows]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nReport written: {out}")


if __name__ == "__main__":
    main()
