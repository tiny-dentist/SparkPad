#!/bin/bash
# Without a system MinGW compiler, use the user's configured Ubuntu package indexes.
set -euo pipefail
cd "$(dirname "$0")"
compiler=${CC:-x86_64-w64-mingw32-gcc}
if ! command -v "$compiler" >/dev/null && [[ -z ${CC:-} ]]; then
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    (cd "$work"
     apt-get download gcc-mingw-w64-x86-64-posix gcc-mingw-w64-x86-64-posix-runtime \
       mingw-w64-x86-64-dev mingw-w64-common binutils-mingw-w64-x86-64
     for pkg in *.deb; do dpkg-deb -x "$pkg" .; done)
    compiler=$work/usr/bin/x86_64-w64-mingw32-gcc-posix
fi
"$compiler" -O2 -Wall -static -o probe.exe probe.c -lole32 -luuid -ldinput8 -ldxguid -loleaut32 -lwbemuuid
