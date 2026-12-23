#!/usr/bin/env bash
# Builds app.tar.gz: backend, frontend, every Python wheel, and SHA-256 sums.
# The same commit and lock file give the same bytes.
#
# Usage, from the repository root: packaging/build_app.sh dist/app.tar.gz
# Needs pip and Internet access. The target VM needs neither PyPI nor a compiler.
set -euo pipefail

out=${1:?usage: build_app.sh OUTPUT.tar.gz}
root=$(cd "$(dirname "$0")/.." && pwd)
lock="$root/packaging/requirements.lock"
python_version=${TARGET_PYTHON:-3.12}   # Ubuntu 24.04

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/release/wheels" "$(dirname "$out")"

cp -r "$root/backend/app" "$work/release/app"
cp -r "$root/frontend" "$work/release/frontend"
cp "$lock" "$work/release/requirements.lock"
find "$work" -name __pycache__ -type d -prune -exec rm -rf {} +

# Wheels are kept on the build machine: one folder per lock file and Python version.
# The hashes are checked each time, even for a kept file.
cache="${HS_WHEEL_CACHE:-$HOME/.cache/hackshield}/$(sha256sum "$lock" | cut -c1-16)-$python_version"
download() {
  python3 -m pip download -q --no-deps --require-hashes --only-binary=:all: \
    --python-version "$python_version" \
    --platform manylinux2014_x86_64 --platform manylinux_2_17_x86_64 \
    --platform manylinux_2_28_x86_64 --platform any \
    -r "$lock" "$@"
}
if [[ -d "$cache" ]] && download --no-index --find-links "$cache" -d "$work/release/wheels" 2>/dev/null; then
  echo "Python packages: local cache, no Internet needed" >&2
else
  rm -rf "$work/release/wheels"; mkdir "$work/release/wheels"
  download --retries 5 --timeout 30 -d "$work/release/wheels"
  mkdir -p "$(dirname "$cache")"
  rm -rf "$cache"; cp -r "$work/release/wheels" "$cache"
  echo "Python packages: downloaded and kept" >&2
fi

(cd "$work/release" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs sha256sum > SHA256SUMS)

tar --sort=name --mtime='UTC 2026-01-01' --owner=0 --group=0 --numeric-owner \
  --mode='u=rwX,go=rX' -C "$work" -cf - release | gzip -n > "$out"
sha256sum "$out"
