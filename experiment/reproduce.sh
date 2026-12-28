#!/bin/sh
set -eu
cd "$(dirname "$0")"
export TMPDIR="$PWD" MPLCONFIGDIR="$PWD/.mplconfig" XDG_CACHE_HOME="$PWD/.cache"
export PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg
python3 -B -m unittest -v test_sim_v3
python3 -B run_v3.py
python3 -B verify_v3.py
