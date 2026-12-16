#!/bin/sh
# Starts OpenBao and rotates its audit log every night at 00:05: renames the file, sends
# OpenBao SIGHUP (it reopens the file), compresses the old one, deletes those older than 90
# days. dumb-init (PID 1) forwards signals to every process here, so this shell waits for
# OpenBao to stop on SIGTERM, and a forwarded SIGHUP only reaches OpenBao.
bao server -config=/openbao/config/config.hcl &
bao_pid=$!
trap ':' HUP
trap 'kill -TERM "$bao_pid" 2>/dev/null' TERM INT
(
  trap ':' HUP
  cd /openbao/audit || exit 1
  while :; do
    now=$(date +%s)
    next=$(date -d "$(date +%Y-%m-%d) 00:05:00" +%s)
    [ "$next" -gt "$now" ] || next=$((next + 86400))
    sleep $((next - now)) &
    wait $!
    old="audit-$(date -d @$((next - 86400)) +%Y-%m-%d).log"
    if [ -s audit.log ] && [ ! -e "$old" ]; then
      mv audit.log "$old" && kill -HUP "$bao_pid" && sleep 5 && gzip "$old" ||
        echo "audit log rotation failed" >&2
    fi
    find . -name 'audit-*.log.gz' -mtime +90 -delete
  done
) &
rot_pid=$!
rc=0
wait "$bao_pid" || rc=$?
while kill -0 "$bao_pid" 2>/dev/null; do wait "$bao_pid" || rc=$?; done
kill "$rot_pid" 2>/dev/null
exit "$rc"
