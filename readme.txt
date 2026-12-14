Brailliant BI 20X driver for NVDA
=================================

This add-on replaces NVDA's HumanWare Brailliant driver with a version made for the Brailliant BI 20X.
The hardware support is the same as in NVDA. Only the keys and a few extras are different.

You need NVDA 2026.3 or newer. Open the .nvda-addon file to install it and restart NVDA.
In NVDA's braille settings the display is listed as
"HumanWare Brailliant BI/B series / BrailleNote Touch (BI 20X add-on)".
To go back to NVDA's own driver, disable or remove the add-on.


What's different
----------------
- The thumb keys are reversed. The two keys left of the round Home button move back,
  and the two on the right move forward.
- Commands are space chords, mostly the same ones VoiceOver uses on the iPhone.
  Each command has one chord.
- If you hold a command for a second, it repeats until you let go. This works for the thumb keys,
  the arrows, Page Up and Page Down, Backspace, Delete and Tab. Nothing else repeats.
- Selection mode (space+5): while it's on, moving the cursor selects text. It turns off when you
  use another command, type, or switch windows.

Typing works as usual. Dots on their own type text, Backspace (dot 7) erases and Enter (dot 8) presses Enter.
You can change any key in NVDA menu > Preferences > Input gestures.

Backspace and Enter are the two little-finger keys. Space is either space bar.
"space+1-2-3" means space together with dots 1, 2 and 3.


Thumb keys and routing keys
---------------------------
NVDA calls the thumb keys up, left, right and down (you'll hear these names in input help, NVDA+1).

left                            scroll forward
right                           scroll back
up                              next line
down                            previous line
up+down                         braille follows focus or review cursor
left+right                      back to the focus
routing key                     move the cursor there, or activate
two routing keys                select the text between them

Scrolling with left and right doesn't move the cursor. If you want to keep going with the arrows
from where you've scrolled to, press the routing key there first.


Moving around
-------------
space+1 / space+4               up / down arrow
space+3 / space+6               left / right arrow
space+2-4-6 / space+o           Home / End
space+1-2-3 / space+4-5-6       top / bottom (Control+Home / Control+End)
space+3-4-5-6 / space+1-4-5-6   Page Up / Page Down
space+b                         Escape
space+2-4                       elements list (browse mode)
space+1-2-3-4-5                 browse mode / focus mode


Windows
-------
space+h                         Windows key
space+u                         Alt+Tab
space+y                         Alt+F4
space+s                         Alt
space+2-5                       context menu
space+4-6                       File Explorer
space+2-5-6-Backspace           show desktop
space+3-4-5 / space+1-2-6       volume up / down


NVDA
----
space+n                         NVDA menu
space+r                         say all
space+m                         speech mode
space+k                         input help
space+1-2-3-4-5-6               screen curtain


Editing
-------
space+t / space+1-2-5-6         Tab / Shift+Tab
space+Backspace                 Backspace (repeats when held)
space+Backspace+Enter           Delete
space+x / space+c / space+v     cut / copy / paste
space+z / space+2-3-4-6         undo / redo
space+f                         find
space+2-3-5-6                   select all
space+5                         selection mode on/off


Other shortcuts
---------------
space+Backspace+letter          Control+letter, for example space+Backspace+s is Control+S.
                                Not for a, c, f, v, x, y and z, which have their own chords above.
space+Enter+letter              Alt+letter, for example space+Enter+f opens the File menu.
space+Backspace+Enter+a to l    F1 to F12 (a is F1, b is F2 and so on).

space+Enter+4-5-6 isn't used because the display needs it for its own commands.


Author
------
Hermis Kasperavičius <hermis.kasperavicius@gmail.com>
