#!/usr/bin/env bash
# Compare every Talos node's render at a base git ref with its render in the working tree.
#
# Stage 8 of docs/plan.md ran it with BASE 9cf47ffb, the last commit rendering through `op inject`
# (1Password unlocked), against the working tree rendering through scripts/openbao/inject.py (an
# OpenBao token with kv/admin/talos); with a later BASE both sides render through OpenBao. Each
# render goes from `just talos render-config` straight into a hash; nothing is written to disk or
# printed but the node, the render's size, how many references were left unresolved and the
# verdict. It fails if the two trees have different nodes or any render fails.
#
# Usage, from the repository root: scripts/openbao/talos_render_check.sh BASE
set -euo pipefail

if [[ $# -ne 1 ]]; then
    echo "usage: $0 BASE (a git ref; 9cf47ffb is the last one rendering through op inject)" >&2
    exit 2
fi
base="$1"
repo="$(git rev-parse --show-toplevel)"
tmp="$(mktemp -d)"
cleanup() {
    git -C "$repo" worktree remove --force "$tmp/base" >/dev/null 2>&1 || true
    rm -rf "$tmp"
}
trap cleanup EXIT
git -C "$repo" worktree add --detach --quiet "$tmp/base" "$base"

nodes() {
    (cd "$1" && find kubernetes/talos/nodes -mindepth 2 -maxdepth 2 -name '*.yaml.j2' | sort)
}
old_nodes="$(nodes "$tmp/base")"
new_nodes="$(nodes "$repo")"
if [[ "$old_nodes" != "$new_nodes" ]]; then
    echo "the node templates differ:" >&2
    diff <(echo "$old_nodes") <(echo "$new_nodes") >&2 || true
    exit 1
fi

# size, unresolved references, sha256 of stdin; the hash stays inside this script.
digest() {
    python3 -c 'import hashlib, sys
t = sys.stdin.buffer.read()
print(len(t), t.count(b"op://") + t.count(b"kv:kv:"), hashlib.sha256(t).hexdigest())'
}

status=0
while read -r path; do
    node="$(basename "$path" .yaml.j2)"
    if ! old="$(cd "$tmp/base" && just talos render-config "$node" | digest)"; then
        echo "$node: the render at $base failed" >&2
        status=1
        continue
    fi
    if ! new="$(cd "$repo" && just talos render-config "$node" | digest)"; then
        echo "$node: the render in the working tree failed" >&2
        status=1
        continue
    fi
    read -r old_size old_left old_hash <<< "$old"
    read -r new_size new_left new_hash <<< "$new"
    verdict=same
    if [[ "$old_hash" != "$new_hash" ]]; then
        verdict=DIFFERS
    fi
    if [[ "$old_size" -eq 0 || "$new_size" -eq 0 || "$old_left" -ne 0 || "$new_left" -ne 0 ]]; then
        verdict="INCOMPLETE ($verdict)"
    fi
    [[ "$verdict" == same ]] || status=1
    echo "$node: old ${old_size} bytes, ${old_left} unresolved; new ${new_size} bytes, ${new_left} unresolved; $verdict"
done <<< "$new_nodes"
exit "$status"
