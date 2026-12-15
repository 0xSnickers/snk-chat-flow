#!/usr/bin/env bash
# 首次安装：复制 .env、用 uv 创建 .venv 并安装依赖
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required; install it from https://docs.astral.sh/uv/getting-started/installation/ and rerun ./scripts/setup.sh." >&2
  exit 1
fi

[ -f .env ] || { cp .env.example .env; echo "created .env from .env.example"; }
uv sync
