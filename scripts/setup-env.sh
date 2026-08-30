#!/usr/bin/env bash
# Copies environment templates to their local, git-ignored counterparts.
# Safe to re-run: existing files are never overwritten.
set -euo pipefail

cd "$(dirname "$0")/.."

copy_if_missing() {
  local src="$1"
  local dest="$2"
  if [ -f "$dest" ]; then
    echo "Skipping $dest (already exists)"
  else
    cp "$src" "$dest"
    echo "Created $dest"
  fi
}

copy_if_missing ".env.example" ".env"
copy_if_missing "backend/.env.example" "backend/.env"
copy_if_missing "frontend/.env.example" "frontend/.env.local"

echo "Done. Review the created .env files before running docker compose up."
