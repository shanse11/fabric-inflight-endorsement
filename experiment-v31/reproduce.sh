#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
export TMPDIR="$PWD" MPLCONFIGDIR="$PWD/.mpl" XDG_CACHE_HOME="$PWD/.cache"
python3 -B -m unittest -v test_sim_v31
python3 -B run_v31.py "$@"
python3 -B figures_v31.py
python3 -B report_v31.py
python3 -B verify_v31.py
