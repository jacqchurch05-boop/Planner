#!/bin/sh
cd "$(dirname "$0")"
( sleep 1; open http://localhost:4173/index.html 2>/dev/null || true ) &
python3 server.py
