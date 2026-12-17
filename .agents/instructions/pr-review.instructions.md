# Home-ops PR review conventions

The general review procedure for this repository. kritika applies it to every pull request as
the `pr-review` rule (`.kritika.yaml`); agents reviewing by hand read it too. Renovate pull
requests also get the `renovate-review` skill, which supplements this file.

## Repository policy

`AGENTS.md` is the authoritative source of project conventions (kritika offers it as context).
Follow its namespace, image-pinning, upstream-evidence and documentation rules. Do not flag
explicitly intentional patterns as concerns or "for awareness" notes. In particular:

- Application HelmReleases and Flux Kustomizations omit `metadata.namespace` on purpose; the
  namespace comes from `kubernetes/apps/<namespace>/kustomization.yaml` and
  `spec.targetNamespace`.
- A hand-made image bump uses the plain version tag without a digest; Renovate adds digests.
- OCI chart sources use `OCIRepository.spec.ref.tag` or a version selector, not digests.

## Rendered impact

konflate renders the Flux tree for every pull request and posts a status check and a comment
with the rendered diff, its cautions (data loss, immutable fields, RBAC, suspend or prune) and
image changes. Use it when the source diff hides the real change, such as a chart version bump
or a one-line values change. Treat a render failure as a blocker and surface cautions by
severity. When konflate has not reported, rendered impact is unknown, not clean.

Before claiming what a chart or Kustomization renders (a value that is or is not templated, a
label or selector that does or does not match), render it with `flate` (`flate build all
--path ./kubernetes/flux/cluster`) and read the output. A claim about rendered output that was
not checked against a render is unverified; do not report it as a finding.

## Evidence

For dependency and chart changes, check upstream release notes, changelogs or source
comparisons for breaking changes, and search this repository for affected consumers.
Distinguish verified impact from evidence that was unavailable; never present an unchecked
compatibility claim as fact.

## Renovate digest-only updates

When only `@sha256:` values change and the repository and tag stay the same, keep the review
short: a recommendation, the changed files and any real caveat. Missing OCI revision or source
labels are a non-blocking caveat when the repository, tag and creation time are consistent.
