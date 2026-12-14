# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2012-2026 NV Access Limited, Babbage B.V., Leonard de Ruijter
# Copyright (C) 2026 Hermis Kasperavičius (Brailliant BI 20X key bindings)
# This file may be used under the terms of the GNU General Public License, version 2 or later, as modified by the NVDA license.
# For full terms and any additional permissions, see the NVDA license file: https://github.com/nvaccess/nvda/blob/master/copying.txt

"""HumanWare Brailliant driver, replacing NVDA's built-in ``brailliantB`` driver.

Based on NVDA 2026.3 ``source/brailleDisplayDrivers/brailliantB.py``. The hardware and
protocol code is unchanged. Differences: the default gesture map (see ``_buildGestureMap``),
key repeat while a command is held, and a text selection mode.
Because add-on driver directories come first on ``brailleDisplayDrivers.__path__``,
this module is loaded instead of the built-in one while the add-on is enabled.
"""

import functools
import threading
import time
from collections.abc import Callable

import serial
import api
import appModuleHandler
import braille
import braille.display
import braille.display.driver
import braille.display.gesture
import inputCore
import keyboardHandler
from baseObject import ScriptableObject
import queueHandler
import ui
from logHandler import log
from scriptHandler import script
import braille.input.gesture
import bdDetect
import hwIo
from hwIo import intToByte, boolToByte

TIMEOUT = 0.2
BAUD_RATE = 115200
PARITY = serial.PARITY_EVEN
DELAY_AFTER_CONNECT = 1.0
INIT_ATTEMPTS = 3
INIT_RETRY_DELAY = 0.2

# Serial
HEADER = b"\x1b"
MSG_INIT = b"\x00"
MSG_INIT_RESP = b"\x01"
MSG_DISPLAY = b"\x02"
MSG_KEY_DOWN = b"\x05"
MSG_KEY_UP = b"\x06"

# HID
HR_CAPS = b"\x01"
HR_KEYS = b"\x04"
HR_BRAILLE = b"\x05"
HR_POWEROFF = b"\x07"
HID_USAGE_PAGE = 0x93

KEY_NAMES = {
	1: "power",  # Brailliant BI 32, 40 and 80.
	# Braille keyboard (all devices except Brailliant 80).
	# On the BI 20X, dot7 is the Backspace key and dot8 is the Enter key.
	2: "dot1",
	3: "dot2",
	4: "dot3",
	5: "dot4",
	6: "dot5",
	7: "dot6",
	8: "dot7",
	9: "dot8",
	10: "space",
	# Command keys (Brailliant BI 32, 40 and 80; not present on the BI 20X).
	11: "c1",
	12: "c2",
	13: "c3",
	14: "c4",
	15: "c5",
	16: "c6",
	# Thumb keys (all devices).
	17: "up",
	18: "left",
	19: "right",
	20: "down",
	# Joystick (Brailliant BI 14).
	21: "stickUp",
	22: "stickDown",
	23: "stickLeft",
	24: "stickRight",
	25: "stickAction",
	# BrailleNote Touch calibration key events.
	30: "calibrationOk",
	31: "calibrationFail",
	32: "calibrationEmpty",
	34: "calibrationReset",
}
FIRST_ROUTING_KEY = 80
DOT1_KEY = 2
DOT8_KEY = 9
SPACE_KEY = 10

#: Dots of the letters a-z in (8-dot) computer braille.
LETTER_DOTS = {
	"a": "1",
	"b": "12",
	"c": "14",
	"d": "145",
	"e": "15",
	"f": "124",
	"g": "1245",
	"h": "125",
	"i": "24",
	"j": "245",
	"k": "13",
	"l": "123",
	"m": "134",
	"n": "1345",
	"o": "135",
	"p": "1234",
	"q": "12345",
	"r": "1235",
	"s": "234",
	"t": "2345",
	"u": "136",
	"v": "1236",
	"w": "2456",
	"x": "1346",
	"y": "13456",
	"z": "1356",
}

#: Function keys F1-F12 use the letters a-l (a-j are also the braille digits 1-0).
FUNCTION_KEY_LETTERS = "abcdefghijkl"

# Key repeat: while a key combination is held unchanged, its command repeats.
#: Seconds a combination must be held before the first repeat.
REPEAT_DELAY = 1.0
#: Seconds between repeats.
REPEAT_INTERVAL = 0.2
#: Braille scripts that repeat while held (script names without the "script_" prefix).
REPEATABLE_SCRIPTS = frozenset(
	{
		"braille_scrollBack",
		"braille_scrollForward",
		"braille_previousLine",
		"braille_nextLine",
	},
)
#: Emulated keys (lower case) that repeat while held, with or without shift/control.
REPEATABLE_KEYS = frozenset(
	{"uparrow", "downarrow", "leftarrow", "rightarrow", "pageup", "pagedown", "backspace", "delete", "tab"},
)
#: Emulated keys (lower case) that get shift added while selection mode is on.
NAVIGATION_KEYS = frozenset(
	{"uparrow", "downarrow", "leftarrow", "rightarrow", "home", "end", "pageup", "pagedown"},
)
#: Modifier key names (lower case) as used in "kb:" emulation script names.
MODIFIER_KEYS = frozenset(
	{
		"shift",
		"leftshift",
		"rightshift",
		"control",
		"leftcontrol",
		"rightcontrol",
		"alt",
		"leftalt",
		"rightalt",
		"windows",
		"leftwindows",
		"rightwindows",
		"nvda",
	},
)
#: Scripts that end selection mode (they act on the selection or type text).
SELECTION_ENDING_SCRIPTS = frozenset({"braille_dots", "braille_enter", "braille_eraseLastCell"})


def _scriptName(scriptFunc) -> str:
	"""The script name without the "script_" prefix, e.g. "braille_nextLine" or "kb:shift+upArrow"."""
	name = getattr(scriptFunc, "__name__", "") or ""
	return name[len("script_") :] if name.startswith("script_") else name


def _parseKbScript(name: str) -> tuple[set[str], str] | None:
	"""For an emulated key script name such as "kb:shift+upArrow", return ({"shift"}, "upArrow")."""
	if not name.startswith("kb:"):
		return None
	parts = name[3:].split("+")
	mods = {p.lower() for p in parts if p.lower() in MODIFIER_KEYS}
	mains = [p for p in parts if p.lower() not in MODIFIER_KEYS]
	if len(mains) != 1:
		return None
	return mods, mains[0]


def _isRepeatable(scriptFunc) -> bool:
	name = _scriptName(scriptFunc)
	if name in REPEATABLE_SCRIPTS:
		return True
	parsed = _parseKbScript(name)
	if not parsed:
		return False
	mods, main = parsed
	return main.lower() in REPEATABLE_KEYS and mods <= {"shift", "control"}


def _gid(*keys: str) -> str:
	"""Build a brailliantB gesture identifier, e.g. _gid("space", "dot1") -> "br(brailliantB):space+dot1"."""
	return "br(brailliantB):" + "+".join(keys)


def _space(dots: str, *extra: str) -> str:
	"""Gesture id for space + the given dot numbers (e.g. "134") + any extra key names."""
	return _gid("space", *(f"dot{d}" for d in dots), *extra)


#: Letters whose Control shortcut already has its own single chord (cut, copy, paste, undo, redo, find,
#: select all), so space+Backspace+letter is not bound for them.
CONTROL_LETTERS_WITH_OWN_CHORD = frozenset("acfvxyz")


def _buildGestureMap() -> inputCore.GlobalGestureMap:
	# Space chords follow Apple VoiceOver's braille commands and HumanWare's "Brailliant BI X with iOS" guide,
	# translated to the closest Windows/NVDA action. Chords VoiceOver doesn't define keep a PC meaning.
	# Each action has exactly one chord.
	m: dict[str, tuple[str, ...]] = {
		# Thumb keys. Left/right and up/down are deliberately swapped compared to NVDA's built-in
		# driver, so that on the BI 20X the keys left of the Home button move back and the keys
		# right of it move forward.
		"braille_scrollBack": (_gid("right"),),
		"braille_scrollForward": (_gid("left"),),
		"braille_previousLine": (_gid("down"),),
		"braille_nextLine": (_gid("up"),),
		"braille_toggleTether": (_gid("up", "down"),),
		"braille_toFocus": (_gid("left", "right"),),
		"braille_routeTo": (_gid("routing"),),
		"braille_selectRange": (_gid("multiRouting"),),
		# Navigation (VO: previous/next item, rotor previous/next, first/last item, scroll pages).
		"kb:upArrow": (_space("1"),),
		"kb:downArrow": (_space("4"),),
		"kb:leftArrow": (_space("3"),),
		"kb:rightArrow": (_space("6"),),
		"kb:control+home": (_space("123"),),  # VO: first item
		"kb:control+end": (_space("456"),),  # VO: last item
		"kb:pageUp": (_space("3456"),),  # VO: scroll up one page
		"kb:pageDown": (_space("1456"),),  # VO: scroll down one page
		"kb:home": (_space("246"),),  # VO: scroll left one page
		"kb:end": (_space("135"),),  # VO: scroll right one page (space+o)
		"kb:escape": (_space("12"),),  # VO: escape / back (space+b)
		"kb:windows+e": (_space("46"),),  # File Explorer (the VO notification center chord)
		"kb:applications": (_space("25"),),  # VO Mac: shortcut menu
		"kb:alt": (_space("234"),),  # VO Mac: menu bar (space+s)
		"kb:windows": (_space("125"),),  # VO: Home button (space+h)
		"kb:windows+d": (_space("2567"),),  # VO Mac: go to desktop
		"toggleVirtualBufferPassThrough": (_space("12345"),),  # VO: QuickNav -> NVDA browse/focus mode
		# Interaction.
		"kb:volumeUp": (_space("345"),),
		"kb:volumeDown": (_space("126"),),
		# Reading and speech.
		"sayAll": (_space("1235"),),  # VO: read from item (space+r)
		"speechMode": (_space("134"),),  # VO: speech on/off (space+m)
		"toggleInputHelp": (_space("13"),),  # VO: help (space+k)
		"toggleScreenCurtain": (_space("123456"),),  # VO: screen curtain
		"showGui": (_space("1345"),),  # NVDA menu (space+n)
		# Editing (VO).
		"kb:tab": (_space("2345"),),  # space+t
		"kb:shift+tab": (_space("1256"),),
		# Enter alone (dot8) already presses Enter, so space+Enter is not bound.
		# Backspace alone (dot7) already presses Backspace; space+Backspace is kept because it repeats when held,
		# while dot7 alone must not repeat (it is part of many 8-dot characters).
		"kb:backspace": (_space("7"),),  # space+Backspace (VO 8-dot Delete)
		"kb:delete": (_space("78"),),  # forward delete: space+Backspace+Enter
		"kb:control+x": (_space("1346"),),  # cut: space+x
		"kb:control+c": (_space("14"),),  # copy: space+c
		"kb:control+v": (_space("1236"),),  # paste: space+v
		"kb:control+z": (_space("1356"),),  # undo: space+z
		"kb:control+y": (_space("2346"),),  # redo
		"kb:control+f": (_space("124"),),  # find: space+f
		"kb:control+a": (_space("2356"),),  # select all
		# Windows switching (no VoiceOver equivalent).
		"kb:alt+tab": (_space("136"),),  # space+u
		"kb:alt+f4": (_space("13456"),),  # space+y
	}
	for letter, dots in LETTER_DOTS.items():
		if letter not in CONTROL_LETTERS_WITH_OWN_CHORD:
			# Space + Backspace (dot7) + letter = Control+letter.
			m[f"kb:control+{letter}"] = (_space(dots + "7"),)
		# Space + Enter (dot8) + letter = Alt+letter (menus and access keys).
		# Space + Enter + dots 4-5-6 is the device's local-command bypass; it is not a letter, so no clash.
		m[f"kb:alt+{letter}"] = (_space(dots + "8"),)
	for number, letter in enumerate(FUNCTION_KEY_LETTERS, start=1):
		# Space + Backspace + Enter + a-l = F1-F12.
		m[f"kb:f{number}"] = (_space(LETTER_DOTS[letter] + "78"),)
	return inputCore.GlobalGestureMap(
		{
			"globalCommands.GlobalCommands": m,
			# Called directly rather than emulating NVDA+F7, which outside browse mode would send
			# Insert+F7 to the application.
			"browseMode.BrowseModeTreeInterceptor": {"elementsList": (_space("24"),)},  # VO: item chooser
		},
	)


# ScriptableObject is needed for the driver's own commands (script_toggleSelectionMode): NVDA only looks up
# scripts on a braille display driver that is a ScriptableObject, as the Handy Tech and ALVA drivers are.
class BrailleDisplayDriver(braille.display.driver.BrailleDisplayDriver, ScriptableObject):
	_dev: hwIo.Serial | hwIo.Hid
	name = "brailliantB"
	# Translators: The name of a series of braille displays.
	description = _("HumanWare Brailliant BI/B series / BrailleNote Touch (BI 20X add-on)")
	isThreadSafe = True
	supportsAutomaticDetection = True

	@classmethod
	def registerAutomaticDetection(cls, driverRegistrar: bdDetect.DriverRegistrar):
		driverRegistrar.addUsbDevices(
			bdDetect.ProtocolType.HID,
			{
				"VID_1C71&PID_C111",  # Mantis Q 40
				"VID_1C71&PID_C101",  # Chameleon 20
				"VID_1C71&PID_C131",  # Brailliant BI 40X
				"VID_1C71&PID_C141",  # Brailliant BI 20X
			},
			matchFunc=bdDetect.HIDUsagePageMatchFuncFactory(HID_USAGE_PAGE),
		)
		driverRegistrar.addUsbDevices(
			bdDetect.ProtocolType.HID,
			{
				"VID_1C71&PID_C121",  # Humanware BrailleOne 20 HID
				"VID_1C71&PID_CE01",  # NLS eReader 20 HID
				"VID_1C71&PID_C006",  # Brailliant BI 32, 40 and 80
				"VID_1C71&PID_C022",  # Brailliant BI 14
				"VID_1C71&PID_C00A",  # BrailleNote Touch
				"VID_1C71&PID_C00E",  # BrailleNote Touch v2
			},
		)
		driverRegistrar.addUsbDevices(
			bdDetect.ProtocolType.SERIAL,
			{
				"VID_1C71&PID_C005",  # Brailliant BI 32, 40 and 80
				"VID_1C71&PID_C021",  # Brailliant BI 14
			},
		)
		driverRegistrar.addBluetoothDevices(
			lambda m: (
				(
					m.type == bdDetect.ProtocolType.SERIAL
					and (
						m.id.startswith("Brailliant B")
						or m.id == "Brailliant 80"
						or "BrailleNote Touch" in m.id
					)
				)
				or (
					m.type == bdDetect.ProtocolType.HID
					and m.deviceInfo.get("manufacturer") == "Humanware"
					and (
						(
							m.deviceInfo.get("product")
							in (
								"APH Chameleon 20",
								"APH Mantis Q40",
								"Brailliant BI 40X",
								"Brailliant BI 20X",
							)
							and bdDetect._isHIDUsagePageMatch(m, HID_USAGE_PAGE)
						)
						or m.deviceInfo.get("product")
						in (
							"Brailliant HID",
							"Humanware BrailleOne",
							"NLS eReader",
							"NLS eReader Humanware",
						)
					)
				)
			),
		)

	@classmethod
	def getManualPorts(cls):
		return braille.display.getSerialPorts()

	def __init__(self, port="auto"):
		super().__init__()
		log.info("Using brailliantB driver from the Brailliant BI 20X add-on")
		self.numCells = 0

		for portType, portId, port, portInfo in self._getTryPorts(port):  # noqa: B020, PLR1704
			self.isHid = portType == bdDetect.ProtocolType.HID
			# Try talking to the display.
			try:
				if self.isHid:
					self._dev = hwIo.Hid(port, onReceive=self._hidOnReceive)
				else:
					self._dev = hwIo.Serial(
						port,
						baudrate=BAUD_RATE,
						parity=PARITY,
						timeout=TIMEOUT,
						writeTimeout=TIMEOUT,
						onReceive=self._serOnReceive,
					)
			except OSError:
				log.debugWarning("", exc_info=True)
				continue  # Couldn't connect.
			# The Brailliant can fail to init if you try immediately after connecting.
			time.sleep(DELAY_AFTER_CONNECT)
			# Sometimes, a few attempts are needed to init successfully.
			for attempt in range(INIT_ATTEMPTS):
				if attempt > 0:  # Not the first attempt
					time.sleep(INIT_RETRY_DELAY)  # Delay before next attempt.
				self._initAttempt()
				if self.numCells:
					break  # Success!
			if self.numCells:
				# A display responded.
				log.info(
					f"Found display with {self.numCells} cells connected via {portType} ({port})",
				)
				break
			# This device can't be initialized. Move on to the next (if any).
			self._dev.close()

		else:
			raise RuntimeError("No display found")

		self._keysDown = set()
		self._ignoreKeyReleases = False
		self._selectionMode = False
		#: Window handle of the foreground window when selection mode was turned on.
		self._selectionWindow: int | None = None
		#: Guards the repeat loop against key releases, so a held command is never also fired on release.
		self._repeatLock = threading.Lock()
		self._repeatStop: threading.Event | None = None
		#: True once a held command has repeated; the rest of that key combination is then ignored
		#: until all keys are released, so a chord that was still being built doesn't fire as well.
		self._repeatFired = False
		appModuleHandler.post_appSwitch.register(self._onAppSwitch)

	# Key repeat

	def _startRepeat(self):
		"""(Re)start the repeat timer for the keys currently held."""
		with self._repeatLock:
			self._stopRepeatLocked()
			if not self._keysDown:
				return
			stop = self._repeatStop = threading.Event()
		threading.Thread(
			target=self._repeatLoop,
			args=(frozenset(self._keysDown), stop),
			name=f"{__name__}.repeat",
			daemon=True,
		).start()

	def _stopRepeat(self):
		with self._repeatLock:
			self._stopRepeatLocked()

	def _stopRepeatLocked(self):
		if self._repeatStop:
			self._repeatStop.set()
			self._repeatStop = None

	def _repeatLoop(self, keys: frozenset[int], stop: threading.Event):
		if stop.wait(REPEAT_DELAY):
			return
		try:
			if not _isRepeatable(InputGesture(keys).script):
				return
		except Exception:
			log.debugWarning("Could not resolve script for key repeat", exc_info=True)
			return
		while True:
			with self._repeatLock:
				if stop.is_set():
					return
				# The command has fired while held, so releasing the keys must not fire it again,
				# and keys added to the combination now must not start another command.
				self._ignoreKeyReleases = True
				self._repeatFired = True
				try:
					inputCore.manager.executeGesture(InputGesture(keys))
				except inputCore.NoInputGestureAction:
					pass
			if stop.wait(REPEAT_INTERVAL):
				return

	# Selection mode

	@staticmethod
	def _foregroundWindow() -> int | None:
		return getattr(api.getForegroundObject(), "windowHandle", None)

	def _setSelectionMode(self, on: bool):
		if self._selectionMode == on:
			return
		self._selectionMode = on
		self._selectionWindow = self._foregroundWindow() if on else None
		# Translators: Reported when selection mode of the Brailliant driver is toggled.
		message = _("Selection mode on") if on else _("Selection mode off")
		# This can be called from the key input threads, so speak from NVDA's main thread.
		queueHandler.queueFunction(queueHandler.eventQueue, ui.message, message)

	def _onAppSwitch(self):
		self._setSelectionMode(False)

	@script(
		# Translators: Input help description of a Brailliant driver command.
		description=_(
			"Toggles selection mode: while it is on, cursor movement commands from the braille display select text",
		),
		category=_("Braille"),
		# Only dots 2 and 5 are free of the arrow dots (1, 3, 4, 6), so this chord can't be confused with an arrow.
		gesture="br(brailliantB):space+dot5",
	)
	def script_toggleSelectionMode(self, gesture):
		self._setSelectionMode(not self._selectionMode)

	def _adjustScript(self, scriptFunc: Callable | None) -> Callable | None:
		"""Apply selection mode to the script a gesture resolved to."""
		if not scriptFunc or not self._selectionMode:
			return scriptFunc
		if self._foregroundWindow() != self._selectionWindow:
			# Switched to another window (within the same program, so no app switch was reported).
			self._setSelectionMode(False)
			return scriptFunc
		name = _scriptName(scriptFunc)
		if name == "toggleSelectionMode":
			return scriptFunc
		parsed = _parseKbScript(name)
		if parsed:
			mods, main = parsed
			if main.lower() in NAVIGATION_KEYS:
				if mods & {"alt", "leftalt", "rightalt", "windows", "leftwindows", "rightwindows", "nvda"}:
					return scriptFunc
				if mods & {"shift", "leftshift", "rightshift"}:
					return scriptFunc  # Already selecting.
				keyName = "+".join([*sorted(mods), "shift", main])
				emuGesture = keyboardHandler.KeyboardInputGesture.fromName(keyName)

				def selectScript(gesture):
					inputCore.manager.emulateGesture(emuGesture)

				selectScript.__name__ = f"script_kb:{keyName}"
				selectScript.__doc__ = scriptFunc.__doc__
				return selectScript
		elif name not in SELECTION_ENDING_SCRIPTS:
			# Braille scrolling, NVDA commands etc. don't affect selection mode.
			return scriptFunc

		# Any other emulated key (copy, cut, delete...) or typing ends selection mode.
		@functools.wraps(scriptFunc)
		def endSelectionScript(gesture):
			self._setSelectionMode(False)
			return scriptFunc(gesture)

		return endSelectionScript

	def _initAttempt(self):
		if self.isHid:
			# Ensure to set self.numCells only at the end of this method to prevent display writes before the capabilities/numCells request
			numCells = 0
			# First try to get cell count from _writeSize
			try:
				# _writeSize includes 4 bytes of overhead, so subtract 4
				numCells = self._dev._writeSize - 4
			except AttributeError:
				log.debugWarning("Could not get _writeSize from HID device")

			# Adjust numCells based on reported number of cells
			try:
				data: bytes = self._dev.getFeature(HR_CAPS)
				reportedNumCells = data[24]
				if reportedNumCells > 0:
					# Update numCells based on reported cell count from the device
					numCells = reportedNumCells
				else:
					log.debugWarning("Could not get number of cells from HID device using HR_CAPS")
			except OSError:
				return  # Fail!
			self.numCells = numCells
		else:
			# This will cause the display to return the number of cells.
			# The _serOnReceive callback will see this and set self.numCells.
			self._serSendMessage(MSG_INIT)
			self._dev.waitForRead(TIMEOUT)

	def terminate(self):
		self._stopRepeat()
		appModuleHandler.post_appSwitch.unregister(self._onAppSwitch)
		try:
			super().terminate()
		finally:
			# Make sure the device gets closed.
			# If it doesn't, we may not be able to re-open it later.
			self._dev.close()

	def _serSendMessage(self, msgId: bytes, payload: bytes | int | bool = b""):
		if not isinstance(payload, bytes):
			if isinstance(payload, int):
				payload: bytes = intToByte(payload)
			elif isinstance(payload, bool):
				payload: bytes = boolToByte(payload)
			else:
				raise TypeError("Expected arg 'payload' to be of type 'bytes, int, or bool'")
		data = b"".join(
			[
				HEADER,
				msgId,
				intToByte(len(payload)),
				payload,
			],
		)
		self._dev.write(data)

	def _serOnReceive(self, data: bytes):
		if data != HEADER:
			log.debugWarning("Ignoring byte before header: %r" % data)  # noqa: UP031
			return
		msgId = self._dev.read(1)
		length = ord(self._dev.read(1))
		payload = self._dev.read(length)
		self._serHandleResponse(msgId, payload)

	def _serHandleResponse(self, msgId: bytes, payload: bytes):
		if msgId == MSG_INIT_RESP:
			if payload[0] != 0:
				# Communication not allowed.
				log.debugWarning("Display at %r reports communication not allowed" % self._dev.port)  # noqa: UP031
				return
			self.numCells = payload[2]

		elif msgId == MSG_KEY_DOWN:
			payload = ord(payload)
			self._keysDown.add(payload)
			if not self._repeatFired:
				# This begins a new key combination.
				self._ignoreKeyReleases = False
				self._startRepeat()

		elif msgId == MSG_KEY_UP:
			payload = ord(payload)
			self._stopRepeat()
			self._handleKeyRelease()
			self._keysDown.discard(payload)
			if not self._keysDown:
				self._repeatFired = False

		else:
			log.debugWarning(
				f"Unknown message: id {msgId!r}, payload {payload!r}",
			)

	def _hidOnReceive(self, data: bytes):
		# Indexing bytes gives an int, where slicing gives a byte, so 0:1 will return a bytes of length 1
		rId: bytes = data[0:1]
		if rId == HR_KEYS:
			keys = data[1:].split(b"\x00", 1)[0]
			keys = {keyInt for keyInt in keys}
			if keys == self._keysDown:
				return  # Nothing changed; keep any repeat running.
			pressed = len(keys) > len(self._keysDown)
			self._stopRepeat()
			if pressed and not self._repeatFired:
				# Press. This begins a new key combination.
				self._ignoreKeyReleases = False
			elif len(keys) < len(self._keysDown):
				self._handleKeyRelease()
			self._keysDown = keys
			if not keys:
				self._repeatFired = False
			elif pressed and not self._repeatFired:
				self._startRepeat()

		elif rId == HR_POWEROFF:
			log.debug("Powering off")
		else:
			log.debugWarning("Unknown report: %r" % data)  # noqa: UP031

	def _handleKeyRelease(self):
		if self._ignoreKeyReleases or not self._keysDown:
			return
		try:
			inputCore.manager.executeGesture(InputGesture(self._keysDown))
		except inputCore.NoInputGestureAction:
			pass
		# Any further releases are just the rest of the keys in the combination being released,
		# so they should be ignored.
		self._ignoreKeyReleases = True

	def display(self, cells: list[int]):
		# cells will already be padded up to numCells.
		cellBytes = b"".join(intToByte(cell) for cell in cells)
		if self.isHid:
			outputReport: bytes = b"".join(
				[
					HR_BRAILLE,  # id
					b"\x01\x00",  # Module 1, offset 0
					intToByte(self.numCells),  # length
					cellBytes,
				],
			)
			#: Humanware HID devices require the use of HidD_SetOutputReport when
			# sending data to the device via HID, as WriteFile seems to block forever
			# or fail to reach the device at all.
			self._dev.setOutputReport(outputReport)
		else:
			self._serSendMessage(MSG_DISPLAY, cellBytes)

	gestureMap = _buildGestureMap()


class InputGesture(braille.display.gesture.BrailleDisplayGesture, braille.input.gesture.BrailleInputGesture):
	source = BrailleDisplayDriver.name

	def __init__(self, keys):
		super().__init__()
		self.keyCodes = set(keys)

		self.keyNames = names = []
		isBrailleInput = True
		routingIndexes: list[int] = []
		for key in self.keyCodes:
			if isBrailleInput:
				if DOT1_KEY <= key <= DOT8_KEY:
					self.dots |= 1 << (key - DOT1_KEY)
				elif key == SPACE_KEY:
					self.space = True
				else:
					# This is not braille input.
					isBrailleInput = False
					self.dots = 0
					self.space = False
			if key >= FIRST_ROUTING_KEY:
				routingIndexes.append(key - FIRST_ROUTING_KEY)
			else:
				try:
					names.append(KEY_NAMES[key])
				except KeyError:
					log.debugWarning("Unknown key with id %d" % key)  # noqa: UP031
		if routingIndexes:
			routingIndexes.sort()
			self.cellIndexes = routingIndexes
			names.append(self.idForCellCount(len(routingIndexes)))

		self.id = "+".join(names)

	def _get_script(self):
		scriptFunc = super()._get_script()
		display = braille.handler.display if braille.handler else None
		if isinstance(display, BrailleDisplayDriver):
			scriptFunc = display._adjustScript(scriptFunc)
		self.script = scriptFunc
		return scriptFunc
