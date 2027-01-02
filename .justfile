#!/usr/bin/env -S just --justfile

set minimum-version := '1.55.0'

set default-list
set default-script
set lazy
set quiet
set script-interpreter := ['bash', '-euo', 'pipefail']
set shell := ['bash', '-euo', 'pipefail', '-c']

[group: 'k8s-bootstrap']
mod k8s-bootstrap "kubernetes/bootstrap"

[group: 'k8s']
mod k8s "kubernetes"

[group: 'talos']
mod talos "kubernetes/talos"

[private]
log lvl msg *args:
    gum log -t rfc3339 -s -l "{{ lvl }}" "{{ msg }}" {{ args }}

# `op inject` asks for a login even when there is nothing to fill in, as in the schematics.
[private]
template file *args:
    rendered="$(minijinja-cli "{{ file }}" {{ args }})"; \
    if [[ "${rendered}" == *op://* ]]; then op inject <<< "${rendered}"; else printf '%s\n' "${rendered}"; fi
