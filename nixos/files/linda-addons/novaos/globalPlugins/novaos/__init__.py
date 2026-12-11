# Nova OS add-on for Linda (NVDA on Linux).
# Copyright (C) 2026 Nova OS. GNU General Public License version 2 or later.
"""Nova OS's own Linda commands.

Linda+Alt+B  move to the menu bar, or to the header bar's main menu in GTK 4 / libadwaita
             programs, which have no menu bar (F10 is tried last)
Linda+Alt+H  read the menu bar or header bar of the window in front without moving to it
Linda+Alt+D  document information: its name, where the caret is, lines and words
Linda+Alt+P  read the document from the top, leaving the caret where it is
Linda+Alt+U  open Nova OS Update in Settings (Linda updates come the same way)
Linda+Alt+G  list these Nova OS commands

Stream deck mode and trackpad gestures (novaos-streamdeck, a system service) send Linda commands
through a socket in the user's runtime folder, $XDG_RUNTIME_DIR/novaos-linda.sock: one datagram
per command, such as "next", "previous", "activate", "sayall", "stop" or "say Stream deck on".

The add-on also teaches Linda GNOME Shell (window switcher, volume and brightness popups,
workspace names) and Files (the folder just opened); see appModules.
"""

import os
import re
import shutil
import socket
import subprocess
import threading

import addonHandler
import api
import appModuleHandler
import controlTypes
import globalPluginHandler
import queueHandler
import speech
import textInfos
import ui
from logHandler import log
from NVDAObjects import NVDAObject
from scriptHandler import script
from speech import sayAll

try:
	addonHandler.initTranslation()
except Exception:
	_ = lambda text: text  # noqa: E731

#: Executable names whose app modules here cannot be named after them, as Python module names
#: cannot hold a dash.
EXECUTABLE_ALIASES = {
	"gnome-shell": "gnome_shell",
}

SCRCAT = "Nova OS"
#: Bounds for walking a window's accessible tree: a huge document must never freeze the reader.
WALK_LIMIT = 600
WALK_DEPTH = 9
#: How far below a window's top edge a control still counts as part of its header bar, in pixels.
HEADER_BAR_HEIGHT = 72
MAIN_MENU_NAMES = re.compile(r"^(main menu|menu|application menu|primary menu|open menu|more options)$", re.I)

R = controlTypes.Role
S = controlTypes.State
BUTTON_ROLES = {R.BUTTON, R.TOGGLEBUTTON, R.MENUBUTTON, R.SPLITBUTTON, R.DROPDOWNBUTTON}
HEADER_ROLES = BUTTON_ROLES | {R.EDITABLETEXT, R.COMBOBOX, R.TAB, R.STATICTEXT, R.LABEL, R.HEADING}


def _walk(root, limit=WALK_LIMIT, depth=WALK_DEPTH):
	"""Breadth first, so the bars near a window's top come before what is inside its content."""
	queue = [(root, 0)]
	seen = 0
	while queue and seen < limit:
		obj, level = queue.pop(0)
		seen += 1
		yield obj
		if level >= depth:
			continue
		try:
			role = obj.role
			# A document's or a list's contents are never part of a menu or header bar.
			if role in (R.DOCUMENT, R.LIST, R.TREEVIEW, R.TABLE, R.TERMINAL) and obj is not root:
				continue
			children = obj.children
		except Exception:
			continue
		queue.extend((child, level + 1) for child in children if child)


def _visible(obj) -> bool:
	try:
		states = obj.states
	except Exception:
		return False
	return S.INVISIBLE not in states and S.OFFSCREEN not in states


def _findMenuBar(window):
	for obj in _walk(window):
		try:
			if obj.role == R.MENUBAR and _visible(obj) and obj.childCount:
				return obj
		except Exception:
			continue
	return None


def _headerBarItems(window) -> list:
	"""The controls along the window's top edge: a GTK 4 header bar exposes no role of its own."""
	try:
		top = window.location.top
	except Exception:
		top = None
	items = []
	for obj in _walk(window):
		if obj is window:
			continue
		try:
			role = obj.role
			if role not in HEADER_ROLES or not _visible(obj):
				continue
			if top is not None:
				loc = obj.location
				if loc is None or loc.top - top > HEADER_BAR_HEIGHT:
					continue
			if role in (R.STATICTEXT, R.LABEL, R.HEADING) and not obj.name:
				continue
			items.append(obj)
		except Exception:
			continue
	# Left to right, as they are seen.
	try:
		items.sort(key=lambda o: (o.location.left if o.location else 0))
	except Exception:
		pass
	return items


def _mainMenuButton(items):
	for obj in items:
		try:
			if obj.role in BUTTON_ROLES and MAIN_MENU_NAMES.match((obj.name or "").strip()):
				return obj
		except Exception:
			continue
	for obj in items:
		try:
			if obj.role in BUTTON_ROLES and S.HASPOPUP in obj.states:
				return obj
		except Exception:
			continue
	return None


def _describe(obj) -> str:
	name = (obj.name or "").strip()
	role = obj.role
	if role in (R.STATICTEXT, R.LABEL, R.HEADING):
		return name
	roleText = role.displayString
	if role in BUTTON_ROLES and S.HASPOPUP in obj.states:
		roleText = _("menu button")
	return f"{name} {roleText}".strip() if name else roleText


def _documentObject():
	"""The object whose text is the document: browse mode's, or the focused text."""
	focus = api.getFocusObject()
	ti = getattr(focus, "treeInterceptor", None)
	if ti is not None and getattr(ti, "isReady", False) and not getattr(ti, "passThrough", True):
		return ti, focus
	return focus, focus


def _runDetached(argv) -> bool:
	if not shutil.which(argv[0]) and not os.path.exists(argv[0]):
		return False
	try:
		env = {k: v for k, v in os.environ.items() if k not in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONPATH", "PYTHONHOME", "GTK_PATH")}
		subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
		return True
	except OSError:
		log.debugWarning("Nova OS: could not start %r", argv, exc_info=True)
		return False


#: How far below a nameless container the pointer's label is looked for: a few levels, a few nodes.
LABEL_LIMIT = 16
LABEL_DEPTH = 3


def _labelBelow(root):
	"""The first name found inside a nameless container, breadth first. Web programs (Discord, Chrome)
	wrap a list entry's name in nested sections that have no name themselves."""
	queue = [(root, 0)]
	seen = 0
	while queue and seen < LABEL_LIMIT:
		obj, level = queue.pop(0)
		seen += 1
		if obj is not root:
			try:
				name = (obj.name or "").strip()
			except Exception:
				name = ""
			if name:
				return name
		if level >= LABEL_DEPTH:
			continue
		try:
			queue.extend((child, level + 1) for child in obj.children if child)
		except Exception:
			continue
	return ""


#: Controls that stand for the whole entry under them: a nameless thing inside one is read as the entry.
ENTRY_ROLES = {
	getattr(R, name)
	for name in ("LINK", "BUTTON", "TOGGLEBUTTON", "LISTITEM", "TAB", "MENUITEM", "CHECKBOX", "RADIOBUTTON", "TREEVIEWITEM")
	if hasattr(R, name)
}
#: How many levels up the entry that a nameless thing belongs to is looked for.
ENTRY_DEPTH = 4


def _pointerName(obj) -> str:
	"""What the pointer is over: the object's own name, else the first name inside it, else the name of
	the entry (link, button, list item) it is part of. Web programs wrap an entry's name in nested,
	nameless sections, so the pointer is usually over one of those."""
	try:
		name = (obj.name or "").strip()
	except Exception:
		name = ""
	if name:
		return name
	name = _labelBelow(obj)
	if name:
		return name
	parent = obj
	for _level in range(ENTRY_DEPTH):
		try:
			parent = parent.parent
			if parent is None:
				break
			if parent.role in ENTRY_ROLES:
				return (parent.name or "").strip()
		except Exception:
			break
	return ""


class PointerName(NVDAObject):
	"""Under the pointer, Linda says what an object is called, and its state where it has one (checked,
	expanded), never its role: not "link", "button", "list", "text" or "section". Text under the pointer
	is still read, so a message or a link inside one is read in full."""

	def event_mouseMove(self, x, y):
		try:
			if not self._mouseEntered:
				self._mouseEntered = True
				speech.cancelSpeech()
				self._namedUnderPointer = False
				if (self.name or "").strip():
					speech.speakObjectProperties(self, reason=controlTypes.OutputReason.MOUSE, name=True, states=True)
					self._namedUnderPointer = True
				else:
					label = _pointerName(self)
					if label:
						speech.speakText(label)
						self._namedUnderPointer = True
			# A link, button or list entry is read by its name only: its text under the pointer is the
			# same name followed by its address, which would be read out as well.
			if self.role in ENTRY_ROLES or getattr(self, "_namedUnderPointer", False):
				return
		except Exception:
			log.debugWarning("Nova OS: pointer name failed", exc_info=True)
		super().event_mouseMove(x, y)


class QuietContainer(PointerName):
	"""A pane, panel, section or article: only a container. Its name is still read where it has one,
	but never its role word, and moving into it says nothing at all."""

	isPresentableFocusAncestor = False
	roleText = " "


class SilentRole(NVDAObject):
	"""A dialog: its name is read, never the word "dialog"."""

	roleText = " "


QUIET_ROLES = {R.PANE, R.PANEL, getattr(R, "ROOTPANE", R.PANE), R.SECTION, R.ARTICLE}


class TextAreaWithoutMenuState(NVDAObject):
	"""A GTK 4 text area (GNOME Text Editor, Ptyxis' find bar, libadwaita apps) marks itself as having a
	popup for its right-click menu, so Linda said "edit, submenu, multi line" on every focus. NVDA never
	says it of a Windows text area."""

	def _get_states(self):
		states = super().states
		states.discard(S.HASPOPUP)
		return states


#: Commands the stream deck and trackpad gestures send: a word, and the global commands to try.
REMOTE_SCRIPTS = {
	"next": ("navigatorObject_nextInFlow", "navigatorObject_next"),
	"previous": ("navigatorObject_previousInFlow", "navigatorObject_previous"),
	"activate": ("review_activate",),
	"current": ("navigatorObject_current",),
	"parent": ("navigatorObject_parent",),
	"child": ("navigatorObject_firstChild",),
	"focus": ("navigatorObject_toFocus",),
	"reportfocus": ("reportCurrentFocus",),
	"sayall": ("sayAll",),
	"title": ("title",),
	"time": ("dateTime",),
}


class _RemoteGesture:
	"""Stands in for the key or touch that a global command normally gets."""
	isModifier = False
	displayName = "Nova OS"
	identifiers = ()
	speechEffectWhenExecuted = None
	shouldPreventSystemIdle = False

	def send(self):
		pass


def _pointerMoved(text):
	try:
		x, y = (int(part) for part in text.split()[:2])
		import mouseHandler
		mouseHandler.internal_mouseEvent(mouseHandler.WM_MOUSEMOVE, x, y, False)
	except Exception:
		log.debugWarning("Nova OS: pointer position %r not used", text, exc_info=True)


def _runRemote(text):
	word, _, rest = text.strip().partition(" ")
	if word == "say":
		if rest:
			ui.message(rest)
		return
	if word == "stop":
		import speech
		speech.cancelSpeech()
		return
	if word == "pointer":
		# The Nova OS Shell extension reports where the pointer is: Linda follows the mouse on the X
		# display only, and GNOME on Wayland tells programs nothing about the pointer.
		_pointerMoved(rest)
		return
	import globalCommands
	for name in REMOTE_SCRIPTS.get(word, ()):
		func = getattr(globalCommands.commands, "script_" + name, None)
		if func is not None:
			func(_RemoteGesture())
			return
	log.debugWarning("Nova OS: unknown remote command %r", text)


class _RemoteCommands(threading.Thread):
	"""The socket the stream deck service writes Linda commands to (mode 0600: this user and root)."""

	def __init__(self):
		super().__init__(name="Nova OS remote commands", daemon=True)
		runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
		self.path = os.path.join(runtime, "novaos-linda.sock")
		self.sock = None
		self.running = True

	def open(self):
		try:
			os.unlink(self.path)
		except OSError:
			pass
		self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
		old = os.umask(0o077)
		try:
			self.sock.bind(self.path)
		finally:
			os.umask(old)
		self.sock.settimeout(1.0)

	def run(self):
		while self.running:
			try:
				data = self.sock.recv(1024)
			except socket.timeout:
				continue
			except OSError:
				break
			text = data.decode("utf-8", "replace")
			queueHandler.queueFunction(queueHandler.eventQueue, self._safe, text)

	@staticmethod
	def _safe(text):
		try:
			_runRemote(text)
		except Exception:
			log.debugWarning("Nova OS: remote command %r failed", text, exc_info=True)

	def stop(self):
		self.running = False
		try:
			self.sock.close()
		except Exception:
			pass
		try:
			os.unlink(self.path)
		except OSError:
			pass


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def chooseNVDAObjectOverlayClasses(self, obj, clsList):
		try:
			role = obj.role
			if role in QUIET_ROLES:
				clsList.insert(0, QuietContainer)
			else:
				clsList.insert(0, PointerName)
				if role == R.DIALOG:
					clsList.insert(0, SilentRole)
				elif role == R.EDITABLETEXT and S.MULTILINE in obj.states and S.HASPOPUP in obj.states:
					clsList.insert(0, TextAreaWithoutMenuState)
		except Exception:
			pass

	def __init__(self):
		super().__init__()
		for executable, module in EXECUTABLE_ALIASES.items():
			try:
				appModuleHandler.registerExecutableWithAppModule(executable, module)
			except Exception:
				log.debugWarning("Nova OS: alias %s failed", executable, exc_info=True)
		self._remote = None
		try:
			self._remote = _RemoteCommands()
			self._remote.open()
			self._remote.start()
		except Exception:
			log.debugWarning("Nova OS: no remote command socket", exc_info=True)
			self._remote = None

	def terminate(self):
		if self._remote is not None:
			self._remote.stop()
		super().terminate()

	@script(
		description=_("Moves to the menu bar, or to the header bar's main menu in programs that have no menu bar"),
		category=SCRCAT,
		gesture="kb:NVDA+alt+b",
	)
	def script_goToMenuBar(self, gesture):
		window = api.getForegroundObject()
		if window is None:
			ui.message(_("No window"))
			return
		menuBar = _findMenuBar(window)
		if menuBar is not None:
			# The program's own key opens its menu bar with the first menu's items, which the
			# focus then reads: Alt in Chromium and Electron programs, F10 in GTK ones.
			toolkit = (getattr(menuBar, "toolkit", "") or "").lower()
			key = "f10" if toolkit.startswith(("gtk", "gail")) else "alt"
			try:
				from keyboardHandler import KeyboardInputGesture

				KeyboardInputGesture.fromName(key).send()
				return
			except Exception:
				log.debugWarning("Nova OS: sending %s failed", key, exc_info=True)
			first = menuBar.firstChild
			try:
				(first or menuBar).setFocus()
				if first is not None and first.actionCount:
					first.doAction()
			except Exception:
				log.debugWarning("Nova OS: opening the first menu failed", exc_info=True)
			ui.message(_("Menu bar"))
			return
		items = _headerBarItems(window)
		button = _mainMenuButton(items)
		if button is not None:
			try:
				button.doAction()
				return
			except Exception:
				try:
					button.setFocus()
					ui.message(_describe(button))
					return
				except Exception:
					pass
		# GTK opens the primary menu or menu bar on F10.
		try:
			from keyboardHandler import KeyboardInputGesture

			KeyboardInputGesture.fromName("f10").send()
		except Exception:
			ui.message(_("This window has no menu bar"))

	@script(
		description=_("Reads the menu bar or the header bar of the window in front without moving to it"),
		category=SCRCAT,
		gesture="kb:NVDA+alt+h",
	)
	def script_readMenuBar(self, gesture):
		window = api.getForegroundObject()
		if window is None:
			ui.message(_("No window"))
			return
		menuBar = _findMenuBar(window)
		if menuBar is not None:
			names = [c.name for c in menuBar.children if c and c.name]
			ui.message(_("Menu bar: {items}").format(items=", ".join(names) or _("empty")))
			return
		items = _headerBarItems(window)
		if not items:
			ui.message(_("No menu bar or header bar found"))
			return
		ui.message(_("Header bar: {items}").format(items=", ".join(filter(None, (_describe(o) for o in items)))))

	@script(
		description=_("Reports the document's name, where the caret is, and how many lines and words it has"),
		category=SCRCAT,
		gesture="kb:NVDA+alt+d",
	)
	def script_documentInfo(self, gesture):
		doc, focus = _documentObject()
		window = api.getForegroundObject()
		title = (getattr(window, "name", "") or "").strip()
		parts = [title] if title else []
		try:
			whole = doc.makeTextInfo(textInfos.POSITION_ALL)
			text = whole.text or ""
		except Exception:
			text = ""
		if not text.strip():
			parts.append(_("no document text here"))
			ui.message(", ".join(parts))
			return
		lines = text.count("\n") + 1
		words = len(text.split())
		try:
			before = doc.makeTextInfo(textInfos.POSITION_FIRST)
			caret = doc.makeTextInfo(textInfos.POSITION_CARET)
			before.setEndPoint(caret, "endToStart")
			upTo = before.text or ""
			line = upTo.count("\n") + 1
			column = len(upTo) - (upTo.rfind("\n") + 1) + 1
			parts.append(_("line {line} of {lines}, column {column}").format(line=line, lines=lines, column=column))
		except Exception:
			parts.append(_("{lines} lines").format(lines=lines))
		parts.append(_("{words} words, {chars} characters").format(words=words, chars=len(text)))
		ui.message(", ".join(parts))

	@script(
		description=_("Reads the document from the top without moving the caret"),
		category=SCRCAT,
		gesture="kb:NVDA+alt+p",
	)
	def script_readFromTop(self, gesture):
		doc, _focus = _documentObject()
		try:
			start = doc.makeTextInfo(textInfos.POSITION_FIRST)
		except Exception:
			ui.message(_("No document text here"))
			return
		api.setReviewPosition(start)
		sayAll.SayAllHandler.readText(sayAll.CURSOR.REVIEW, startedFromScript=True)

	@script(
		description=_("Checks for Nova OS updates, which bring Linda's updates too"),
		category=SCRCAT,
		gesture="kb:NVDA+alt+u",
	)
	def script_checkUpdates(self, gesture):
		# Nova OS Update in Settings, as Windows Update is.
		if not _runDetached(["nova-settings", "system"]):
			ui.message(_("Settings is not installed"))

	@script(
		description=_("Lists the Nova OS commands"),
		category=SCRCAT,
		gesture="kb:NVDA+alt+g",
	)
	def script_help(self, gesture):
		ui.message(
			_(
				"Nova OS commands. Linda Alt B, menu bar. Linda Alt H, read the menu or header bar. "
				"Linda Alt D, document information. Linda Alt P, read the document from the top. "
				"Linda Alt U, check for updates. Control Windows Shift R restarts Linda, "
				"Control Alt N turns it off and on. Windows B goes to the dock, Windows T to the top bar. Control Shift Windows Alt D turns the activity log on and off.",
			),
		)
