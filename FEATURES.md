# Fenix features

Everything Fenix can do, kept up to date with every release. Say "Fenix" or "Captain" (or click the mic / press
Ctrl+Alt+Space), or type.

## What Fenix can do

### Voice
- **Wake words**: Fenix listens all the time and answers anything that includes "Fenix" or "Captain", anywhere in
  the sentence: "Captain, what's the weather?", "What's overhead, Fenix?".
- **Just the name**: "Hey Fenix" chimes, then waits for your question.
- **Push-to-talk**: mic button, Ctrl+Space in the window, or Ctrl+Alt+Space from any app.
- **Follow-ups**: for 8 seconds after Fenix answers, just ask: "What about tomorrow?" (no name needed; the button
  shows "Go ahead...").
- **Interrupt**: "Fenix, stop" or "Captain, that's enough" while it's talking or working.
- **Private listening**: speech is recognized on this PC (Whisper); speech without a wake word is discarded and never
  logged. Toggle with the **Listening** button.
- **Spoken replies** in Ryan's British voice. Esc stops speaking.

### Memory
- "Remember my home airport is KIND": Fenix keeps facts about you across chats and restarts and uses them naturally.
- "Forget my home airport", or click × in the **Fenix remembers** panel.

### Reminders & timers
- "Remind me in 20 minutes to check the oven", "Remind me every day at 8 AM to take vitamins".
- Fenix chimes and says the reminder out loud when it's due, even with the window hidden. Reminders missed while
  Fenix was closed are announced when it starts.
- "What reminders do I have?", "Cancel the oven reminder". Upcoming ones show in the **Reminders & alerts** panel.

### Media & PC control
- "Pause", "Next song", "Previous", "Mute", "Turn it up" (works with Spotify, YouTube and any app that responds to media keys).
- "Set the volume to 30", "What's playing?", "Lock the PC".

### Flights & aviation
- **Planes overhead**: "What planes are flying over me?" (live ADS-B, closest first).
- **Track a flight**: "Track AAL2356": position, altitude, speed, plus route (origin → destination) and scheduled and
  estimated landing time.
- **Airport schedules**: "What's departing KIND in the next hour?" (flight numbers, destinations, gates, delays).
- **Airport activity**: what live radar shows at an airport now (taxiing, just took off, on approach).
- **Flight alerts**: "Tell me when AAL2356 lands" (or takes off, or passes near me); Fenix watches in the background
  and announces it.
- **Sky watch**: "Tell me if anything interesting flies over" (747s, A380s, military and rare aircraft), "Tell me
  about military planes", "Tell me when a 747 flies near me", "Tell me about anything below 3,000 feet".
  "Stop watching the sky" ends it.
- **Live radar map**: planes within 40 nautical miles, updated every 5 seconds and coloured by altitude (blue =
  military). Click a plane for details and **Track with Fenix**; **Expand** for a big map.

### Weather & location
- Current weather and up to 7-day forecast for your location or any place.
- Your location from Windows location services (IP lookup as fallback).
- Side panel with the radar map, reminders and alerts, memory, location, weather and planes overhead.

### Computer control
- System info (time, OS, uptime, disk space); browse, search and read files.
- Open websites instantly; open apps, files and folders after you approve.
- Write files and run PowerShell commands, each approved by you.
- Web search and reading web pages.

### Smart home (Home Assistant)
- "Turn off the bedroom lights", "Set the kitchen light to 40%", "Make the living room lamp blue".
- "Set the thermostat to 70", "What's the temperature inside?", "Is the garage open?", "Close the garage".
- **TV remote** (Roku): "Press OK on the TV", "Go right twice, then select", "Go back".
  "Open YouTube and press OK" waits for the app to load before pressing.
- "Lock the front door", "Activate movie night", "Start the vacuum", "What's on in the house?".
- Acts immediately when you ask (no approval prompts). Finds devices by room or name.
- Set up once: tray icon → Setup & keys → a long-lived access token (plus the address if Home Assistant runs on
  another device; on the same PC it uses http://localhost:8123).

### Desktop app
- **Hide panel / Show panel** button: tuck away the side panel for a full-width chat (remembered).
- Full-screen window with no title bar; Alt+F4 hides it to the tray, Ctrl+Alt+Space or the tray icon brings it back.
- Lives in the system tray; optional start with Windows.
- Setup screen for API keys and Home Assistant (encrypted with your Windows account).

### Updates
- Installs updates automatically from GitHub Releases when Fenix isn't in use (or tray → Restart to update).

## Version history

### Unreleased

### v1.0.4 (2026-12-06)
- The side panel can be hidden and shown.
- The message box no longer shows a scrollbar unless your text is longer than the box.
- TV remote buttons: up, down, left, right, OK, back and home on a Roku TV through Home Assistant.
- Home Assistant: control lights, thermostat, locks, garage, scenes and more by voice or text, and ask about
  sensors and device states. Set up in tray → Setup & keys (address + long-lived access token, stored encrypted).
  If Home Assistant runs on the same PC, leave the address empty (uses http://localhost:8123).

### v1.0.3 (2026-12-06)
- Wake words: Fenix answers whenever "Fenix" or "Captain" is said; "Hey Fenix" alone chimes and waits for the question.
- Listening button to turn always-on listening on or off.
- Flight tracking now includes the route and scheduled/estimated landing time.
- A voice request that needs approval brings the hidden window forward.
- Follow-up questions without the wake word for 8 seconds after Fenix answers; "Fenix, stop" interrupts.
- Memory: Fenix remembers facts you tell it across chats ("Fenix remembers" panel, × to forget).
- Reminders and timers, spoken out loud when due (one-off or daily).
- Media and PC control: play/pause/skip, volume, what's playing, lock the PC.
- Flight alerts: announce when a flight lands, takes off or passes nearby; sky watch for interesting or military aircraft.
- Live radar map of planes within 40 nm, coloured by altitude, with click-to-track and an expanded view.
- FEATURES.md: this file, updated with every release.

### v1.0.2 (2026-12-06)
- Full-screen window with no title bar (no minimize/close buttons); Alt+F4 hides to the tray.
- Updates also install after Fenix hasn't been the active window for 10 minutes.

### v1.0.1 (2026-12-06)
- First release of the Fenix desktop app with automatic updates.
