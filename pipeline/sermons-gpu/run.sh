#!/usr/bin/env bash
# Provision an UpCloud L40S, embed the sermon chunks with bge-m3, download vectors.npy, destroy the server.
# Usage: pipeline/sermons-gpu/run.sh     (needs pipeline/sermons-corpus/out/embed_in.jsonl.gz from chunk_sermons.py)
set -euo pipefail
export PATH="/opt/homebrew/bin:$PATH"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$DIR"
[ -f "$HOME/.upcloud.env" ] && { set -a; source "$HOME/.upcloud.env"; set +a; }
IN="$DIR/../sermons-corpus/out/embed_in.jsonl.gz"; [ -f "$IN" ] || { echo "missing $IN - run chunk_sermons.py"; exit 1; }
TOFU="${TOFU_BIN:-$(command -v tofu || command -v terraform)}"
SSH="ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -i $HOME/.ssh/id_rsa"
log() { echo "[$(date -u +%FT%TZ)] $*"; }
START=$(date +%s)
cleanup() { rc=$?; log "TEARDOWN (exit $rc)"; cd "$DIR"; "$TOFU" destroy -auto-approve || log "!! destroy failed - check the UpCloud panel"; log "elapsed $(( $(date +%s) - START ))s"; exit $rc; }
trap cleanup EXIT INT TERM

"$TOFU" init -upgrade=false >/dev/null
log "provisioning L40S"; "$TOFU" apply -auto-approve >/dev/null
IP=$("$TOFU" output -raw ip); log "server $IP"
until $SSH "root@$IP" "mkdir -p /data/in /data/out" >/dev/null 2>&1; do sleep 4; done
$SSH "root@$IP" "command -v rsync >/dev/null || (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rsync)"
log "uploading"; rsync -az -e "$SSH" "$IN" "$DIR/embed_sermons.py" "root@$IP:/data/in/"
$SSH "root@$IP" "touch /data/in/READY"; log "job started"
until $SSH "root@$IP" "test -f /data/out/DONE || test -f /data/out/FAILED"; do
  $SSH "root@$IP" "tail -n 2 /data/out/run.log 2>/dev/null || tail -n 2 /var/log/bible-sermons.log" || true; sleep 20
done
if $SSH "root@$IP" "test -f /data/out/FAILED"; then log "FAILED:"; $SSH "root@$IP" "tail -n 40 /data/out/run.log /var/log/bible-sermons.log"; exit 1; fi
mkdir -p "$DIR/output"; rsync -az -e "$SSH" "root@$IP:/data/out/" "$DIR/output/"
log "downloaded:"; cat "$DIR/output/stats.json"; echo
