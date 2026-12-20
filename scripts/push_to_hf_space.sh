#!/usr/bin/env bash
# Push this repo to a Hugging Face Docker Space, adding the Space config header to its README.
# Usage: scripts/push_to_hf_space.sh <hf-username>/<space-name>
# Needs: a Space created as "Docker / Blank", and a Hugging Face write token for git (asked by git).
set -euo pipefail
SPACE="${1:?usage: $0 <hf-username>/<space-name>}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

git -C "$ROOT" archive HEAD | tar -x -C "$TMP"
rm -f "$TMP/.env"
{
  printf -- '---\ntitle: Shipnotes\nemoji: 📦\ncolorFrom: green\ncolorTo: blue\nsdk: docker\napp_port: 7860\npinned: false\n---\n\n'
  cat "$ROOT/README.md"
} > "$TMP/README.md"

cd "$TMP"
git init -q -b main
git add -A
git -c user.name="Vishal N" -c user.email="noreply@example.invalid" commit -q -m "Deploy Shipnotes"
git push --force "https://huggingface.co/spaces/$SPACE" main
echo "Pushed. Watch the build under the Space's Logs tab."
