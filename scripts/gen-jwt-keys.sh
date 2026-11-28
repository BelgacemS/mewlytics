#!/usr/bin/env bash
# Generate the RSA key pair that signs the access tokens issued by auth.
#
#   scripts/gen-jwt-keys.sh <dir>   writes <dir>/private.pem and <dir>/public.pem
#
# Existing keys are never overwritten. scripts/create-secrets.sh calls it for the
# cluster, in a temporary directory: the keys then only live in the Secret. For a
# run of auth outside the cluster, use generated/jwt (see .env.example).
set -euo pipefail

die() {
  echo "error: $*" >&2
  exit 1
}

main() {
  [[ $# -eq 1 ]] || die "usage: $0 <dir>"
  local dir="$1" err
  [[ ! -e "$dir/private.pem" ]] || die "$dir/private.pem exists, not overwritten"

  umask 077
  mkdir -p "$dir"
  # OpenSSL prints a progress bar on stderr: only show it when something fails
  if ! err="$(openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 \
    -out "$dir/private.pem" 2>&1)"; then
    echo "$err" >&2
    die "key generation failed"
  fi
  openssl pkey -in "$dir/private.pem" -pubout -out "$dir/public.pem"
  echo "keys written to $dir"
}

main "$@"
