#!/usr/bin/env bash
# Checks that this machine can run the project.
# Exits 1 if something required is missing. Warnings do not fail it.
set -u

failed=0
ok()   { echo "OK    $1"; }
warn() { echo "WARN  $1"; }
fail() { echo "FAIL  $1"; failed=1; }

if ! command -v docker >/dev/null 2>&1; then
  fail "Docker is not installed"
elif ! docker info >/dev/null 2>&1; then
  fail "Docker is installed, but the daemon cannot be reached"
else
  ok "Docker $(docker version --format '{{.Server.Version}}')"
fi

if docker compose version >/dev/null 2>&1; then
  ok "Docker Compose $(docker compose version --short)"
else
  fail "Docker Compose is not installed"
fi

for port in 3000 8000; do
  if ! listeners=$(ss -H -ltn "sport = :$port" 2>/dev/null); then
    fail "cannot check port $port (is ss installed?)"
  elif [ -n "$listeners" ]; then
    fail "port $port is in use"
  else
    ok "port $port is free"
  fi
done

memory_kb=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
memory="$((${memory_kb:-0} / 1024)) MB of memory available"
if [ "${memory_kb:-0}" -lt $((2 * 1024 * 1024)) ]; then
  warn "$memory (below 2 GB)"
else
  ok "$memory"
fi

disk_kb=$(df -Pk . | awk 'NR == 2 {print $4}')
disk="$((${disk_kb:-0} / 1024 / 1024)) GB of disk free"
if [ "${disk_kb:-0}" -lt $((10 * 1024 * 1024)) ]; then
  warn "$disk (below 10 GB)"
else
  ok "$disk"
fi

exit "$failed"
