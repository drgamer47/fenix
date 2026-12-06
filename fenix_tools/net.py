"""Tiny HTTP helper (standard library only, so the tools have no extra dependencies)."""
import json
import urllib.parse
import urllib.request

USER_AGENT = "fenix-assistant/0.1"


def get_json(url: str, params: dict | None = None, timeout: float = 15, headers: dict | None = None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
    return json.loads(body) if body.strip() else {}  # 204 No Content -> {}
