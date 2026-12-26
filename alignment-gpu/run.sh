#!/usr/bin/env bash
# End-to-end UpCloud GPU Hungarian Word Alignment with automatic teardown failsafe.
# Usage: ./run.sh
set -euo pipefail
export PATH="/opt/homebrew/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$SCRIPT_DIR"

# Source UpCloud credentials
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

# FAILSAFE TEARDOWN TRAP
cleanup() {
  local exit_code=$?
  echo ""
  echo "======================================================================"
  echo "[$(ISODATE)] Executing AUTOMATIC TEARDOWN of UpCloud GPU server (exit_code=$exit_code)..."
  echo "======================================================================"
  cd "$SCRIPT_DIR"
  "$TOFU_BIN" destroy -auto-approve || true
  local end_epoch
  end_epoch=$(date +%s)
  local elapsed=$((end_epoch - START_EPOCH))
  echo "[$(ISODATE)] Server destroyed. Total elapsed time: ${elapsed}s (~$(( (elapsed + 59) / 60 )) min)."
  exit "$exit_code"
}
trap cleanup EXIT INT TERM

echo "======================================================================"
echo "[$(ISODATE)] Starting Automated UpCloud Hungarian Alignment Runner"
echo "======================================================================"

# Step 1: Ensure input bundle is built locally
if [ ! -f "$SCRIPT_DIR/input_bundle.json.gz" ]; then
  echo "[$(ISODATE)] Generating input_bundle.json.gz locally..."
  python3 "$SCRIPT_DIR/prepare_input.py"
fi

# Step 2: Initialize & Apply Terraform
echo "[$(ISODATE)] Initializing OpenTofu/Terraform..."
"$TOFU_BIN" init -upgrade=false

echo "[$(ISODATE)] Provisioning UpCloud L40S GPU server in fi-hel2..."
"$TOFU_BIN" apply -auto-approve
IP=$("$TOFU_BIN" output -raw ip)
echo "[$(ISODATE)] UpCloud server successfully provisioned at IP: $IP"

# Step 3: Wait for SSH
echo "[$(ISODATE)] Waiting for SSH connectivity on root@$IP..."
until ssh $SSH_OPTS "root@$IP" "mkdir -p /data/in /data/out" >/dev/null 2>&1; do
  sleep 4
done
echo "[$(ISODATE)] SSH connection established."

# Step 4: Ensure rsync is installed
ssh $SSH_OPTS "root@$IP" "command -v rsync >/dev/null 2>&1 || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rsync)"

# Step 5: Upload code and input bundle
echo "[$(ISODATE)] Uploading input_bundle.json.gz and align_gpu.py to root@$IP:/data/in/..."
rsync -avz -e "ssh $SSH_OPTS" \
  "$SCRIPT_DIR/input_bundle.json.gz" \
  "$SCRIPT_DIR/align_gpu.py" \
  "root@$IP:/data/in/"

# Step 6: Trigger the execution
ssh $SSH_OPTS "root@$IP" "touch /data/in/READY"
echo "[$(ISODATE)] /data/in/READY created. GPU job starting..."

# Step 7: Monitor progress
echo "[$(ISODATE)] Streaming logs from root@$IP..."
until ssh $SSH_OPTS "root@$IP" "test -f /data/out/DONE || test -f /data/out/FAILED"; do
  ssh $SSH_OPTS "root@$IP" "tail -n 8 /data/out/align_run.log 2>/dev/null || tail -n 8 /var/log/bible-align.log 2>/dev/null || true"
  sleep 15
done

# Step 8: Check exit status
if ssh $SSH_OPTS "root@$IP" "test -f /data/out/FAILED"; then
  echo "[$(ISODATE)] ERROR: Remote alignment job FAILED! Dumping log:"
  ssh $SSH_OPTS "root@$IP" "cat /data/out/align_run.log 2>/dev/null || cat /var/log/bible-align.log"
  exit 1
fi

echo "[$(ISODATE)] /data/out/DONE detected! Downloading output artifacts..."
mkdir -p "$SCRIPT_DIR/output"
rsync -avz --partial -e "ssh $SSH_OPTS" "root@$IP:/data/out/" "$SCRIPT_DIR/output/"

echo "[$(ISODATE)] Alignment outputs downloaded successfully to $SCRIPT_DIR/output/!"
if [ -f "$SCRIPT_DIR/output/alignment_stats.json" ]; then
  echo "=== Alignment Statistics ==="
  cat "$SCRIPT_DIR/output/alignment_stats.json"
  echo ""
fi

echo "[$(ISODATE)] Execution finished successfully."
# Exiting triggers the `cleanup` trap, which destroys the UpCloud server automatically.
