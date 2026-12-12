#!/usr/bin/env bash
# Dependencies are installed from PyPI/npm on the recipient's computer, never vendored.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "${1:-}" in ''|--check) ;; *) printf 'Usage: bash scripts/install.sh [--check]\n'; exit 2;; esac
missing=0
for tool in python3 ffmpeg ffprobe curl bash awk node npm npx; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'MISSING: %s\n' "$tool"; missing=1
  fi
done
if command -v node >/dev/null 2>&1; then
  node_version="$(node --version)"
  node_major="${node_version#v}"; node_major="${node_major%%.*}"
  if ! [[ "$node_major" =~ ^[0-9]+$ ]] || [ "$node_major" -lt 22 ]; then
    printf 'MISSING: Node 22+ (found %s)\n' "$node_version"; missing=1
  fi
fi
if [ "$missing" -ne 0 ]; then
  printf 'Install the executables as described in docs/GUIDE.md and repeat.\n'; exit 1
fi
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"'
if ! ffmpeg -hide_banner -filters 2>/dev/null | grep -q ' drawtext '; then
  printf 'WARNING: FFmpeg without the drawtext filter (libfreetype): the contact sheet comes out without number and timecode in the cells. Reinstall FFmpeg with freetype (Homebrew: brew reinstall ffmpeg; Ubuntu: apt install ffmpeg).\n'
fi
if [ "${1:-}" = "--check" ]; then
  printf 'Installer prerequisites found; check does not install nor test network/login.\n'
  exit 0
fi
python3 -m venv "$ROOT/.venv"
python_version="$("$ROOT/.venv/bin/python" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')"
if ! "$ROOT/.venv/bin/python" -m pip install -r "$ROOT/requirements.txt"; then
  printf 'Failed to install the Python dependencies: your Python is %s; the pinned set was validated on Python 3.11–3.13.\n' "$python_version" >&2
  printf 'Create the venv with an interpreter in that range or update requirements.txt as a reviewed set.\n' >&2
  exit 1
fi
"$ROOT/.venv/bin/python" -c 'import yt_dlp, yt_dlp_ejs, curl_cffi; print("yt-dlp, EJS and TikTok transport imported")'
# Install the reviewed dependency tree locally, without global npm changes.
mkdir -p "$ROOT/.tools"
cp "$ROOT/package.json" "$ROOT/package-lock.json" "$ROOT/.tools/"
npm --cache "$ROOT/.tools/npm-cache" ci --prefix "$ROOT/.tools" --ignore-scripts --no-audit --no-fund
bash "$ROOT/scripts/playwright.sh" --version
PATH="$ROOT/.venv/bin:$PATH" "$ROOT/.venv/bin/python" "$ROOT/scripts/gb.py" doctor
printf '\nDependencies installed in .venv/ and .tools/, they are not part of the distribution files.\n'
printf 'Existing browser: follow docs/GUIDE.md to reuse the authorized session.\n'
