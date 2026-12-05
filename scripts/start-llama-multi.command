#!/usr/bin/env bash
# Multi-model llama-server launcher

exec llama-server \
  --models-dir "$HOME/models" \
  --models-autoload \
  --models-max 2 \
  --jinja \
  -fa on \
  -ctk q8_0 -ctv q8_0 \
  -ngl 99 \
  -c 32768 \
  -b 1024 -ub 512 \
  --slots \
  --host 127.0.0.1 \
  --port 8080
