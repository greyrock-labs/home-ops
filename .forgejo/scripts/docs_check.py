#!/usr/bin/env python3
"""Fail a change to infrastructure that does not update any documentation.

A change "touches infrastructure" when it changes a file under kubernetes/,
docker/ or ansible/, the .justfile or a mod.just (Markdown files there count
as documentation). It "updates documentation" when it changes any Markdown
file: docs/, a README next to the configuration, AGENTS.md, a skill.

A change that really needs no documentation says so, with a reason, in a
line of its own in a commit message or the pull request description:

    Docs: none - only bumps a resource limit

Two ways to run it:

  docs_check.py --base <ref> [--head <ref>] [--body-file <file>]
      CI. Exits 1 when the check fails.

  docs_check.py --hook
      Claude Code / Codex PreToolUse hook. Reads the Bash tool call from stdin and,
      for `git push` and `fjo`/`tea` pull request creation, denies the call
      when the check fails. Everything else passes untouched.
"""
import argparse, json, re, shlex, subprocess, sys

INFRA = re.compile(r"^(kubernetes|docker|ansible)/|^\.justfile$|(^|/)mod\.just$")
WAIVER = re.compile(r"^\s*Docs:\s*none\b\W*\w", re.IGNORECASE | re.MULTILINE)
BASES = ("forgejo/main", "origin/main")


def git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout


def check(cwd, base, head, extra_text=""):
    """Return None when the change passes, or the reason it fails."""
    files = git(cwd, "diff", "--name-only", f"{base}...{head}").split()
    infra = [f for f in files if INFRA.search(f) and not f.endswith(".md")]
    if not infra or any(f.endswith(".md") for f in files):
        return None
    messages = git(cwd, "log", "--format=%B", f"{base}..{head}")
    if WAIVER.search(messages + "\n" + extra_text):
        return None
    shown = "\n".join(f"  {f}" for f in infra[:15])
    more = f"\n  ... and {len(infra) - 15} more" if len(infra) > 15 else ""
    return (
        "This change touches infrastructure but no documentation:\n"
        f"{shown}{more}\n\n"
        "Find every doc this change makes stale (docs/, the README next to the "
        "configuration, AGENTS.md, skills; search for the names you changed) "
        "and update it in the same change. If nothing is documented about it, "
        "add a line `Docs: none - <reason>` to the commit message."
    )


def command_dir(command, cwd):
    """The directory a `cd X && ...` or `git -C X ...` command runs git in."""
    m = re.match(r"\s*cd\s+(\S+)\s*(?:&&|;)", command)
    if m:
        cwd = m.group(1).strip("'\"")
    m = re.search(r"\bgit\s+-C\s+(\S+)", command)
    if m:
        cwd = m.group(1).strip("'\"")
    return cwd


def is_gated(command):
    for part in re.split(r"&&|\|\||;|\|", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        words = [w for w in words if w not in ("rtk",)]
        if words[:1] == ["git"]:
            rest = words[1:]
            if rest[:1] == ["-C"]:
                rest = rest[2:]
            if rest[:1] == ["push"] and not {"--delete", "-d", "--tags"} & set(rest):
                return True
        if words[:1] in (["fjo"], ["tea"]) and {"pr", "pulls"} & set(words[1:2]):
            if "create" in words:
                return True
    return False


def hook():
    event = json.load(sys.stdin)
    command = event.get("tool_input", {}).get("command", "")
    if not is_gated(command):
        return 0
    cwd = command_dir(command, event.get("cwd") or ".")
    try:
        branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch.startswith("renovate-"):
            return 0
        base = next(
            b for b in BASES
            if subprocess.run(["git", "rev-parse", "--verify", "-q", b], cwd=cwd,
                              capture_output=True).returncode == 0
        )
        reason = check(cwd, base, "HEAD")
    except (subprocess.CalledProcessError, StopIteration, FileNotFoundError):
        return 0  # not a repository this check understands; don't block
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "docs check: " + reason,
        }}))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hook", action="store_true")
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--body-file")
    args = parser.parse_args()
    if args.hook:
        return hook()
    if not args.base:
        parser.error("--base is required without --hook")
    body = open(args.body_file).read() if args.body_file else ""
    reason = check(".", args.base, args.head, body)
    if reason:
        print(reason)
        return 1
    print("docs check: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
