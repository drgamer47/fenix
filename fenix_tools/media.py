"""Media and PC control: play/pause/skip (any app that responds to media keys), volume, now playing, lock."""
import asyncio
import ctypes
import time

KEYS = {  # Windows virtual-key codes for the media keys
    "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2,
    "mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
}
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2


def _press(vk: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)


def _endpoint():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers().EndpointVolume


def _volume_text() -> str:
    try:
        ep = _endpoint()
        level = round(ep.GetMasterVolumeLevelScalar() * 100)
        return f"volume {level}%" + (" (muted)" if ep.GetMute() else "")
    except Exception:
        return "volume unknown"


def media(action: str) -> str:
    """Control music/video playback and volume in whatever app is playing (Spotify, YouTube, etc.).

    Args:
        action: One of play_pause, next, previous, stop, mute, volume_up, volume_down.
    """
    if action not in KEYS:
        return f"Unknown action {action}."
    presses = 5 if action in ("volume_up", "volume_down") else 1  # each press is 2%; step 10%
    for _ in range(presses):
        _press(KEYS[action])
        time.sleep(0.02)
    time.sleep(0.4)
    if action in ("mute", "volume_up", "volume_down"):
        return f"Done: {action.replace('_', ' ')}, {_volume_text()}."
    return f"Done: {action.replace('_', ' ')}. Now playing: {now_playing()}"


def set_volume(percent: int) -> str:
    """Set the PC's master volume.

    Args:
        percent: 0 to 100.
    """
    level = max(0, min(100, int(percent)))
    ep = _endpoint()
    ep.SetMasterVolumeLevelScalar(level / 100, None)
    if level > 0 and ep.GetMute():
        ep.SetMute(0, None)
    return f"Volume set: {_volume_text()}."


def now_playing() -> str:
    """What's playing right now (title, artist, app, playing or paused) and the current volume."""
    async def query():
        from winrt.windows.media.control import \
            GlobalSystemMediaTransportControlsSessionManager as Manager
        session = (await Manager.request_async()).get_current_session()
        if session is None:
            return "nothing playing"
        props = await session.try_get_media_properties_async()
        status = session.get_playback_info().playback_status
        state = {4: "playing", 5: "paused", 3: "stopped"}.get(int(status), "idle")
        # "OperaSoftware.OperaGXWebBrowser.1691724128" -> "OperaGXWebBrowser", "Spotify.exe" -> "Spotify"
        raw = session.source_app_user_model_id.split("!")[-1].removesuffix(".exe")
        names = [p for p in raw.split(".") if p and not p.isdigit()]
        app = names[1] if len(names) > 1 else (names[0] if names else raw)
        title = props.title or "unknown title"
        artist = f" by {props.artist}" if props.artist else ""
        return f"{title}{artist} ({app}, {state})"
    try:
        playing = asyncio.run(query())
    except Exception as e:
        playing = f"unavailable ({e})"
    return f"{playing}; {_volume_text()}"


def lock_pc() -> str:
    """Lock the PC (shows the Windows sign-in screen)."""
    ctypes.windll.user32.LockWorkStation()
    return "PC locked."
