#!/bin/sh
# Runs the pipeline at start and then every day at 00:30 UTC. Each run is logged in
# /data/logs/pipeline-<date>.log and its outcome written to /data/status.json, which the UGT
# page shows through the API, so a failed run is visible.
mkdir -p /data/logs
while true; do
  day=$(date -u +%Y-%m-%d); start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  if sh /app/pipeline.sh > "/data/logs/pipeline-$day.log" 2>&1; then ok=true; else ok=false; fi
  printf '{"last_start":"%s","last_end":"%s","ok":%s,"log":"logs/pipeline-%s.log"}\n' \
    "$start" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$ok" "$day" > /data/status.json
  next=$(date -u -d "$(date -u -d tomorrow +%Y-%m-%d) 00:30" +%s)
  sleep $((next - $(date -u +%s)))
done
