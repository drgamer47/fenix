# Fenix features

Everything Fenix can do, kept up to date with every release. Say "Fenix" or "Captain" (or click the mic / press
Ctrl+Space), or type.

## What Fenix can do

### Voice

* **Wake words**: Fenix listens all the time and answers anything that includes "Fenix" or "Captain", anywhere in
the sentence: "Captain, what's the weather?", "What's overhead, Fenix?".
* **Just the name**: "Hey Fenix" chimes, then waits for your question.
* **Push-to-talk**: mic button or Ctrl+Space in the window, or tray icon → Talk to Fenix.
* **Follow-ups**: for 8 seconds after Fenix answers, just ask: "What about tomorrow?" (no name needed; the button
shows "Go ahead...").
* **Interrupt**: just talk over it with your next request, or say "stop". While it's working, use its name.
* **Private listening**: speech is recognized on this PC (Whisper); speech without a wake word is discarded and never
logged. Toggle with the **Listening** button.
* **Spoken replies** in Ryan's British voice. Esc stops speaking.

### Memory

* "Remember my home airport is KIND": Fenix keeps facts about you across chats and restarts and uses them naturally.
* He also picks things up as you talk. He doesn't save passwords, account numbers, health or work details on his own.
* "Forget my home airport", or click × in the **Fenix remembers** panel.

### Reminders \& timers

* "Remind me in 20 minutes to check the oven", "Remind me every day at 8 AM to take vitamins".
* Fenix chimes and says the reminder out loud when it's due, even with the window hidden. Reminders missed while
Fenix was closed are announced when it starts.
* "What reminders do I have?", "Cancel the oven reminder". Upcoming ones show in the **Reminders \& alerts** panel.

### Tables \& graphics

* "Make a table of my pay rates", "Chart the highs for the next 7 days", "Pie chart of my disk space".
* Bar, line and pie charts with hover values and **Show numbers**; diagrams and simple drawings.
* Shown in the chat (not saved as files).

### Calendar

* "Add dentist Friday at 2 PM", "Rent is due on the 1st every month", "Mom's birthday is May 3, every year".
* "What's on this week?", "When do I work next?", "Am I off Saturday?".
* **Work schedule**: press **Calendar** → **Set work days** and click the days you work in one two-week stretch; it
repeats every 14 days (good for rotating shifts). Or tell Fenix the dates.
* Changes: "I'm off on the 18th" removes just that shift; "I picked up a shift on the 20th" adds one.
* Month view with an add form, and **Coming up** in the side panel. Saved on this PC; not synced.

### Shift log \& pay

* "Clocking in at 7:00", "Out at 3:30", "I used 8 sick hours today", "Monday is a holiday".
* "How much is this paycheck?", "Am I getting overtime?", "How many sick hours do I have left?".
* Totals come from the log, with your typical shift length for days not logged yet. Or use **Log this shift** in
the calendar. Set up once by telling Fenix your pay rules.

### Delivery earnings & card payoff
- "I made $42 dashing tonight", "$30 on Uber Eats", "I paid $50 to the card".
- If an app sends part of your earnings to the card automatically, tell Fenix the share once and it's counted.
- "How much have I put toward the card?", "How much left until the minimum?", "What did I make dashing this week?".
- A **Card payoff** box in the side panel. "Undo that" removes a mistake.
- A card balance you entered by hand goes down as you log payments (interest and new charges aren't included).
- Totals are what you've logged, not read from your card company.

### Bank & card linking (read-only)
- "What's my checking balance?", "What's my card balance?", "Did my $50 payment post?", "What did I spend on food this week?".
- Balances show under **Money** in the side panel; **Connect a bank** opens Plaid's sign-in in your browser.
  **Accounts** next to a bank changes which of its accounts are shared.
- A card your bank won't share can be kept by hand: "My card ending 1234 is at $500". It's marked **manual**.
- Speaks up when a card payment posts, a DoorDash deposit lands or checking drops below $100.
- A linked card feeds **Card payoff** with its real balance, minimum, due date and payments.
- Fenix can't move money. Bank data is encrypted on this PC, kept out of the log, and sent to Claude only to answer
  your questions. Needs your own free Plaid keys (tray → Setup & keys). Banks can report activity up to a day late.

### Attaching files
- Paperclip button, drag a file onto Fenix, or paste a screenshot. Up to five at a time.
- Pictures, PDFs, Word, Excel, CSV, text and code. "What's due on this?", "Summarize this", "Add this date to my calendar".
- Sent to Claude only when you press Send, kept in memory for that chat only, never saved or logged.
- Big files cost more to ask about. **New chat** makes Fenix forget them.

### Camera
- **Camera** button: a live preview beside the chat. Hold something up and ask "what is this?" or "read this bill".
- Video stays on your PC; one still is sent only when you ask. Nothing is recorded or saved.
- "Track this phone": a red box follows it, worked out on your PC. Knows common things (phone, cup, bottle, remote, book,
  laptop, person and more). "Stop tracking" removes it.
- "Track my face": the box follows a face. It doesn't recognize who it is.
- "Track these headphones": anything else is followed by how it looks (less steady if it turns or moves fast).
- Uses your real webcam, not pretend ones such as OBS; pick another at the top and it's remembered.
- "Open the camera and tell me what you see": Fenix turns it on, always with the preview on screen.
- The camera turns off when you close the panel, minimize Fenix or ask him to.

### Watching and recognizing (off until you switch it on)
- In the camera panel, press Watch, then Learn my face. Each part has its own switch.
- Greets you with today's calendar and reminders when you come back.
- Answers hand signs (thumbs up and down, open palm, fist, peace, pointing, love-you) when he sees it's you. You can
  also teach him your own thumbs up.
- Sends a phone alert (Home Assistant app) when someone else is there and you aren't.
- Hides the screen and locks the library after you've been away; money tools stay off until you press Show.
- Runs on your PC. Your face is stored encrypted; no pictures are kept. It never unlocks anything.
- Works only while the camera panel is open. A photo could fool it, and anyone can press Show.

### File library
- **Library** button: encrypted copies of bills, pay stubs and documents. Keep your originals.
- Locked with your own password; a security key such as a YubiKey can be added. Locks itself after 10 minutes.
- **Ask about** puts a file in the chat, or just ask ("what did my November pay stub say?") and allow it.
- Forget the password with no key set up and the files cannot be recovered.

### Code editor
- **Code** button or Ctrl+E: a panel beside the chat. **Open folder**, click a file, edit, Ctrl+S. Find with Ctrl+F.
- **Artifacts** shows the code behind what Fenix built; saving updates it.
- "What does this do?", "Fix this function": Fenix knows the open file and your highlight, and asks before changing it.
- Warns you before unsaved edits would be overwritten. Desktop app only.

### Terminal
- **Terminal** button or Ctrl+` opens PowerShell (or CMD) along the bottom of Fenix; commands keep running when hidden.
- Type freely: history with up/down, tab completion, Ctrl+C copies a selection or stops a command, right-click pastes.
- "Run the test script", "Compile app.py": Fenix runs it there after you approve.
- "Did that pass?": Fenix reads the terminal only when you ask. Desktop app only.

### Excel files

* "Make me a spreadsheet of my pay this period": a timesheet and pay estimate with formulas, so edits recalculate.
* "Make a budget spreadsheet with rent, car and food": your own sheets, with totals and charts (you approve these).
* Saved in Documents\\Fenix; existing files are never overwritten.

### Artifacts

* "Make me a habit tracker", "Build a tip calculator", "A packing checklist for a weekend trip".
* Opens beside the chat; click and type in it. It's saved, and listed under **Artifacts**.
* Fenix can use it too: "Add sunscreen to the packing list", "What's left to pack?", "Make the buttons bigger".
* Each one is sealed off: no internet, files or access to the rest of Fenix.

### Media \& PC control

* "Pause", "Next song", "Previous", "Mute", "Turn it up" (works with Spotify, YouTube and any app that responds to media keys).
* "Set the volume to 30", "What's playing?", "Lock the PC".

### Flights \& aviation

* **Planes overhead**: "What planes are flying over me?" (live ADS-B, closest first).
* **Track a flight**: "Track AAL2356": position, altitude, speed, plus route (origin → destination) and scheduled and
estimated landing time.
* **Airport schedules**: "What's departing KIND in the next hour?" (flight numbers, destinations, gates, delays).
* **Airport activity**: what live radar shows at an airport now (taxiing, just took off, on approach).
* **Flight alerts**: "Tell me when AAL2356 lands" (or takes off, or passes near me); Fenix watches in the background
and announces it.
* **Sky watch**: "Tell me if anything interesting flies over" (747s, A380s, military and rare aircraft), "Tell me
about military planes", "Tell me when a 747 flies near me", "Tell me about anything below 3,000 feet".
"Stop watching the sky" ends it.
* **Live radar map**: planes within 40 nautical miles, updated every 5 seconds and coloured by altitude (blue =
military). Click a plane for details and **Track with Fenix**; **Expand** for a big map.

### Weather \& location

* Current weather and up to 7-day forecast for your location or any place.
* Your location from Windows location services (IP lookup as fallback).
* Side panel with the radar map, reminders and alerts, memory, location, weather and planes overhead.

### Screen awareness

* "What's this error on my screen?", "What am I looking at?": Fenix takes one screenshot and reads it.
* It looks at the monitor your mouse is on, and leaves its own window out of the picture.
* Only when you ask. Whatever is visible is sent to Claude; it isn't saved or logged, and stays in the chat until
**New chat**. Desktop app only.

### Computer control

* System info (time, OS, uptime, disk space); browse, search and read files.
* Open websites instantly; open apps, files and folders after you approve.
* Write files and run PowerShell commands, each approved by you.
* Web search and reading web pages.

### Smart home (Home Assistant)

* "Turn off the bedroom lights", "Set the kitchen light to 40%", "Make the living room lamp blue".
* "Set the thermostat to 70", "What's the temperature inside?", "Is the garage open?", "Close the garage".
* **TV remote** (Roku): "Press OK on the TV", "Go right twice, then select", "Go back".
"Open YouTube and press OK" waits for the app to load before pressing.
* **TV typing** (Roku): "Type A320 landings on the TV", "Delete that letter". Clearing and
deleting work on Roku's own screens only: apps such as YouTube treat backspace as Back.
"Search the TV for Top Gun" (Roku's own search).
* "Lock the front door", "Activate movie night", "Start the vacuum", "What's on in the house?".
* Acts immediately when you ask (no approval prompts). Finds devices by room or name.
* Set up once: tray icon → Setup \& keys → a long-lived access token (plus the address if Home Assistant runs on
another device; on the same PC it uses http://localhost:8123).

### Desktop app
- The top bar only has New chat: ask Fenix for panels ("open the calendar"). Ctrl+E and Ctrl+` still work.

* **Hide panel / Show panel** button: tuck away the side panel for a full-width chat (remembered).
* Full-screen window with no title bar; Alt+F4 hides it to the tray, Ctrl+Alt+Space or the tray icon brings it back.
* Lives in the system tray; optional start with Windows.
* Setup screen for API keys and Home Assistant (encrypted with your Windows account).

### Updates

* Installs updates automatically from GitHub Releases when Fenix isn't in use (or tray → Restart to update).

## Version history

### Unreleased

### v1.0.11 (2026-12-25)
- Disk space: asking about a drive now lists every drive with its size, used and free space, and says plainly when one is locked (e.g. by BitLocker) instead of showing 0. Fenix is also told to double-check suspicious command results and that wmic doesn't exist.
- Fixed: artifacts whose script uses document.body (common from the local model) no longer show a blank page.

### v1.0.10 (2026-12-25)
- Fixed: the built-in terminal no longer floods with empty prompts (and no longer confuses Fenix) on PCs that have PowerShell 7 installed. Its newer line editor was breaking the terminal's setup.

### v1.0.9 (2026-12-25)
- Local brain (free, private): run Fenix on a model on your own PC instead of Claude, through LM Studio (gpt-oss-20b for chat and tools, Gemma 4 for pictures). Say "use the local model" or "switch back to Claude". Web search uses Wikipedia, or Brave Search if you add a free key. A bit less sharp than Claude; asking about a picture takes a few seconds longer while the models swap.
- Correction to the 1.0.8 note: reading the car's sensors (fuel, tires, oil, battery) is free, but every car command needs the PIN, including the Diagnostics buttons that ask the car for fresh readings.

### v1.0.8 (2026-12-09)
- Scripts, scenes and buttons: Fenix says he ran them, not that they worked (Home Assistant does not report the result).
- Car dashboard: ask him to open it. Fuel, range, tires, oil, battery, mileage and more, from Home Assistant; read-only.
- Car controls need a 4-digit PIN: typed into a box in the window (never the chat), checked on this PC, locks after 3 wrong tries. Diagnostics stay free. Ask him to "set the car PIN".
- Fenix starts talking much sooner and speaks a little faster.
- Talk over him: he goes quiet at once and answers what you said instead. "Stop" just stops him; Esc too.
- Hand signs: Fenix answers seven of them, and learns your thumbs up if you teach it; only when he sees it's you.
- Fenix learns about you as you talk, without being told to remember. He skips passwords, account numbers, health,
  other people's private matters and work. Remove any note with the × under "Fenix remembers".
- "Turn your voice off" / "you can talk again": Fenix replies in text only until asked, even after a restart.
- Asking by voice or text is your approval for home controls; Fenix never acts on instructions found in pages, files or pictures.
- Added DISCLAIMER.md.
- Fenix also looks for a device among your scripts and scenes (a lamp on a smart plug is often one) before saying it isn't there.

### v1.0.7 (2026-12-07)
- Decluttered top bar: only New chat. Ask Fenix to open or close the camera, code editor, terminal, library,
  calendar, artifacts or side panel, or to turn listening on or off. A small dot shows while he's listening.
- Watching and recognizing: greet you, alert your phone about someone else, hide money when you're away (off by default).
- Face tracking: "track my face".
- Object tracking: "track this phone" puts a red box on it and follows it.
- Ask Fenix to open or close the camera.
- "Read this" copies text exactly as written, mistakes included.
- Camera panel: show Fenix something and ask about it. The preview is not mirrored, so text reads normally.

### v1.0.6 (2026-12-07)
- Encrypted file library, unlocked with a password or security key.
- Attach files in the chat: pictures, PDFs, Word, Excel, CSV and text.
- Fixed: logging a card payment now lowers a hand-entered card balance.

### v1.0.5 (2026-12-07)
- Code editor beside the chat.
- Built-in terminal.
- Read-only bank and card linking through Plaid.
- Delivery earnings and card payoff tracker.

* Artifacts: interactive pages that both you and Fenix can use.
* Excel files, including a pay-period timesheet.
* Fixed: saving a memory partway through a chat could end it with a Claude API error.
* Fixed: opening Fenix a second time could stop the one already running.
* Shift log and paycheck totals.
* Fenix no longer says something was saved unless it was.
* Tables, charts and drawings in replies.
* Calendar: events, repeating dates and your work schedule, by voice or in a month view.
* Ctrl+Alt+Space now just brings Fenix up, without turning on the mic.
* Security fix: a crafted web address could run commands on the PC without approval.
* Fixed: opening apps, files, folders and websites always failed.
* Fixed: Desktop, Documents, Downloads and Pictures now mean the folders Windows uses (including OneDrive).
* Fenix minimizes after opening something, so you can see it.
* Screen awareness: ask about what's on your screen.
* TV typing, backspace and Roku search.

### v1.0.4 (2026-12-06)

* The side panel can be hidden and shown.
* The message box no longer shows a scrollbar unless your text is longer than the box.
* TV remote buttons: up, down, left, right, OK, back and home on a Roku TV through Home Assistant.
* Home Assistant: control lights, thermostat, locks, garage, scenes and more by voice or text, and ask about
sensors and device states. Set up in tray → Setup \& keys (address + long-lived access token, stored encrypted).
If Home Assistant runs on the same PC, leave the address empty (uses http://localhost:8123).

### v1.0.3 (2026-12-06)

* Wake words: Fenix answers whenever "Fenix" or "Captain" is said; "Hey Fenix" alone chimes and waits for the question.
* Listening button to turn always-on listening on or off.
* Flight tracking now includes the route and scheduled/estimated landing time.
* A voice request that needs approval brings the hidden window forward.
* Follow-up questions without the wake word for 8 seconds after Fenix answers; "Fenix, stop" interrupts.
* Memory: Fenix remembers facts you tell it across chats ("Fenix remembers" panel, × to forget).
* Reminders and timers, spoken out loud when due (one-off or daily).
* Media and PC control: play/pause/skip, volume, what's playing, lock the PC.
* Flight alerts: announce when a flight lands, takes off or passes nearby; sky watch for interesting or military aircraft.
* Live radar map of planes within 40 nm, coloured by altitude, with click-to-track and an expanded view.
* FEATURES.md: this file, updated with every release.

### v1.0.2 (2026-12-06)

* Full-screen window with no title bar (no minimize/close buttons); Alt+F4 hides to the tray.
* Updates also install after Fenix hasn't been the active window for 10 minutes.

### v1.0.1 (2026-12-06)

* First release of the Fenix desktop app with automatic updates.

