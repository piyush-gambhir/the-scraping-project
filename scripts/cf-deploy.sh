#!/usr/bin/env bash
# Safe Cloudflare static site deployer for the 4 public "everything" repos.
# Usage: ./scripts/cf-deploy.sh <web-package-dir>
set -euo pipefail

DIR="${1:?usage: cf-deploy.sh <web-package-dir>}"
case "$DIR" in
  *backend*|*apps/api*|*workers/*)
    echo "Refusing to deploy API/worker directory '$DIR': no APIs are hosted for the 4 Cloudflare sites." >&2
    exit 1
    ;;
esac

if [[ ! -f "$DIR/wrangler.jsonc" && ! -f "$DIR/wrangler.toml" ]]; then
  echo "No wrangler config found in '$DIR'." >&2
  exit 1
fi

if [[ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]]; then
  ACCT="$(wrangler whoami 2>/dev/null | python3 -c '
import re, sys
for line in sys.stdin:
    if "piyushgambhir" in line.lower():
        for part in re.split(r"[|│]", line):
            part = part.strip()
            if re.fullmatch(r"[0-9a-f]{32}", part):
                print(part)
                sys.exit(0)
' || true)"
  if [[ -z "$ACCT" ]]; then
    echo "Could not resolve piyushgambhir CLOUDFLARE_ACCOUNT_ID from 'wrangler whoami'." >&2
    exit 1
  fi
  export CLOUDFLARE_ACCOUNT_ID="$ACCT"
fi

echo "Deploying '$DIR' using CLOUDFLARE_ACCOUNT_ID=$CLOUDFLARE_ACCOUNT_ID via pnpm run deploy"
(cd "$DIR" && pnpm run deploy)
