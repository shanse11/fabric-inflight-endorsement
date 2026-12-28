#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 MPLBACKEND=Agg
export TMPDIR="$PWD" MPLCONFIGDIR="$PWD/.mpl" XDG_CACHE_HOME="$PWD/.cache"
g++ -O3 -std=c++17 -shared -fPIC order_v32.cpp -o order_v32.so
python3 -B -m unittest -v test_sim_v32
python3 -B run_v32.py "$@"
python3 -B figures_v32.py
python3 -B report_v32.py
python3 -B verify_v32.py
