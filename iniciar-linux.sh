#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

missing=()
for program in python3 pactl pacat ffmpeg; do
    if ! command -v "$program" > /dev/null 2>&1; then
        missing+=("$program")
    fi
done
if (( ${#missing[@]} )); then
    printf 'Faltan estas dependencias: %s\nConsultá README.md para instalarlas.\n' "${missing[*]}" >&2
    exit 1
fi
if ! python3 -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    printf 'Se requiere Python 3.10 o posterior con Tkinter. Consultá README.md.\n' >&2
    exit 1
fi

exec python3 main.py
