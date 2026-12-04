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
    uvicorn.run("fixer.app:app", host=s.bind_host, port=s.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["check"]:
        return check()
    if args == ["serve"]:
        return serve()
    print("usage: fixer check | fixer serve", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
