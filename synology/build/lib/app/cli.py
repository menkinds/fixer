"""Command line. `fixer check` and `fixer serve`."""

import sys

from . import config


def check() -> int:
    """Print setting names and OK. Never print values. No network. No file write."""
    bad = set(config.validate())
    for name in config.ALL_KEYS:
        print(f"{name} {'INVALID' if name in bad else 'OK'}")
    return 1 if bad else 0


def serve() -> int:
    import uvicorn

    s = config.load_settings()
    uvicorn.run("app.app:app", host=s.bind_host, port=s.port)
    return 0


def oauth_list() -> int:
    """Print OAuth connections. Never print a token."""
    from . import oauth

    for t in oauth.list_tokens():
        state = " revoked" if t["revoked_at"] else ""
        print(f"{t['id']}\t{t['agent'] or '-'}\t{t['role'] or '-'}\t{t['lanes'] or '-'}\t{t['client_name']}\t{t['scope']}\t{t['created_at']}\t{t['last_used_at'] or '-'}{state}")
    return 0


def oauth_revoke(token_id: str) -> int:
    from . import oauth

    if not token_id.isdigit():
        print("id must be a number", file=sys.stderr)
        return 2
    if oauth.revoke_token(int(token_id)):
        print(f"revoked {token_id}")
        return 0
    print("not found or already revoked", file=sys.stderr)
    return 1


def usage_cmd() -> int:
    """Print the latest stored usage sample, thresholds, and alert state. No network, no secrets."""
    bad = config.validate()
    if bad:
        return check()
    from . import usage

    for line in usage.report_lines():
        print(line)
    return 0


def import_cmd(args: list[str]) -> int:
    """fixer import [--dry-run] [--report PATH] FILE. Copy a Google Tasks snapshot. Print a JSON report."""
    import json

    dry, report_path, files, i = False, None, [], 0
    while i < len(args):
        if args[i] == "--dry-run":
            dry = True
        elif args[i] == "--report" and i + 1 < len(args):
            report_path = args[i + 1]
            i += 1
        elif args[i].startswith("--"):
            return _usage()
        else:
            files.append(args[i])
        i += 1
    if len(files) != 1:
        return _usage()
    from . import gtasks_import

    try:
        with open(files[0], encoding="utf-8") as f:
            data = json.load(f)
        report = gtasks_import.build_report(data, dry)
    except (OSError, ValueError) as e:  # missing file, bad JSON, bad shape
        print(f"import failed: {type(e).__name__}", file=sys.stderr)
        return 1
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if report_path:
        try:
            with open(report_path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            print("cannot write report file", file=sys.stderr)
            return 1
    return 0


USAGE = ("usage: fixer check | fixer serve | fixer oauth-list | fixer oauth-revoke <id>"
         " | fixer import [--dry-run] [--report PATH] FILE | fixer usage")


def _usage() -> int:
    print(USAGE, file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["check"]:
        return check()
    if args == ["serve"]:
        return serve()
    if args == ["oauth-list"]:
        return oauth_list()
    if len(args) == 2 and args[0] == "oauth-revoke":
        return oauth_revoke(args[1])
    if args == ["usage"]:
        return usage_cmd()
    if args and args[0] == "import":
        return import_cmd(args[1:])
    return _usage()


if __name__ == "__main__":
    sys.exit(main())
