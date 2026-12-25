"""Run Fenix on a local model (LM Studio, Ollama...) instead of Claude.

Fenix keeps its conversation in Claude's format. This module turns it into the OpenAI-style chat format that local
servers speak, calls the server, and hands back an object shaped like a Claude reply (`content` blocks and
`stop_reason`), so the rest of agent.py doesn't change.
"""
import json
import re
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import urllib.error
import urllib.request

LMS = Path.home() / ".lmstudio" / "bin" / "lms.exe"


class LocalModelError(Exception):
    """A problem with the local model; the message is safe to show the user."""


def _http(url: str, body: dict | None = None, timeout: float = 600):
    """GET (or POST when `body` is given) and return (status, text). Standard library only."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def _get(block, key, default=None):
    return block.get(key, default) if isinstance(block, dict) else getattr(block, key, default)


def _system_text(system) -> str:
    if isinstance(system, str):
        return system
    return "\n\n".join(_get(b, "text", "") for b in system if _get(b, "text"))


def _tool_result_parts(content):
    """A tool result is text, or a list of text/image blocks. Returns (text, [image blocks])."""
    if isinstance(content, str):
        return content, []
    text, images = [], []
    for b in content or []:
        kind = _get(b, "type")
        if kind == "text":
            text.append(_get(b, "text", ""))
        elif kind == "image":
            images.append(b)
    return "\n".join(t for t in text if t), images


def _image_part(block, vision: bool):
    if not vision:
        return {"type": "text", "text": "[A picture was here, but this model can't see pictures.]"}
    src = _get(block, "source", {})
    return {"type": "image_url",
            "image_url": {"url": f"data:{_get(src, 'media_type', 'image/jpeg')};base64,{_get(src, 'data', '')}"}}


def convert_messages(system, messages: list, vision: bool) -> list:
    out = [{"role": "system", "content": _system_text(system)}]
    for m in messages:
        role, content = m["role"], m["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if role == "assistant":
            text = "".join(_get(b, "text", "") for b in content if _get(b, "type") == "text")
            calls = [{"id": _get(b, "id"), "type": "function",
                      "function": {"name": _get(b, "name"), "arguments": json.dumps(_get(b, "input", {}))}}
                     for b in content if _get(b, "type") == "tool_use"]
            msg = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        parts, tool_msgs = [], []
        for b in content:
            kind = _get(b, "type")
            if kind == "tool_result":
                text, images = _tool_result_parts(_get(b, "content", ""))
                tool_msgs.append({"role": "tool", "tool_call_id": _get(b, "tool_use_id"),
                                  "content": text or ("(done)" if not images else "(see the picture below)")})
                parts.extend(_image_part(i, vision) for i in images)
            elif kind == "text":
                parts.append({"type": "text", "text": _get(b, "text", "")})
            elif kind == "image":
                parts.append(_image_part(b, vision))
            else:  # a PDF or other document block: local models get a note instead
                parts.append({"type": "text", "text": "[A file was attached, but this model can't open it directly.]"})
        out.extend(tool_msgs)
        if parts:
            out.append({"role": "user", "content": parts if any(p["type"] == "image_url" for p in parts)
                        else "\n".join(p["text"] for p in parts)})
    return out


def convert_tools(tools: list) -> list:
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                              "parameters": t["input_schema"]}} for t in tools]


def _has_image(messages: list) -> bool:
    def scan(content):
        if isinstance(content, str):
            return False
        for b in content or []:
            if _get(b, "type") == "image" or (_get(b, "type") == "tool_result" and scan(_get(b, "content"))):
                return True
        return False
    return any(scan(m["content"]) for m in messages if isinstance(m["content"], list))


def _base(cfg: dict) -> str:
    return cfg.get("local_url", "http://127.0.0.1:1234/v1").rstrip("/")


def ensure_ready(cfg: dict, model: str) -> None:
    """Make sure the server is up and `model` is the one loaded. Only one model is kept loaded at a time: the graphics
    card can't hold the chat model and the vision model together, so asking for the other one swaps them (about 8 s)."""
    root = _base(cfg).removesuffix("/v1")
    try:  # LM Studio's own listing says which models are really loaded
        listing = json.loads(_http(root + "/api/v0/models", timeout=3)[1]).get("data", [])
        loaded = {m["id"] for m in listing if m.get("state") == "loaded"}
        if model in loaded and len(loaded) == 1:
            return
    except (OSError, ValueError):  # server not running (URLError is an OSError)
        loaded = None
    if not LMS.exists():
        raise LocalModelError("LM Studio isn't installed or running. Install it and start its local server.")
    try:
        if loaded is None:
            subprocess.run([str(LMS), "server", "start"], capture_output=True, timeout=60)
            time.sleep(2)
        elif loaded:
            subprocess.run([str(LMS), "unload", "--all"], capture_output=True, timeout=60)
        subprocess.run([str(LMS), "load", model, "--context-length", str(cfg.get("local_context", 16384)),
                        "--gpu", "max", "-y"], capture_output=True, timeout=300)
    except (subprocess.TimeoutExpired, OSError) as e:
        raise LocalModelError(f"Couldn't start the local model ({e}).")


def create(cfg: dict, system, tools: list, messages: list, max_tokens: int = 4096):
    """One model call. Returns an object with .content (blocks) and .stop_reason like a Claude reply."""
    vision = _has_image(messages)
    model = cfg.get("local_vision_model") if vision and cfg.get("local_vision_model") else cfg["local_model"]
    ensure_ready(cfg, model)
    body = {"model": model, "messages": convert_messages(system, messages, vision),
            "max_tokens": max_tokens, "temperature": 0.3, "stream": False}
    if tools:
        body["tools"] = convert_tools(tools)
    try:
        status, text_body = _http(_base(cfg) + "/chat/completions", body)
    except urllib.error.URLError:
        raise LocalModelError("Can't reach the local model server. Open LM Studio and start its server.")
    except OSError as e:
        raise LocalModelError(f"The local model didn't answer ({e.__class__.__name__}).")
    if status != 200:
        raise LocalModelError(f"The local model server said {status}: {text_body[:200]}")
    choice = json.loads(text_body)["choices"][0]
    msg = choice["message"]
    blocks = []
    text = re.sub(r"(?s)<think>.*?</think>", "", msg.get("content") or "").strip()
    if text:
        blocks.append(SimpleNamespace(type="text", text=text))
    for call in msg.get("tool_calls") or []:
        fn = call["function"]
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        blocks.append(SimpleNamespace(type="tool_use", id=call.get("id") or f"call_{len(blocks)}",
                                      name=fn["name"], input=args if isinstance(args, dict) else {}))
    if any(b.type == "tool_use" for b in blocks):
        stop = "tool_use"
    elif choice.get("finish_reason") == "length":
        stop = "max_tokens"
    else:
        stop = "end_turn"
    return SimpleNamespace(content=blocks, stop_reason=stop)
