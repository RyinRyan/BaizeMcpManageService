#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
name=${serviceName:-BaizeMcpManageService}
case "$name" in
  *[!A-Za-z0-9_.-]*) echo "Invalid serviceName" >&2; exit 2 ;;
esac
output="${name}_$(date +%s).tar.gz"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
git archive --format=tar HEAD > "$stage/source.tar"
mkdir "$stage/app"
tar -xf "$stage/source.tar" -C "$stage/app"
for file in main.py config.yaml requirements.txt app.sh; do
  test -f "$stage/app/$file" || { echo "Missing $file" >&2; exit 1; }
done
chmod +x "$stage/app/app.sh"
tar -czf "$stage/package.tar.gz" -C "$stage/app" .
mv "$stage/package.tar.gz" "$output"
echo "$output"
