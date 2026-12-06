"""FENIX in the terminal. For the desktop app, use the Fenix shortcut (app.py).

Run:  .venv\\Scripts\\python.exe fenix.py
"""
import sys

from agent import Fenix, short_args


def emit(event: dict) -> None:
    if event["type"] == "tool":
        print(f"  [{event['name']}{' - declined' if event.get('declined') else ''}] {short_args(event['args'])}")
    elif event["type"] == "reply":
        print(f"\nFENIX: {event['text']}\n")
    elif event["type"] == "error":
        print(f"\n{event['text']}\n")


def approve(name: str, args: dict) -> bool:
    print(f"\n  FENIX wants to run {name}:")
    for k, v in args.items():
        print(f"    {k}: {v if len(str(v)) < 500 else str(v)[:500] + '...'}")
    return input("  Allow? [y/N] ").strip().lower() in ("y", "yes")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    fenix = Fenix(emit, approve)
    print("FENIX online. Type a request, or 'exit' to quit.\n")
    while True:
        try:
            user = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if user.lower() in ("exit", "quit", "goodbye"):
            break
        if user:
            try:
                fenix.ask(user)
            except KeyboardInterrupt:
                print("\n(interrupted)\n")
    print("Goodbye.")


if __name__ == "__main__":
    main()
