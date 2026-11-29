#!/usr/bin/env bash
# Generate the Python gRPC stubs from proto/ into libs/proto.
#
#   scripts/gen-proto.sh
#
# The stubs are committed, so that the Dockerfiles need no code generation.
# CI runs this script and fails if the result differs from the committed files.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/libs/proto/src"

cd "$ROOT"
# Stale stubs of a removed .proto would otherwise survive
find "$OUT/mewlytics" -name '*_pb2*.py*' -delete
# grpcio-tools comes from the workspace dev group, at the version of uv.lock
uv run --locked python -m grpc_tools.protoc \
  --proto_path=proto \
  --python_out="$OUT" \
  --pyi_out="$OUT" \
  --grpc_python_out="$OUT" \
  $(find proto -name '*.proto' | sort)
echo "stubs written to libs/proto/src"
