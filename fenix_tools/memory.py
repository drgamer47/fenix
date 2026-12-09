"""Long-term memory: facts about the user that Fenix keeps across chats and restarts."""
import datetime
import uuid

from . import store

NAME = "memory"
MAX_FACTS = 200


def facts() -> list[dict]:
    return store.load(NAME)


def remember(fact: str) -> str:
    """Save a lasting fact about the user (preferences, people, places, routines) to long-term memory.

    Args:
        fact: One self-contained fact, e.g. "Home airport is KIND".
    """
    fact = " ".join(fact.split())
    if not fact:
        return "Nothing to remember."

    def add(items):
        if any(it["text"].lower() == fact.lower() for it in items):
            return "Already remembered."
        items.append({"id": uuid.uuid4().hex[:8], "text": fact, "added": datetime.date.today().isoformat()})
        del items[:-MAX_FACTS]
        return f"Remembered: {fact}"
    return store.update(NAME, add)


def forget(text: str) -> str:
    """Remove a fact from long-term memory.

    Args:
        text: Words from the fact to forget.
    """
    def remove(items):
        i = store.best_match(items, text, "text")
        if i is None:
            return f"No memory matching '{text}'."
        return f"Forgot: {items.pop(i)['text']}"
    return store.update(NAME, remove)


def forget_id(fact_id: str) -> bool:
    def remove(items):
        n = len(items)
        items[:] = [it for it in items if it["id"] != fact_id]
        return len(items) < n
    return store.update(NAME, remove)


def prompt_block() -> str:
    """Text added to Claude's instructions so it knows the remembered facts."""
    items = facts()
    if not items:
        return "Long-term memory: nothing saved yet."
    return "Long-term memory (facts about the user from your conversations; use them naturally):\n" + \
        "\n".join(f"- {it['text']}" for it in items)
