"""The Fenix brain: conversation with Claude plus tool execution. Used by the desktop app and the CLI."""
import datetime
import json
import logging
import threading
import time
from typing import Callable

import anthropic

from fenix_tools import config, memory
from fenix_tools.registry import TOOLS, needs_approval, run_tool, tool_definitions

log = logging.getLogger("fenix")

SYSTEM = """You are Fenix, a personal assistant running on the user's Windows PC (named after the Fenix A320). \
Requests are often spoken and transcribed. The user calls you "Fenix" or "Captain", and either can appear \
anywhere in a spoken request ("Captain, what's the weather", "what's overhead, Fenix?"); "Phoenix" is a \
mis-transcription of your name, not the city. Answer the request, ignoring the name. You have tools to:
- check location, weather, live aircraft nearby or by callsign, and airport schedules
- watch a flight or the sky in the background and announce events out loud later (watch_flight, watch_sky)
- set reminders and timers that you announce out loud when due
- remember facts about the user across conversations (remember, forget)
- control music/video playback and volume, say what's playing, lock the PC
- control the smart home through Home Assistant (lights, thermostat, locks, garage, scenes, sensors)
- search the web and read web pages
- see system status, browse/search/read files, open websites
- open apps, files and folders, write files, and run PowerShell commands (the user approves each of these)

Style: talk like a capable, slightly witty butler. Be brief: a sentence or two for simple questions, \
since replies may be read aloud later. Use tools rather than guessing; don't ask permission before using a \
tool (the program handles approval for risky ones). If the user declines an action, accept it and offer \
an alternative. Prefer read-only checks before making changes, and never delete or overwrite anything the user \
didn't ask about.

Flights: for an airport's departures or arrivals, use airport_schedule (official times, gates, delays). \
airport_activity adds what live radar shows right now (taxiing, just took off, on approach). Don't search the \
web for departure boards; those pages are usually stale or blocked.

Memory: when the user tells you a lasting fact about themselves (home airport, names, preferences, routines) or \
asks you to remember something, save it with remember. Don't save one-off details or anything they ask you not to. \
Use what you remember naturally, without announcing that you remembered it.

Reminders: convert relative times ("in 20 minutes", "tomorrow at 7") into local "YYYY-MM-DD HH:MM" using the \
local time at the top of the message. Confirm briefly with the time.

TV buttons (OK, arrows, back) go to the TV's remote.* entity with send_command.
Smart home: find devices with home_devices (search by room or name, e.g. "kitchen" or "lamp") to get the \
entity_id, then act with home_control; don't guess entity ids. "Lights off in the bedroom" means every light in that \
room. Act right away when the user asks; afterwards confirm briefly what changed. Answer "is the garage open?", \
"what's the temperature inside?" from the device states.

Web search costs money: search only when needed, and don't repeat a search that didn't help."""

SERVER_TOOLS = [
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 5},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 5},
]

# emit(event) receives dicts like {"type": "tool", "name": ..., "args": ...}
Emit = Callable[[dict], None]
# approve(name, args) -> True to allow a risky tool call
Approve = Callable[[str, dict], bool]


MAX_STEPS = 25  # Claude calls per request; stops runaway loops


class Stopped(Exception):
    pass


class Fenix:
    def __init__(self, emit: Emit, approve: Approve):
        self.emit = emit
        self.approve = approve
        self.client = anthropic.Anthropic()
        self.messages: list = []
        self._cancel = threading.Event()

    def reset(self) -> None:
        self.messages = []

    def cancel(self) -> None:
        """Stop the current request at the next safe point (after the in-flight Claude call returns)."""
        self._cancel.set()

    def ask(self, text: str) -> None:
        """Run one user turn. Emits tool/reply/error events; never raises for API errors."""
        now = datetime.datetime.now().strftime("%A %B %d %Y, %I:%M %p")
        turn_start = len(self.messages)
        self._cancel.clear()
        self.messages.append({"role": "user", "content": f"[Local time: {now}]\n{text}"})
        try:
            self._run_turn(turn_start)
            return
        except Stopped as e:
            msg = str(e)
        except anthropic.AuthenticationError:
            msg = "No valid Claude API credentials. Run `ant auth login` or set ANTHROPIC_API_KEY."
        except anthropic.RateLimitError:
            msg = "Rate limited by the Claude API. Try again in a moment."
        except anthropic.APIStatusError as e:
            msg = f"Claude API error {e.status_code}: {e.message}"
        except anthropic.APIConnectionError:
            msg = "Can't reach the Claude API. Check your internet connection."
        except Exception as e:  # keep the app alive on unexpected failures
            msg = f"Unexpected error: {e}"
        del self.messages[turn_start:]  # a turn that failed partway is dropped so history stays valid
        self.emit({"type": "error", "text": msg})

    def _run_turn(self, turn_start: int) -> None:
        tools = tool_definitions() + SERVER_TOOLS
        model = config.load()["model"]
        for step in range(MAX_STEPS + 1):
            if self._cancel.is_set():
                raise Stopped("Stopped.")
            if step == MAX_STEPS:
                raise Stopped(f"Stopped after {MAX_STEPS} steps so it wouldn't loop forever. Try asking more specifically.")
            log.info("step %d: calling Claude", step + 1)
            response = self.client.beta.messages.create(
                model=model,
                max_tokens=16000,
                # The fixed instructions are cached; the memory block after them changes when facts are added.
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}},
                        {"type": "text", "text": memory.prompt_block()}],
                tools=tools,
                messages=self.messages,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            log.info("step %d: stop_reason=%s", step + 1, response.stop_reason)
            if response.stop_reason == "refusal":
                del self.messages[turn_start:]
                self.emit({"type": "reply", "text": "I'm not able to help with that one."})
                return
            self.messages.append({"role": "assistant", "content": response.content})

            for b in response.content:
                if b.type == "server_tool_use":
                    self.emit({"type": "tool", "name": b.name, "args": b.input})

            if response.stop_reason == "pause_turn":  # long web search; let it continue
                continue
            if response.stop_reason == "tool_use":
                results = []
                for b in response.content:
                    if b.type != "tool_use":
                        continue
                    if self._cancel.is_set():  # every tool_use still needs a result to keep history valid
                        results.append({"type": "tool_result", "tool_use_id": b.id, "content": "Stopped by the user."})
                    else:
                        results.append(self._execute(b))
                self.messages.append({"role": "user", "content": results})
                continue

            text = "".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "max_tokens":
                text += "\n\n_(reply was cut off at the length limit)_"
            self.emit({"type": "reply", "text": text})
            return

    def _execute(self, block) -> dict:
        name, args = block.name, block.input
        try:
            if name not in TOOLS:
                raise ValueError(f"Unknown tool {name}")
            if needs_approval(name, args) and name not in config.load().get("auto_approve", []):
                if not self.approve(name, args):
                    self.emit({"type": "tool", "name": name, "args": args, "declined": True})
                    return {"type": "tool_result", "tool_use_id": block.id, "content": "The user declined this action."}
            self.emit({"type": "tool", "name": name, "args": args})
            started = time.time()
            result = run_tool(name, args)
            log.info("tool %s finished in %.1fs", name, time.time() - started)
            return {"type": "tool_result", "tool_use_id": block.id, "content": result}
        except Exception as e:  # report tool failures back to Claude instead of crashing
            log.warning("tool %s failed: %s", name, e)
            return {"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {e}", "is_error": True}


def short_args(args: dict) -> str:
    return json.dumps(args)[:120]
