#!/usr/bin/env bash
# Classification video input: the first 12 MNIST test images, batch 4, in all
# three modes (0 CPU only, 1 CPU-fed, 2 DMA) on the RTL SoC. Every run is
# checked against the integer model. Output: build/classify/m<mode>/out.txt
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
IMAGES=12 MODES="0 1 2" BATCHES=4 OUT=build/classify/s3.jsonl bash soc/run_s3.sh > /dev/null
mkdir -p build/classify
for m in 0 1 2; do rm -rf build/classify/m$m; cp -r build/soc/s3_m${m}_b4 build/classify/m$m; done
cat build/classify/s3.jsonl | cut -c1-160
