#!/usr/bin/env python3
"""Compare a zone file with what nameservers answer, name by name.

    compare_zone.py ZONEFILE NAMESERVER... [--expect NAME/TYPE]... [--dig COMMAND]

Reads a zone file with one record per line and full names, as Cloudflare and
deSEC export it. Asks every nameserver for each name and type in it and prints
each record set that differs. TTLs, SOA, NS and DNSSEC records are ignored, and
so are the ownership TXT records of external-dns. --expect accepts a difference
that is intended. Exits 1 on any other difference or a failed lookup.

Port 53 is intercepted at home, except on VLAN 20, so --dig runs dig somewhere else, for example
--dig "ssh <options> resolver-01.vps.greyrock.io dig".
"""
import argparse, re, shlex, subprocess, sys

IGNORED = {"SOA", "NS", "DS", "DNSKEY", "CDS", "CDNSKEY", "RRSIG", "NSEC", "NSEC3", "NSEC3PARAM"}
OWNERSHIP = re.compile(r"^(k8s\.main\.|externaldns-)")
RECORD = re.compile(r"^(\S+)\s+(?:(\d+)\s+)?(?:IN\s+)?([A-Z][A-Z0-9]*)\s+(.+)$")


def value(rtype, text):
    """One record's data in a form that compares equal however it is written."""
    if rtype == "TXT":
        return "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', text)) or text.strip()
    text = " ".join(text.split())
    return text if rtype == "CAA" else text.lower()


def records(lines):
    """{(name, type): {data, ...}} from zone file lines or dig's answer lines."""
    found = {}
    for line in lines:
        match = None if line.lstrip().startswith((";", "$")) else RECORD.match(line.strip())
        if not match:
            continue
        name, _, rtype, data = match.groups()
        if rtype in IGNORED or OWNERSHIP.match(name):
            continue
        if rtype != "TXT":
            data = data.split(" ;")[0]
        found.setdefault((name.rstrip(".").lower(), rtype), set()).add(value(rtype, data))
    return found


def ask(dig, server, keys):
    """The server's answers to all keys, from one run of dig."""
    queries = "".join(f"{name}. {rtype} +norecurse\n" for name, rtype in keys)
    command = [*shlex.split(dig), f"@{server}", "+noall", "+answer", "+comments", "-f", "-"]
    run = subprocess.run(command, input=queries, capture_output=True, text=True, timeout=60)
    replies = len(re.findall(r"status: (?:NOERROR|NXDOMAIN)", run.stdout))
    if run.returncode or replies != len(keys):
        sys.exit(f"{server}: {replies} of {len(keys)} lookups answered\n{run.stderr.strip()}")
    return records(run.stdout.splitlines())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("zonefile")
    parser.add_argument("nameserver", nargs="+")
    parser.add_argument("--expect", action="append", default=[], metavar="NAME/TYPE")
    parser.add_argument("--dig", default="dig")
    args = parser.parse_args()

    with open(args.zonefile) as file:
        wanted = records(file)
    if not wanted:
        sys.exit(f"{args.zonefile}: no records found")
    expected = {(n.rstrip(".").lower(), t.upper()) for n, t in (e.rsplit("/", 1) for e in args.expect)}
    unknown = expected - wanted.keys()
    if unknown:
        sys.exit("--expect names nothing in the zone file: " + ", ".join("/".join(k) for k in sorted(unknown)))

    failed = False
    for server in args.nameserver:
        answers = ask(args.dig, server, sorted(wanted))
        differ = [k for k in sorted(wanted) if wanted[k] != answers.get(k, set())]
        for key in differ:
            note = "expected" if key in expected else "DIFFERS"
            failed |= key not in expected
            print(f"{server} {'/'.join(key)}: {note}")
            print(f"  file:   {sorted(wanted[key])}\n  server: {sorted(answers.get(key, set()))}")
        print(f"{server}: {len(wanted) - len(differ)} of {len(wanted)} record sets match")
    sys.exit(failed)


if __name__ == "__main__":
    main()
