#!/usr/bin/env bash
# Starts the subtitle helper. First run downloads the Whisper model (~3 GB, free).
cd "$(dirname "$0")/.." || exit 1
PY=.venv/bin/python
# The pip-installed NVIDIA libraries are not on the default library path.
LIBS=$("$PY" -c "import nvidia.cublas.lib as a, nvidia.cudnn.lib as b; print(list(a.__path__)[0]+':'+list(b.__path__)[0])")
export LD_LIBRARY_PATH="$LIBS:$LD_LIBRARY_PATH"
export PYTHONUNBUFFERED=1
cd helper && exec ../"$PY" server.py
