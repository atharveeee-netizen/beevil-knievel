#!/bin/sh
set -eu
dest=${BEE_CMSIS_DIR:-"$(cd "$(dirname "$0")/.." && pwd)/build/cmsis"}
fetch_pin() {
    d="$dest/$1"
    if [ ! -d "$d/.git" ]; then
        mkdir -p "$d"
        git -C "$d" init -q
        git -C "$d" remote add origin "https://github.com/ARM-software/$1.git"
    fi
    if [ "$(git -C "$d" rev-parse --verify HEAD 2>/dev/null || true)" != "$2" ]; then
        git -C "$d" fetch --filter=blob:none --depth=1 origin "$2"
        git -C "$d" sparse-checkout init --cone
        git -C "$d" sparse-checkout set $3
        git -C "$d" checkout --detach "$2"
    fi
    test "$(git -C "$d" rev-parse HEAD)" = "$2"
}
fetch_pin CMSIS-DSP 9f64ba31591e527c505951943b4b95b0eb2f834b "Include PrivateInclude Source/CommonTables Source/TransformFunctions"
fetch_pin CMSIS_5 55b19837f5703e418ca37894d5745b1dc05e4c91 "CMSIS/Core/Include"
