#!/usr/bin/env bash
# Idempotent, repo-local Silo CLI setup for team laptops, plus optional read-only WhatsApp.
# Setup doesn't sync anything into idli: `idli sync ...` does, with the folders and groups you name.
# Examples:
#   ./setup.sh --config ~/Downloads/silo-team-config.tar.gz --account you@example.org
#   ./setup.sh                    # re-run anytime; if WhatsApp is linked, fetches what's new and lists your groups
#   ./setup.sh --whatsapp         # also link WhatsApp now if it isn't (prints a page to scan and waits)
#   ./setup.sh --no-whatsapp      # skip WhatsApp
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WA_MODE="auto"   # auto | require | skip
PASS_ARGS=()

for arg in "$@"; do
  case "$arg" in
    --no-whatsapp) WA_MODE="skip" ;;
    --whatsapp)    WA_MODE="require" ;;
    *)             PASS_ARGS+=("$arg") ;;
  esac
done

python3 "$ROOT/deployment/team/install.py" "${PASS_ARGS[@]}"

if [ "$WA_MODE" = "skip" ]; then
  exit 0
fi

# Skip starting the WhatsApp bridge if the caller only asked for --help
for arg in "${PASS_ARGS[@]+"${PASS_ARGS[@]}"}"; do
  case "$arg" in
    -h|--help) exit 0 ;;
  esac
done

if [ "$WA_MODE" = "require" ]; then
  "$ROOT/bridges/whatsapp/start.sh"
elif command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo ""
  "$ROOT/bridges/whatsapp/start.sh" --if-linked || echo "(WhatsApp skipped; setup itself is done.)"
else
  echo ""
  echo "Note: Docker is not installed or running, so WhatsApp is skipped."
  echo "      Gmail, Calendar, and Drive work without Docker. To add WhatsApp later: ./setup.sh --whatsapp"
fi
