"""The file library: encrypted copies of files the user wants to keep and ask about later.

One random key encrypts every file and the list of names. That key is itself locked twice: with the user's password
and, optionally, with a security key. Nothing readable is ever written to disk.

The security key is used only through Windows' own prompt, with a credential that stores nothing on the key
(non-discoverable, "hmac-secret"). This never writes to the key's other slots and never sets or changes its PIN.

Everything except listing and opening is done from the library panel, never by the model.
"""
import base64
import datetime
import json
import os
import re
import threading
import time
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import attachments, config

IDLE_SECONDS = 600
MIN_PASSWORD = 12
MAX_FILE = 25 * 1024 * 1024
RP_ID = "fenix-library.local"
SCRYPT = {"n": 2 ** 17, "r": 8, "p": 1}

_lock = threading.RLock()
_key: bytes | None = None  # only in memory, only while unlocked
_used = 0.0


def _folder():
    return config.DATA_DIR / "library"


def _b(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _u(text: str) -> bytes:
    return base64.b64decode(text)


def _seal(key: bytes, data: bytes, label: str) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, label.encode())


def _open(key: bytes, data: bytes, label: str) -> bytes:
    return AESGCM(key).decrypt(data[:12], data[12:], label.encode())


def _write(name: str, data: bytes) -> None:
    _folder().mkdir(parents=True, exist_ok=True)
    tmp = _folder() / (name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(_folder() / name)  # a crash never leaves half a file


def exists() -> bool:
    return (_folder() / "vault.json").exists()


def _vault() -> dict:
    return json.loads((_folder() / "vault.json").read_text(encoding="utf-8"))


def _save_vault(vault: dict) -> None:
    _write("vault.json", json.dumps(vault, indent=1).encode())


def _password_lock(password: str, key: bytes) -> dict:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters. A short sentence works well.")
    salt = os.urandom(16)
    wrapping = Scrypt(salt=salt, length=32, **SCRYPT).derive(password.encode())
    return {"salt": _b(salt), **SCRYPT, "wrapped": _b(_seal(wrapping, key, "password"))}


def _unlocked_now(key: bytes) -> None:
    global _key, _used
    _key, _used = key, time.time()


def lock() -> None:
    global _key
    _key = None


def unlocked() -> bool:
    with _lock:
        if _key is not None and time.time() - _used > IDLE_SECONDS:
            lock()
        return _key is not None


def _need() -> bytes:
    global _used
    if not unlocked():
        raise ValueError("The library is locked. Ask me to open the library, then unlock it there.")
    _used = time.time()
    return _key


def create(password: str) -> None:
    with _lock:
        if exists():
            raise ValueError("There is already a library.")
        key = os.urandom(32)
        _save_vault({"version": 1, "password": _password_lock(password, key), "keys": []})
        _write("index.bin", _seal(key, b"[]", "index"))
        _unlocked_now(key)


def unlock(password: str) -> None:
    with _lock:
        p = _vault()["password"]
        wrapping = Scrypt(salt=_u(p["salt"]), length=32, n=p["n"], r=p["r"], p=p["p"]).derive(password.encode())
        try:
            key = _open(wrapping, _u(p["wrapped"]), "password")
        except InvalidTag:
            time.sleep(1)  # slows down guessing
            raise ValueError("That password isn't right.")
        _unlocked_now(key)


def change_password(password: str) -> None:
    with _lock:
        key = _need()
        _save_vault({**_vault(), "password": _password_lock(password, key)})


# ---------- security key ----------
def _client():
    from fido2.client import DefaultClientDataCollector
    from fido2.client.windows import WindowsClient
    if not WindowsClient.is_available():
        raise ValueError("This version of Windows can't use a security key here.")
    return WindowsClient(DefaultClientDataCollector(f"https://{RP_ID}"))


def _register(uv: str) -> bytes:
    """Make a credential for this library. Nothing is stored on the key. Returns its id."""
    response = _client().make_credential({
        "rp": {"id": RP_ID, "name": "Fenix library"},
        "user": {"id": _urlsafe(os.urandom(16)), "name": "library", "displayName": "Fenix library"},
        "challenge": _urlsafe(os.urandom(32)),
        "pubKeyCredParams": [{"type": "public-key", "alg": -7}],
        "timeout": 60000,
        "authenticatorSelection": {"authenticatorAttachment": "cross-platform", "residentKey": "discouraged",
                                   "requireResidentKey": False, "userVerification": uv},
        "attestation": "none",
        "extensions": {"prf": {}},
    })
    return response.response.attestation_object.auth_data.credential_data.credential_id


def _secret(credentials: list, salt: bytes, uv: str) -> tuple[bytes, bytes]:
    """Touch the key: returns (which credential answered, the secret only that key can produce)."""
    result = _client().get_assertion({
        "challenge": _urlsafe(os.urandom(32)),
        "rpId": RP_ID,
        "timeout": 60000,
        "allowCredentials": [{"type": "public-key", "id": _urlsafe(c)} for c in credentials],
        "userVerification": uv,
        "extensions": {"prf": {"eval": {"first": _urlsafe(salt)}}},
    }).get_response(0)
    prf = result.client_extension_results.prf
    results = None if prf is None else prf["results"] if isinstance(prf, dict) else prf.results
    if not results:
        raise ValueError("That security key can't be used to unlock files.")
    first = results["first"] if isinstance(results, dict) else results.first
    if isinstance(first, str):
        first = base64.urlsafe_b64decode(first + "=" * (-len(first) % 4))
    secret = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"fenix library").derive(first)
    return result.raw_id, secret


def _urlsafe(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _key_error(e: Exception) -> ValueError:
    if isinstance(e, ValueError):
        return e
    return ValueError("The security key wasn't used (cancelled, timed out or not plugged in).")


def add_security_key(pin: bool = True) -> None:
    """Let the plugged-in security key unlock the library. Needs it unlocked already."""
    with _lock:
        key = _need()
    uv = "required" if pin else "discouraged"
    try:
        salt = os.urandom(32)
        credential = _register(uv)
        _, secret = _secret([credential], salt, uv)
    except Exception as e:
        raise _key_error(e)
    with _lock:
        vault = _vault()
        vault["keys"].append({"id": _b(credential), "salt": _b(salt), "uv": uv, "wrapped": _b(_seal(secret, key, "key")),
                              "added": datetime.date.today().isoformat()})
        _save_vault(vault)


def unlock_with_key() -> None:
    keys = _vault()["keys"]
    if not keys:
        raise ValueError("No security key has been added.")
    entry = keys[-1]
    try:
        _, secret = _secret([_u(entry["id"])], _u(entry["salt"]), entry["uv"])
        key = _open(secret, _u(entry["wrapped"]), "key")
    except InvalidTag:
        raise ValueError("That key doesn't match. Use your password.")
    except Exception as e:
        raise _key_error(e)
    with _lock:
        _unlocked_now(key)


def remove_security_keys() -> None:
    with _lock:
        _need()
        _save_vault({**_vault(), "keys": []})


# ---------- files ----------
def _index() -> list:
    return json.loads(_open(_need(), (_folder() / "index.bin").read_bytes(), "index"))


def _save_index(items: list) -> None:
    _write("index.bin", _seal(_need(), json.dumps(items).encode(), "index"))


def _clean(name: str) -> str:
    name = "".join(c for c in name if c.isprintable() and c not in '<>:"/\\|?*[]')
    return name.strip(" .")[-120:] or "file"


def add(name: str, data: bytes) -> dict:
    """Store a copy. The original file is not moved or changed."""
    if not data:
        raise ValueError("That file is empty.")
    if len(data) > MAX_FILE:
        raise ValueError("That file is too big for the library (25 MB at most).")
    with _lock:
        items = _index()
        item = {"id": uuid.uuid4().hex, "name": _clean(name), "added": datetime.date.today().isoformat(),
                "size": len(data), "small": False}
        _write(item["id"] + ".bin", _seal(_need(), data, item["id"]))
        _save_index(items + [item])
        return item


def add_small(file_id: str, data: bytes) -> None:
    """A shrunk copy of a big picture, which is what Claude gets when asked about it."""
    with _lock:
        items = _index()
        item = _find(items, file_id)
        _write(item["id"] + ".small.bin", _seal(_need(), data, item["id"] + "small"))
        item["small"] = True
        _save_index(items)


def _find(items: list, wanted: str) -> dict:
    wanted = str(wanted).strip().lower()
    found = [i for i in items if wanted in (i["id"], i["name"].lower())]
    found = found or [i for i in items if wanted and wanted in i["name"].lower()]
    if len(found) != 1:
        names = ", ".join(f"{i['name']} (id {i['id']})" for i in found[:10])
        raise ValueError(f"Several files match: {names}. Use the id." if found else "No file like that in the library.")
    return found[0]


def read(file_id: str, for_claude: bool = False) -> tuple[str, bytes]:
    with _lock:
        item = _find(_index(), file_id)
        small = for_claude and item["small"]
        data = (_folder() / (item["id"] + (".small.bin" if small else ".bin"))).read_bytes()
        return item["name"], _open(_need(), data, item["id"] + ("small" if small else ""))


def remove(file_id: str) -> None:
    with _lock:
        items = _index()
        item = _find(items, file_id)
        _save_index([i for i in items if i["id"] != item["id"]])
        for suffix in (".bin", ".small.bin"):
            (_folder() / (item["id"] + suffix)).unlink(missing_ok=True)


def state() -> dict:
    with _lock:
        out = {"exists": exists(), "unlocked": unlocked(), "keys": 0, "files": []}
        if out["exists"]:
            out["keys"] = len(_vault()["keys"])
        if out["unlocked"]:  # looking at the list from the panel doesn't keep it unlocked forever
            out["files"] = json.loads(_open(_key, (_folder() / "index.bin").read_bytes(), "index"))
        return out


# ---------- what Claude can use ----------
def library_list(search: str = "") -> str:
    """Names of the files kept in the library.

    Args:
        search: Only names containing these words; empty = all.
    """
    if not exists():
        return "There's no library yet. The user can set one up in the library panel (open it with show_view)."
    words = re.findall(r"\w+", search.lower())
    items = [i for i in _index() if all(w in (i["name"] + " " + i["added"]).lower() for w in words)]
    if not items:
        return "No matching files in the library."
    return "\n".join(f"{i['name']} (added {i['added']}, id {i['id']})" for i in items[-100:])


def library_open(file: str):
    """Read one file from the library. The user approves each one.

    Args:
        file: Its name or id.
    """
    name, data = read(file, for_claude=True)
    return attachments.content([attachments.prepare(name, data)], "End of the file from the user's library.")
