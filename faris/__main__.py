"""FARIS command line entry: `python -m faris [status|chat]`."""
from __future__ import annotations

import argparse
import asyncio
import sys

from faris import __version__, paths
from faris.config import Settings


def _cmd_status() -> int:
    s = Settings.load()
    configured = s.configured_providers()
    print(f"FARIS {__version__}")
    print(f"data dir : {paths.data_dir()}")
    print(f"database : {paths.db_path()} ({'present' if paths.db_path().exists() else 'not created yet'})")
    print(f"providers: {len(configured)} configured, {len(s.providers)} total")
    for pr in s.providers:
        state = "enabled" if pr.enabled else "disabled"
        key = "key set" if (pr.api_key_protected and pr.api_key()) else ("local" if pr.local else "no key")
        print(f"  - {pr.id}: {pr.kind} {pr.model or '(no model)'} [{state}, {key}]")
    print("telemetry: disabled (0 bytes)")
    return 0


def _cmd_chat(provider: str | None) -> int:
    from faris.ai.router import Router
    from faris.runtime.session import ConversationSession
    from faris.security.egress import EgressPolicy
    from faris.store import FarisStore

    s = Settings.load()
    if provider:
        pr = s.provider(provider)
        if pr is None or not pr.enabled:
            print(f"Provider '{provider}' is not configured/enabled.", file=sys.stderr)
            return 2
        s.active_provider = provider
    router = Router.from_settings(s, policy=EgressPolicy())
    if not router.configured:
        print("No AI provider is configured. Nothing was sent.\n"
              "Enable a provider in settings.json (or add a local provider) first.",
              file=sys.stderr)
        return 2
    store = FarisStore()
    session = ConversationSession(router, store)
    print("FARIS chat — type 'exit' to quit.")
    try:
        while True:
            try:
                text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text.lower() in ("exit", "quit"):
                break
            try:
                reply = asyncio.run(session.send(
                    text, on_delta=lambda t: (sys.stdout.write(t), sys.stdout.flush())))
                print()
            except Exception as e:  # noqa: BLE001
                print(f"error: {e}", file=sys.stderr)
    finally:
        store.close()
    return 0


def _cmd_gui() -> int:
    try:
        from faris.ui.app import run
    except ImportError as e:
        print("FARIS desktop UI needs PySide6-Essentials in this environment. "
              "Install it with: pip install PySide6-Essentials\n"
              f"({e})", file=sys.stderr)
        return 2
    return run()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="faris")
    ap.add_argument("--version", action="version", version=f"FARIS {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status", help="show configuration and data locations")
    p_chat = sub.add_parser("chat", help="text chat with a configured provider")
    p_chat.add_argument("--provider", default=None)
    sub.add_parser("gui", help="launch the FARIS desktop window")
    args = ap.parse_args(argv)

    if args.cmd == "status":
        return _cmd_status()
    if args.cmd == "chat":
        return _cmd_chat(args.provider)
    if args.cmd == "gui":
        return _cmd_gui()
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
