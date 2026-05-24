#!/usr/bin/env bash
# Launch Root of the World.
#
# Fast path (env already installed): the path to the env's python interpreter
# is cached on first install and used directly — no conda invocation at all,
# launch is ~instant.
#
# Slow path (first run only): find conda, create the env from environment.yml,
# install the package in editable mode, cache the interpreter path, launch.
#
# Usage:  ./run.sh
#
# To force a fresh setup, delete the cache file (.rootoftheworld-python) or
# the conda env itself.

set -e

ENV_NAME="rootoftheworld"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

CACHE_FILE=".rootoftheworld-python"

# ---- Fast path: cached interpreter ---------------------------------------
# Reading a single file + an executable check costs < 10 ms; conda invocations
# cost 1-3 s each. So if we already know where the env's python lives, just
# exec it. If the cache is stale (env deleted, path moved) we fall through
# to the full setup below.
if [[ -f "$CACHE_FILE" ]]; then
    ENV_PYTHON="$(cat "$CACHE_FILE")"
    if [[ -x "$ENV_PYTHON" ]]; then
        exec "$ENV_PYTHON" -m rootoftheworld
    fi
    # Stale cache — drop it and continue to setup.
    rm -f "$CACHE_FILE"
fi

# ---- Slow path: locate conda --------------------------------------------
if ! command -v conda >/dev/null 2>&1; then
    echo "Error: 'conda' is not on your PATH." >&2
    echo "Install Miniconda or Anaconda first: https://docs.conda.io/" >&2
    exit 1
fi

# Source conda so `conda activate` works inside a non-interactive script.
CONDA_BASE="$(conda info --base)"
# shellcheck disable=SC1091
source "$CONDA_BASE/etc/profile.d/conda.sh"

# ---- One-time env setup --------------------------------------------------
# `conda env list` lines look like:  "rootoftheworld   * /path/to/env"
# The awk grabs the first field (the env name) and grep -qx matches exact.
if ! conda env list | awk 'NF && $1 !~ /^#/ {print $1}' | grep -qx "$ENV_NAME"; then
    echo "==> Creating conda environment '$ENV_NAME' from environment.yml ..."
    conda env create -f environment.yml
    echo "==> Installing the package in editable mode ..."
    conda run -n "$ENV_NAME" pip install -e .
    echo "==> Setup complete."
fi

# ---- Cache the env's python path so the next launch hits the fast path ---
ENV_PYTHON="$(conda run -n "$ENV_NAME" python -c 'import sys; print(sys.executable)' | tr -d '\r\n')"
echo "$ENV_PYTHON" > "$CACHE_FILE"

# ---- Launch --------------------------------------------------------------
exec "$ENV_PYTHON" -m rootoftheworld
