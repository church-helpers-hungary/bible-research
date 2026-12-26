#!/usr/bin/env bash
# End-to-end UpCloud GPU embedding runner with automatic teardown failsafe.
# Usage: ./infra/run.sh
set -euo pipefail
export PATH="/opt/homebrew/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$SCRIPT_DIR"

if [ -f "$HOME/.upcloud.env" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$HOME/.upcloud.env"
  set +a
fi

TOFU_BIN="${TOFU_BIN:-$(command -v tofu || command -v terraform)}"
SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -i $HOME/.ssh/id_rsa"

ISODATE() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

START_EPOCH=$(date +%s)

cleanup() {
  local exit_code=$?
  echo ""
  echo "[$(ISODATE)] Executing automatic teardown of UpCloud GPU server (exit_code=$exit_code)..."
  cd "$SCRIPT_DIR"
  "$TOFU_BIN" destroy -auto-approve || true
  local end_epoch
  end_epoch=$(date +%s)
  local elapsed=$((end_epoch - START_EPOCH))
  echo "[$(ISODATE)] Teardown complete. Total server wall time: ${elapsed}s (~$(( (elapsed + 59) / 60 )) min)."
  exit "$exit_code"
}
trap cleanup EXIT INT TERM

echo "[$(ISODATE)] Initializing OpenTofu..."
"$TOFU_BIN" init -upgrade=false

echo "[$(ISODATE)] Provisioning UpCloud L40S GPU server..."
"$TOFU_BIN" apply -auto-approve
IP=$("$TOFU_BIN" output -raw ip)
echo "[$(ISODATE)] Server provisioned at IP: $IP"

echo "[$(ISODATE)] Waiting for SSH on root@$IP..."
until ssh $SSH_OPTS "root@$IP" "mkdir -p /data/in /data/out" >/dev/null 2>&1; do
  sleep 3
done

echo "[$(ISODATE)] Ensuring rsync is available on root@$IP..."
ssh $SSH_OPTS "root@$IP" "command -v rsync >/dev/null 2>&1 || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rsync)"

echo "[$(ISODATE)] Uploading chunk bundles and src/embed.py to root@$IP:/data/in/..."
rsync -avz -e "ssh $SSH_OPTS" \
  "$ROOT_DIR/data/chunks/revised-karoli-2011__xlmr__prefixes.json" \
  "$ROOT_DIR/data/chunks/bsb__xlmr__prefixes.json" \
  "$ROOT_DIR/data/chunks/queries_reviewed_bundle.json" \
  "$ROOT_DIR/data/chunks/revised-karoli-2011__xlmr.json" \
  "$ROOT_DIR/data/chunks/bsb__xlmr.json" \
  "$ROOT_DIR/src/embed.py" \
  "root@$IP:/data/in/"

ssh $SSH_OPTS "root@$IP" "touch /data/in/READY"
echo "[$(ISODATE)] /data/in/READY touched. Monitoring GPU progress..."

until ssh $SSH_OPTS "root@$IP" "test -f /data/out/DONE || test -f /data/out/FAILED"; do
  ssh $SSH_OPTS "root@$IP" "tail -n 6 /data/out/embed_run.log 2>/dev/null || tail -n 6 /var/log/bible-embed.log 2>/dev/null || true"
  sleep 20
done

if ssh $SSH_OPTS "root@$IP" "test -f /data/out/FAILED"; then
  echo "ERROR: Remote embedding job failed! Dumping embed_run.log:"
  ssh $SSH_OPTS "root@$IP" "cat /data/out/embed_run.log 2>/dev/null || cat /var/log/bible-embed.log"
  exit 1
fi

echo "[$(ISODATE)] /data/out/DONE detected! Downloading vectors/..."
mkdir -p "$ROOT_DIR/vectors"
rsync -avz --partial -e "ssh $SSH_OPTS" "root@$IP:/data/out/" "$ROOT_DIR/vectors/"

echo "[$(ISODATE)] Verifying SHA-256 checksums against vectors/manifest.sha256..."
(
  cd "$ROOT_DIR/vectors"
  shasum -a 256 -c manifest.sha256 >/dev/null
)
echo "[$(ISODATE)] Checksum verification PASSED for all files in vectors/manifest.sha256!"
# Trap cleanup will now destroy the server automatically
