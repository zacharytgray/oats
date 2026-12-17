#!/bin/bash
set -eu
mkdir -p dist
cp index.html style.css oats.svg dist/
rsvg-convert -w 128 -h 128 oats.svg > oats.png
tsc --ignoreConfig --strict --target es2022 --module es2022 --outDir dist app.ts
cargo build --release --locked -j6
