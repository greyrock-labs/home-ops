#!/bin/sh
# Before BIND starts: give the primary the newest copy of greyrock.io it can reach. A restored volume can be an hour old, and
# a server that holds a newer serial would ignore the primary until its serial has caught up.
# Tested by ../../test_zone_init.py.
set -eu
dir=${BIND_DIR:-/var/lib/bind}
config=${CONFIG_DIR:-/config}
name=greyrock.io.zone
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# RFC 1982: is serial $1 newer than $2?
newer() { d=$(( ($1 - $2 + 4294967296) % 4294967296 )); [ "$d" -gt 0 ] && [ "$d" -lt 2147483648 ]; }
serial() { awk '$4 == "SOA" && $7 ~ /^[0-9]+$/ { print $7; exit }' "$1"; }
# A whole transfer begins and ends with the SOA; the zone file gets it once.
whole() { awk '$4 == "SOA" { n++ } { last = $4 } END { exit !(n == 2 && last == "SOA") }' "$1"; }

# Finish or undo a replacement that was interrupted. zone.new exists only once it is complete.
rm -rf "$dir/zone.tmp"
if [ -d "$dir/zone.new" ]; then
  if [ -d "$dir/zone" ]; then rm -rf "$dir/zone.old"; mv "$dir/zone" "$dir/zone.old"; fi
  mv "$dir/zone.new" "$dir/zone"
fi

# What the volume has, with its journal. A damaged zone is kept, and is no candidate.
best=; damaged=; new=
if [ -d "$dir/zone" ]; then
  j=; [ ! -e "$dir/zone/$name.jnl" ] || j=-j
  if named-compilezone $j -i local -s full -o "$TMP/own" greyrock.io "$dir/zone/$name"; then best=$(serial "$TMP/own"); fi
  [ -n "$best" ] || damaged=1
fi
echo "volume: serial ${best:-none}${damaged:+, damaged}"

# "address port key-file" per line.
while read -r s port key; do
  # Only the records: dig also prints the transfer's TSIG record, which no zone file may hold.
  dig @"$s" -p "$port" greyrock.io AXFR +noall +answer +time=3 +tries=1 -k "$key" > "$TMP/axfr" || { echo "$s: no transfer"; continue; }
  whole "$TMP/axfr" || { echo "$s: no whole transfer"; continue; }
  sed '$d' "$TMP/axfr" > "$TMP/zone"
  named-checkzone -i local greyrock.io "$TMP/zone" || continue
  n=$(serial "$TMP/zone"); [ -n "$n" ] || continue
  echo "$s: serial $n"
  if [ -z "$best" ] || newer "$n" "$best"; then best=$n; cp "$TMP/zone" "$TMP/newest"; new=1; fi
done < "$config/copies"

if [ -z "$best" ]; then
  if [ -n "$damaged" ] || [ "${FIRST_INSTALL:-no}" != yes ]; then
    echo "no usable zone on the volume and no copy: refusing to start empty"; exit 1
  fi
  echo "first install: starting from the seed zone"
  cp "$config/greyrock.io.zone" "$TMP/newest"; new=1
fi
[ -n "$new" ] || { echo "keeping the volume's zone"; exit 0; }

mkdir "$dir/zone.tmp"; cp "$TMP/newest" "$dir/zone.tmp/$name"; sync
mv "$dir/zone.tmp" "$dir/zone.new"
[ ! -d "$dir/zone" ] || { rm -rf "$dir/zone.old"; mv "$dir/zone" "$dir/zone.old"; }
mv "$dir/zone.new" "$dir/zone"; sync
echo "zone replaced, serial ${best:-1}"
