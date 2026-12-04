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
        print(f"{t['id']}\t{t['client_name']}\t{t['scope']}\t{t['created_at']}\t{t['last_used_at'] or '-'}{state}")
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
    print("usage: fixer check | fixer serve | fixer oauth-list | fixer oauth-revoke <id>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
