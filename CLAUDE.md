# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project goal

An NVDA add-on with a braille display driver for the **HumanWare Brailliant BI 20X**, with BI 20X-specific
default key bindings. The driver is deliberately named **`brailliantB`** so that it *replaces* NVDA's built-in
driver while the add-on is enabled (the user's decision). Add-on driver directories are put ahead of the built-in
ones on `brailleDisplayDrivers.__path__`.

## Layout and commands

- `addon/` — the add-on as it is zipped: `manifest.ini` and `brailleDisplayDrivers/brailliantB.py`.
- `python build.py` (or `build.bat`, which pauses afterwards) — regenerates `addon/doc/en/readme.html` from
  `readme.txt` (never edit the HTML by hand), then writes `dist/<name>-<version>.nvda-addon` (a zip of `addon/`). Name and version come from
  `addon/manifest.ini`, so bump `version` there for each release, or the previous zip is overwritten. Install it by opening that file.
- `python -I tests/check_gesture_map.py` — loads the driver against stubbed NVDA modules and asserts that no gesture ID
  is bound twice, that the device bypass chord stays free, and that a few key bindings hold. Run it after editing the gesture map.
  It is a single plain script (no pytest, no way to run one check alone) and prints one `OK:` line per section
  (gesture map, repeat eligibility, selection mode, key repeat). The first failing assert stops it.
- Real testing needs NVDA 2026.3+ and the device. Input help (NVDA+1) announces gesture names, and the NVDA log
  shows "Using brailliantB driver from the Brailliant BI 20X add-on" when the override is active.
- `readme.txt` — short plain-text user guide: what differs from NVDA's driver, plus every default shortcut. It is also
  the add-on's help (manifest `docFileName = readme.html`, opened from the Add-on Store's Help button). The user wants
  it simple and natural, not detailed or AI-sounding. Update it whenever bindings or behaviour change. `build.py`
  converts it: `====`/`----` underlines become headings, `- ` lines a list, lines with a two-space column gap a
  Keys/Action table, and indented lines continue the row above. Keep that format. Neither it nor anything in
  `addon/` may mention Claude, CLAUDE.md, `reference/` or other dev-only files.
- `claude_start.bat` / `claude_resume.bat` only launch Claude Code.

## The driver (`addon/brailleDisplayDrivers/brailliantB.py`)

It is a copy of NVDA 2026.3's built-in driver. The pristine copy, for comparison, is `reference/brailliantB-2026.3.py`
(from tag `release-2026.3`; unchanged in 2026.3.2 and master as of 2026-12-14). The hardware and protocol code is upstream's. The changes are the gesture
map (`_buildGestureMap()` replaces the upstream literal dict), key repeat and selection mode. The key-state handling in
`_hidOnReceive` / `_serHandleResponse` was extended for repeat. Keep everything else in sync with upstream.
To check for upstream drift, download
`https://raw.githubusercontent.com/nvaccess/nvda/master/source/brailleDisplayDrivers/brailliantB.py` to the scratchpad
and `diff --strip-trailing-cr` it against the pristine copy (the add-on file has CRLF endings, upstream LF). Port any
change into the add-on driver, then replace the pristine copy. `diff --strip-trailing-cr reference/brailliantB-2026.3.py
addon/brailleDisplayDrivers/brailliantB.py` shows everything the add-on changed.

Default bindings:
- **Thumb keys are swapped** compared with upstream: `left` = scroll forward, `right` = scroll back, `up` = next line,
  `down` = previous line. The user reported that, with NVDA's defaults, the two keys left of the Home button moved
  forward. The physical position of each key ID may therefore differ from BRLTTY's naming in the table below.
  Trust the user's hardware testing over that table.
- Keyboard emulation uses only **space chords**. A chord of dots without space is braille typing (`bk:dots`), so
  don't bind any. The layout follows **Apple VoiceOver's braille chords** (Apple's "Common braille commands for VoiceOver"
  support pages for iPhone and Mac) and HumanWare's iOS guide (`reference/humanware/`), each mapped to the closest Windows/NVDA action. Examples:
  space+c/v/x/z copy/paste/cut/undo, space+b Escape, space+t Tab, space+h Windows key.
  Chords VoiceOver doesn't define keep PC meanings (alt+tab = space+u, alt+f4 = space+y).
  **Every action has exactly one chord, and every chord exactly one action** (the user's rule: no duplicates, no
  extra commands). Removed on purpose: space+2/5 pan (duplicated the thumb keys), word movement, c1–c6/joystick
  bindings (keys the BI 20X lacks), second chords for editing, space+Enter (dot8 alone is already Enter; space+Backspace stays only because it repeats when held and dot7 alone must not), `review_activate`,
  `braille_translate`, and the braille modifier toggles. The generated families are: Space+dot7+letter = Control+letter
  (skipping `CONTROL_LETTERS_WITH_OWN_CHORD`), Space+dot8+letter = Alt+letter, Space+dot7+dot8+a–l = F1–F12.
  NVDA commands are bound directly rather than by emulating NVDA+key: `toggleVirtualBufferPassThrough`, and
  `browseMode.BrowseModeTreeInterceptor` → `elementsList`. Emulating NVDA+F7 outside browse mode would send
  Insert+F7 to the application. Never bind Space+dot8+dots 4-5-6: that chord is
  the firmware's local-command bypass. The user asked to stay as close to VoiceOver as possible without conflicts,
  so check new bindings against the VoiceOver list first.
- Added behaviour beyond upstream (all in the driver):
  - **Key repeat**: when a combination is held unchanged for `REPEAT_DELAY`, a thread re-executes it every
    `REPEAT_INTERVAL` until any key changes. A command fired while held is not fired again on release
    (`_ignoreKeyReleases` is set under `_repeatLock`). Only whitelisted commands repeat (`_isRepeatable`:
    braille scrolling and line commands, arrows, Page Up/Down, Backspace, Delete and Tab with at most
    Shift/Control). Never make Alt+Tab, Alt+F4, Enter or braille typing repeatable. `REPEAT_DELAY` is 1.0 s, so a thumb
    resting on a key while reading doesn't scroll twice. Once a repeat has fired, `_repeatFired` makes the rest of that
    key combination inert until all keys are up, so a chord that was still being built can't fire a second command.
  - **The driver class must also inherit `baseObject.ScriptableObject`** (as `handyTech.py` and `alva.py` do).
    NVDA's `braille.display.driver.BrailleDisplayDriver` is not scriptable, and `scriptHandler` only searches
    the display for scripts when it is a `ScriptableObject`. Without it, `@script` commands on the driver silently
    never run. This bug made space+dot5 do nothing in 0.4.1. The stubbed test can't catch real MRO problems, so
    it only asserts the base class.
  - **Selection mode** (`script_toggleSelectionMode`, space+dot5. Its chord must not contain the arrow dots 1/3/4/6): `InputGesture._get_script` passes the resolved
    script through `driver._adjustScript`. While the mode is on, emulated navigation keys get Shift added. Any
    other emulated key or braille typing turns the mode off first. Braille and NVDA commands leave it unchanged.
    It also turns off on `appModuleHandler.post_appSwitch`, and at the next command if the foreground window changed.
    Announcements are queued to the main thread (`queueHandler`) because `_adjustScript` runs on the input threads.
    This works on resolved scripts, so the user's own rebinds in Input Gestures are respected.
  - Select all is space+dots 2-3-5-6 (VoiceOver's). The user removed VoiceOver's select left/right chords, and also
    notifications (Windows+N), voice typing (Windows+H), say current line and report formatting. Don't add them back.
    space+4-6 is now Windows+E (File Explorer).
- `tests/check_gesture_map.py` enforces the one-chord-per-action rule, no dot-only chords, no c1–c6/stick keys,
  and an arrow-free selection chord. It also covers repeat eligibility, selection mode (including app and window
  switches), and simulated HID timing (press, hold, slowly built chords).
- `minimumNVDAVersion` is 2026.3 because the driver imports `braille.display.*` / `braille.input.gesture`.
  The `braille` package split happened in 2026.3, so the driver won't load on older NVDA.

## Reference material (`reference/`, not project code)

`reference/` is git-ignored and exists only on this machine. The user wants only what's required kept in it:
`brailliantB-2026.3.py` (the pristine upstream driver, above) and `humanware/`, the BI 20X User Guide 2.3,
Getting Started Guide and "working with iOS" guide (`.docx`/`.pdf`, plus extracted `.txt`, copyrighted by HumanWare). `dist/` and `addon/doc/` are build output and ignored too.

- NVDA source: github.com/nvaccess/nvda (`source/braille/`, `globalCommands.py`, `inputCore.py`, `scriptHandler.py`,
  `keyboardHandler.py`, `vkCodes.py`). Clone it to the scratchpad when needed, not into the project.
- BRLTTY's HumanWare driver (`Drivers/Braille/HumanWare/` in github.com/brltty/brltty) is an independent source for key IDs and protocol.
- The installed NVDA (2026.3) is at `C:\Program Files\NVDA`. Its compiled modules (Python 3.13 `.pyc`) are in
  `library.zip`, so search them for names as strings to confirm a script or key name exists.
  The user config is at `%APPDATA%\nvda`; user gesture overrides go in `gestures.ini` there. NVDA's logging level
  is IO, so `%TEMP%\nvda.log` records every display gesture and the script it ran: the evidence for hardware tests.

## How the upstream `brailliantB` driver works

NVDA's upstream `brailliantB.py` already supports the BI 20X
(USB HID `VID_1C71&PID_C141`, Bluetooth HID product "Brailliant BI 20X", HID usage page `0x93`). Read it first.
The key paths are:

- **HID input**: report `0x04` holds the IDs of all currently pressed keys, ending with `0x00`. The driver compares
  the pressed-key set with the previous one. When the set shrinks for the first time, it fires a single
  `InputGesture(keysDown)` through `inputCore.manager.executeGesture`, then ignores the remaining releases.
  Gestures therefore fire **on release**, with **no auto-repeat and no long-press handling**.
- **Output**: `setOutputReport(0x05, 0x01 0x00, numCells, cells)`. HumanWare HID requires `HidD_SetOutputReport`
  because `WriteFile` hangs. The cell count comes from the `HR_CAPS` (0x01) feature report, byte 24.
- **Serial protocol** (ESC, msgId, len, payload) is used only by the older BI 32/40/80/14.
- `InputGesture` subclasses both `BrailleDisplayGesture` and `BrailleInputGesture`. Pure dot/space chords
  also produce `bk:` identifiers, so braille typing works (`bk:dot7` = erase last cell, `bk:dot8` = enter, in
  `globalCommands.py`). Gesture IDs look like `br(brailliantB):space+dot1`, with routing keys as `routing` / `multiRouting`.
- Key IDs that are not in `KEY_NAMES` are logged as "Unknown key" and dropped. They can never reach the gesture system.

### BI 20X keys and their HID key IDs

| Physical key (user guide) | ID | NVDA `brailliantB` name | BRLTTY name |
|---|---|---|---|
| Dots 1–6 | 2–7 | dot1–dot6 | Dot1–Dot6 |
| Backspace (left little finger) | 8 | dot7 | Dot7 |
| Enter (right little finger) | 9 | dot8 | Dot8 |
| Space (two bars, one ID) | 10 | space | Space |
| Previous thumb key (leftmost) | 17 | **up** | ThumbPrevious |
| Left thumb key | 18 | left | ThumbLeft |
| Right thumb key | 19 | right | ThumbRight |
| Next thumb key (rightmost) | 20 | **down** | ThumbNext |
| Cursor routing 1–20 | 80+ | routing | RoutingKey |

The BI 20X has **no command keys c1–c6** (IDs 11–16) and no joystick (21–25). NVDA's user guide lists c1–c6
for the BI 20X, which is incorrect for this model. The Home button, power and volume keys are handled by the
device firmware (Home exits Terminal mode). Neither BRLTTY nor NVDA sees them as input. Confirm on hardware
before relying on this. Device-side commands use Backspace/Enter chords, and `Space+Enter+dots 4-5-6` is the
firmware "local command" bypass, so avoid those combinations in defaults.

## How NVDA gestures and bindings work (for design decisions)

- A driver declares defaults in `gestureMap = inputCore.GlobalGestureMap({"globalCommands.GlobalCommands": {script: (gestureIds…)}})`.
  Values can be script names (`braille_scrollForward`) or emulated keys (`kb:tab`).
- The Input Gestures dialog (`gui/inputGestures.py`) can only bind **existing scripts that have a description**
  (see `inputCore.py` around "Scripts with no description are not displayed"). The user selects the command, presses Add, then
  presses the display keys, which are captured via `inputCore.manager._captureFunc`. The "Emulated system keyboard keys" category
  lets the user add any keyboard key (F1, etc.) as a new emulation target. A new *action* needs a new script in
  code: a driver script, or a global plugin.
- Available braille scripts are the `script_braille_*` functions in `globalCommands.py` (scrollBack/Forward,
  previousLine/nextLine, routeTo, selectRange, reportFormatting, toFocus, toggleTether, modifier toggles, and so on).
- The shadowing comes from `addonHandler/packaging.py`, which puts add-on directories first on the package's `__path__`.
- NVDA's other drivers are useful models for features `brailliantB` lacks. For example, `handyTech.py` and
  `albatross/` show richer key handling.
