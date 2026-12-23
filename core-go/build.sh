#!/bin/sh
# Builds the stop service. The same source and the same Go version always give the same bytes, so anybody can check the
# fingerprints in SHA256SUMS. Needs only Go (https://go.dev/dl), no other library.
set -e
cd "$(dirname "$0")"
mkdir -p bin
export CGO_ENABLED=0 GOARCH=amd64
for os in linux windows; do
  out=bin/aibrain-core-$os-amd64; [ $os = windows ] && out=$out.exe
  GOOS=$os go build -trimpath -buildvcs=false -ldflags "-s -w" -o "$out" .
done
(cd bin && sha256sum aibrain-core-* > SHA256SUMS && cat SHA256SUMS)
