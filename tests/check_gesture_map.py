"""Sanity-check the driver without NVDA: stubs NVDA modules, loads the driver and checks the gesture map,
key repeat and selection mode. Run: python -I tests/check_gesture_map.py"""

import builtins
import collections
import importlib.util
import pathlib
import sys
import time
import types

DRIVER = pathlib.Path(__file__).resolve().parent.parent / "addon" / "brailleDisplayDrivers" / "brailliantB.py"


def normalize(identifier: str) -> str:  # same algorithm as inputCore.normalizeGestureIdentifier
	prefix, main = identifier.lower().split(":", 1)
	return f"{prefix}:{'+'.join(sorted(main.split('+')))}"


def chord(dots: str, *extra: str) -> str:
	"""Normalized id of space + dots (e.g. "14"), as a BI 20X chord."""
	return normalize("br(brailliantB):" + "+".join(["space", *(f"dot{d}" for d in dots), *extra]))


class GlobalGestureMap(dict):
	pass


def stub(name: str, **attrs):
	mod = types.ModuleType(name)
	mod.__dict__.update(attrs)
	sys.modules[name] = mod
	return mod


class _Base:
	pass


class _Base2:
	pass


class _Action:
	def __init__(self):
		self.handlers = []

	def register(self, handler):
		self.handlers.append(handler)

	def unregister(self, handler):
		if handler in self.handlers:
			self.handlers.remove(handler)

	def notify(self):
		for h in list(self.handlers):
			h()


def _scriptDecorator(**kwargs):
	def wrap(func):
		func.scriptGestures = [kwargs["gesture"]] if kwargs.get("gesture") else []
		return func

	return wrap


builtins._ = lambda s: s
messages = []
foreground = types.SimpleNamespace(windowHandle=1)
stub("serial", PARITY_EVEN="E")
stub("inputCore", GlobalGestureMap=GlobalGestureMap, NoInputGestureAction=Exception)
stub("logHandler", log=types.SimpleNamespace(info=print, debug=print, debugWarning=print))
stub("bdDetect", DriverRegistrar=object, ProtocolType=types.SimpleNamespace(HID="hid", SERIAL="serial"))
stub("ui", message=messages.append)
stub("queueHandler", eventQueue=None, queueFunction=lambda queue, func, *args: func(*args))
stub("api", getForegroundObject=lambda: foreground)
appModuleHandler = stub("appModuleHandler", post_appSwitch=_Action())
stub("keyboardHandler", KeyboardInputGesture=types.SimpleNamespace(fromName=lambda name: name))
stub("scriptHandler", script=_scriptDecorator)


class ScriptableObject:
	pass


stub("baseObject", ScriptableObject=ScriptableObject)
stub("hwIo", Serial=object, Hid=object, intToByte=lambda i: bytes([i]), boolToByte=lambda b: bytes([b]))
braille = stub("braille")
braille.display = stub("braille.display")
braille.display.driver = stub("braille.display.driver", BrailleDisplayDriver=_Base)
braille.display.gesture = stub("braille.display.gesture", BrailleDisplayGesture=_Base)
braille.input = stub("braille.input")
braille.input.gesture = stub("braille.input.gesture", BrailleInputGesture=_Base2)

spec = importlib.util.spec_from_file_location("brailliantB", DRIVER)
drv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drv)

# NVDA only finds the driver's own commands (selection mode) if the driver is a ScriptableObject.
assert issubclass(drv.BrailleDisplayDriver, ScriptableObject), "Driver must be a ScriptableObject"

# --- Gesture map: every chord does exactly one thing, and every action has exactly one chord. ---
owners = collections.defaultdict(list)
for cls, scripts in drv.BrailleDisplayDriver.gestureMap.items():
	for script, gestures in scripts.items():
		assert isinstance(gestures, tuple), script
		assert len(gestures) == 1, f"{script} has more than one chord: {gestures}"
		for g in gestures:
			owners[normalize(g)].append(f"{cls}.{script}")
for attr in vars(drv.BrailleDisplayDriver).values():  # Driver scripts declared with @script.
	for g in getattr(attr, "scriptGestures", ()):
		owners[normalize(g)].append(f"driver.{attr.__name__}")
dupes = {g: s for g, s in owners.items() if len(s) > 1}
assert not dupes, f"Chords bound twice: {dupes}"

assert chord("456", "dot8") not in owners, "Device local-command bypass must stay unbound"
for g in owners:
	keys = g.split(":", 1)[1].split("+")
	# A chord of only dots is braille typing; every command must include space or a non-dot key.
	assert not all(k.startswith("dot") for k in keys), f"{g} would break braille typing"
	# Keys the BI 20X doesn't have.
	assert not any(k in ("c1", "c2", "c3", "c4", "c5", "c6", "power") or k.startswith("stick") for k in keys), g

G = "globalCommands.GlobalCommands."
expected = {
	normalize("br(brailliantB):left"): G + "braille_scrollForward",
	normalize("br(brailliantB):right"): G + "braille_scrollBack",
	normalize("br(brailliantB):up"): G + "braille_nextLine",
	normalize("br(brailliantB):down"): G + "braille_previousLine",
	chord("14"): G + "kb:control+c",
	chord("1236"): G + "kb:control+v",
	chord("1346"): G + "kb:control+x",
	chord("12"): G + "kb:escape",
	chord("2345"): G + "kb:tab",
	chord("7"): G + "kb:backspace",
	chord("1245", "dot7"): G + "kb:control+g",
	chord("124", "dot7", "dot8"): G + "kb:f6",
	chord("24"): "browseMode.BrowseModeTreeInterceptor.elementsList",
	chord("12345"): G + "toggleVirtualBufferPassThrough",
	chord("5"): "driver.script_toggleSelectionMode",
	chord("46"): G + "kb:windows+e",
}
for gid, script in expected.items():
	assert owners[gid] == [script], (gid, owners[gid])
# Removed: duplicates of the thumb keys, word movement, second chords for Enter/Backspace/editing.
for gid in (chord("235"), chord("256"), chord("156"), chord("34"), chord("23456"), chord("8"), chord("2"), chord("37"), chord("67"), chord("36"), chord("15"), chord("145"), chord("45"),
		chord("14", "dot7"), chord("1", "dot7"), chord("38"), chord("28"), normalize("br(brailliantB):routing+space")):
	assert gid not in owners, (gid, owners[gid])
# The selection mode chord must not contain an arrow dot.
assert not {"dot1", "dot3", "dot4", "dot6"} & set(next(iter(drv.BrailleDisplayDriver.script_toggleSelectionMode.scriptGestures)).split(":")[1].split("+"))
commandCount = sum(len(s) for s in drv.BrailleDisplayDriver.gestureMap.values())
print(f"OK: gesture map, {commandCount} commands, {len(owners)} chords, no duplicates")


def fakeScript(name):
	f = lambda gesture: name  # noqa: E731
	f.__name__ = "script_" + name
	return f


# --- Key repeat eligibility. ---
for name in ("braille_scrollForward", "braille_nextLine", "kb:upArrow", "kb:shift+downArrow", "kb:pageDown", "kb:backspace"):
	assert drv._isRepeatable(fakeScript(name)), name
for name in ("kb:alt+tab", "kb:alt+f4", "kb:control+c", "kb:enter", "braille_dots", "braille_eraseLastCell", "showGui",
		"review_nextWord", "kb:windows+d"):
	assert not drv._isRepeatable(fakeScript(name)), name
print("OK: repeat eligibility")


def newDriver():
	d = drv.BrailleDisplayDriver.__new__(drv.BrailleDisplayDriver)
	d._keysDown, d._ignoreKeyReleases, d._repeatFired = set(), False, False
	d._selectionMode, d._selectionWindow = False, None
	d._repeatLock, d._repeatStop = drv.threading.Lock(), None
	return d


# --- Selection mode. ---
d = newDriver()
assert d._adjustScript(fakeScript("kb:upArrow")).__name__ == "script_kb:upArrow"
d.script_toggleSelectionMode(None)
assert d._selectionMode and messages[-1] == "Selection mode on"
assert d._adjustScript(fakeScript("kb:upArrow")).__name__ == "script_kb:shift+upArrow"
assert d._adjustScript(fakeScript("kb:control+End")).__name__ == "script_kb:control+shift+End"
assert d._adjustScript(fakeScript("kb:shift+leftArrow")).__name__ == "script_kb:shift+leftArrow"
assert d._adjustScript(fakeScript("kb:alt+tab")).__name__ == "script_kb:alt+tab"  # Not navigation; ends the mode...
d._selectionMode = True
assert d._adjustScript(fakeScript("braille_scrollForward"))(None) == "braille_scrollForward"
assert d._selectionMode  # Braille scrolling keeps the mode.
assert d._adjustScript(fakeScript("kb:control+c"))(None) == "kb:control+c"
assert not d._selectionMode and messages[-1] == "Selection mode off", messages
# Switching programs turns it off.
appModuleHandler.post_appSwitch.register(d._onAppSwitch)
d.script_toggleSelectionMode(None)
appModuleHandler.post_appSwitch.notify()
assert not d._selectionMode and messages[-1] == "Selection mode off"
# Switching windows within one program turns it off at the next command, which then is not changed.
d.script_toggleSelectionMode(None)
foreground.windowHandle = 2
assert d._adjustScript(fakeScript("kb:upArrow")).__name__ == "script_kb:upArrow"
assert not d._selectionMode
foreground.windowHandle = 1
print("OK: selection mode")

# --- Key repeat timing, simulated with HID key reports (report 0x04 + pressed key ids + 0x00). ---
executed = []
SCRIPT_FOR_KEYS = {
	frozenset({17}): "braille_nextLine",  # thumb key: repeatable
	frozenset({10, 2}): "kb:upArrow",  # space+dot1: repeatable
	frozenset({10, 2, 8}): "kb:control+g",  # space+dot1+dot7: not repeatable
	frozenset({10, 2, 5}): "kb:control+c",  # space+dot1+dot4: not repeatable
}


class FakeGesture:
	def __init__(self, keys):
		self.script = fakeScript(SCRIPT_FOR_KEYS.get(frozenset(keys), "showGui"))


drv.InputGesture = FakeGesture
sys.modules["inputCore"].manager = types.SimpleNamespace(executeGesture=lambda g: executed.append(g.script.__name__[7:]))
drv.REPEAT_DELAY, drv.REPEAT_INTERVAL = 0.1, 0.05
d = newDriver()


def report(*keyIds):
	d._hidOnReceive(b"\x04" + bytes(keyIds) + b"\x00")


def run(*steps):
	"""Each step is (keys held, seconds). Ends with all keys released."""
	executed.clear()
	for keys, seconds in steps:
		report(*keys)
		time.sleep(seconds)
	report()
	time.sleep(0.15)  # Make sure no stray repeat fires after release.
	return list(executed)


assert run(([17], 0.02)) == ["braille_nextLine"]  # Short press fires once, on release.
held = run(([17], 0.4))  # Held: repeats; the release does not fire again.
assert 4 <= len(held) <= 8 and set(held) == {"braille_nextLine"}, held
assert run(([10, 2, 5], 0.4)) == ["kb:control+c"]  # Not repeatable: fires once, on release.
# Chord built quickly: only the full chord fires.
assert run(([10], 0.01), ([10, 2], 0.02), ([10, 2, 8], 0.02)) == ["kb:control+g"]
# Part of a chord held too long starts repeating; the keys added afterwards must not fire a second command.
result = run(([10, 2], 0.25), ([10, 2, 8], 0.2))
assert result and set(result) == {"kb:upArrow"}, result
# After everything is released, the next chord works normally again.
assert run(([10, 2, 5], 0.02)) == ["kb:control+c"]
print("OK: key repeat")
