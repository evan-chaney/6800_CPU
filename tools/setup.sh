#!/usr/bin/env bash
# Rebuild the reference toolchain from scratch into tools/build/.
#   - board6800: the Fuzix Compiler Kit 6800 core (unmodified) + our board wrapper
#   - as6800 / ld6800 / nm6800: Fuzix-Bintools (for cross-checking assemblers)
# Needs: git, a C compiler, make.  Network access to github.com for the clones.
set -euo pipefail

FCK_URL=https://github.com/EtchedPixels/Fuzix-Compiler-Kit.git
FCK_REV=7b2a72edea6967e7df0b32e1e898fdea1754cc67
FBT_URL=https://github.com/EtchedPixels/Fuzix-Bintools.git
FBT_REV=791db957f9fb451dfb0b7faf8a77aa435a75ed7b

TOOLS="$(cd "$(dirname "$0")" && pwd)"
BUILD="$TOOLS/build"
SRC="$BUILD/src"
BIN="$BUILD/bin"
CC="${CC:-cc}"

fetch() {   # url rev dir
    local url=$1 rev=$2 dir=$3
    if [ ! -d "$dir/.git" ]; then
        rm -rf "$dir"
        git clone --quiet "$url" "$dir"
    fi
    git -C "$dir" fetch --quiet origin "$rev" 2>/dev/null || git -C "$dir" fetch --quiet origin
    git -C "$dir" checkout --quiet --force "$rev"
    git -C "$dir" clean --quiet -fdx
    echo "  $(basename "$dir") @ $(git -C "$dir" rev-parse HEAD)"
}

if [ "${1:-}" = "--clean" ]; then rm -rf "$BUILD"; fi
mkdir -p "$SRC" "$BIN"

echo "fetching sources"
fetch "$FCK_URL" "$FCK_REV" "$SRC/Fuzix-Compiler-Kit"
fetch "$FBT_URL" "$FBT_REV" "$SRC/Fuzix-Bintools"

echo "building board6800 (reference emulator)"
CORE="$SRC/Fuzix-Compiler-Kit/test"
# Same flags the kit uses for 6800.o; the core itself is not modified (see emu6800/PATCHES.md).
"$CC" -O2 -w -DWITH_HC11 -c "$CORE/6800.c" -o "$BUILD/6800.o"
"$CC" -O2 -Wall -pedantic -I"$CORE" -c "$TOOLS/emu6800/board6800.c" -o "$BUILD/board6800.o"
"$CC" -o "$BIN/board6800" "$BUILD/board6800.o" "$BUILD/6800.o"

echo "building Fuzix-Bintools as6800/ld6800/nm6800"
make --quiet -C "$SRC/Fuzix-Bintools" as6800 ld6800 nm6800 >/dev/null
cp "$SRC/Fuzix-Bintools/"{as6800,ld6800,nm6800} "$BIN/"

{
    echo "Fuzix-Compiler-Kit $FCK_REV"
    echo "Fuzix-Bintools     $FBT_REV"
} > "$BUILD/VERSIONS"

echo "smoke test"
"$BIN/board6800" -n 50 "$TOOLS/emu6800/smoke.s19" > "$BUILD/smoke.out"
if ! grep -q '"stop":"halt"' "$BUILD/smoke.out"; then
    echo "board6800 smoke test failed:"; cat "$BUILD/smoke.out"; exit 1
fi
echo "done: binaries in $BIN"
