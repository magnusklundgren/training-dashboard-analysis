#!/bin/sh
# Fetch new data, then rebuild the page. If fetching fails, the old page stays as it was.
set -e
cd "$(dirname "$0")"
python3 fetch.py
python3 build.py
