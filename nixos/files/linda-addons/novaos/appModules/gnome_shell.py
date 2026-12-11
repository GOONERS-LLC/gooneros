# Nova OS add-on for Linda. GNU General Public License version 2 or later.
"""App module for GNOME Shell, which Linda's own modules (written for MATE) do not cover.

The shell's popups never take the focus: the Alt+Tab and Super+Tab switchers mark their current
item selected, and the volume and brightness popups change a level bar's value. Linda hears a
background program only for the events its app module asks for, so they are asked for here and
spoken as Linda speaks marco's switcher on MATE. Notifications are alerts, which Linda already
speaks.

The global plugin maps the executable gnome-shell to this module, as a module name cannot hold a
dash.
"""

import time

import api
import appModuleHandler
import controlTypes
import speech
import ui
from NVDAObjects import NVDAObject

R = controlTypes.Role
S = controlTypes.State
SWITCHER_ROLES = {R.LISTITEM, R.BUTTON, R.TOGGLEBUTTON, R.ICON, R.LABEL, R.PANEL}
#: The same value again within this many seconds is the popup repeating itself.
REPEAT_WINDOW = 0.6


def _ownsFocus(obj) -> bool:
	focus = api.getFocusObject()
	try:
		return focus is not None and focus.processID == obj.processID
	except Exception:
		return False


def _itemName(obj) -> str:
	name = (obj.name or "").strip()
	if name:
		return name
	try:
		for child in obj.children:
			text = (child.name or "").strip()
			if text:
				return text
	except Exception:
		pass
	return ""


class MainStage(NVDAObject):
	"""GNOME Shell's whole-screen window, which takes the foreground whenever the dock or the top bar
	has the keyboard. "Main stage window" says nothing useful, so it is never spoken."""

	isPresentableFocusAncestor = False

	def event_foreground(self):
		pass


class AppModule(appModuleHandler.AppModule):
	backgroundEvents = frozenset({"stateChange", "valueChange"})

	def chooseNVDAObjectOverlayClasses(self, obj, clsList):
		try:
			if obj.role in (R.WINDOW, R.FRAME) and (obj.name or "") == "Main stage":
				clsList.insert(0, MainStage)
		except Exception:
			pass

	_last: tuple[str, float] = ("", 0.0)

	def _say(self, text: str, interrupt: bool = True) -> None:
		now = time.monotonic()
		if text == self._last[0] and now - self._last[1] < REPEAT_WINDOW:
			return
		self._last = (text, now)
		if interrupt:
			speech.cancelSpeech()
		ui.message(text)

	def event_stateChange(self, obj, nextHandler):
		try:
			selected = S.SELECTED in obj.states
			role = obj.role
		except Exception:
			return nextHandler()
		# With the focus in the shell (the overview, a top bar menu) Linda follows the focus already.
		if selected and role in SWITCHER_ROLES and not _ownsFocus(obj):
			name = _itemName(obj)
			if name:
				self._say(name)
				return
		nextHandler()

	def event_valueChange(self, obj, nextHandler):
		try:
			role = obj.role
		except Exception:
			return nextHandler()
		# The volume and brightness popups: a level bar the user never focuses.
		if role == R.PROGRESSBAR and not _ownsFocus(obj):
			value = (obj.value or "").strip()
			if value:
				label = ""
				try:
					parent = obj.parent
					for sibling in parent.children if parent else ():
						if sibling.role in (R.LABEL, R.STATICTEXT) and sibling.name:
							label = sibling.name.strip()
							break
				except Exception:
					pass
				self._say(f"{label} {value}".strip())
				return
		nextHandler()
