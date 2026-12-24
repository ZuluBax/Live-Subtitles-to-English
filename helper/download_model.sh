#!/usr/bin/env bash
# Downloads the Whisper model (~3 GB) into models/large-v3. Safe to re-run: it resumes.
# By default the address lookup for the download goes through Cloudflare DNS-over-HTTPS, because some
# network-wide ad/DNS filters block the Hugging Face file host (us.aws.cdn.hf.co) and the download then
# fails with "Connection refused". Set NO_DOH=1 to use your normal DNS instead.
cd "$(dirname "$0")/.." || exit 1
D=models/large-v3
B=https://huggingface.co/Systran/faster-whisper-large-v3/resolve/main
DOH=(--doh-url https://1.1.1.1/dns-query)
[ -n "$NO_DOH" ] && DOH=()
mkdir -p "$D"
for f in config.json preprocessor_config.json tokenizer.json vocabulary.json model.bin; do
  curl -L -C - --fail --progress-bar "${DOH[@]}" -o "$D/$f" "$B/$f" || { echo "FAILED on $f"; exit 1; }
done
echo "DONE: $(du -sh "$D" | cut -f1) in $D"
