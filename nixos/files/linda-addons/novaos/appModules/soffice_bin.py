# LibreOffice (soffice.bin) for Linda, read the way NVDA reads it on Windows.
#
# LibreOffice runs as soffice.bin, so Linda looks for this module, not NVDA's soffice one (which speaks
# IAccessible2 and does nothing here). What it changes, with LibreOffice's GTK 3 interface
# (SAL_USE_VCLPLUGIN=gtk3, which Nova OS sets):
#
# Writer: each paragraph is its own accessible object and takes the focus as the caret enters it, so
#   Linda said "paragraph, multi line, editable" before every line. A paragraph now says only its text,
#   a heading "heading level 2" and its text, and a line is never spoken twice when the caret moves into
#   the next paragraph. Ctrl+B, I, U, alignment and the other formatting keys say what changed
#   ("Bold on", "Align Center on"), from the toolbar buttons they switch, as NVDA's soffice module does.
# Calc: the sheet says only its name when it changes (Ctrl+Page Down); F2 says the cell being edited and
#   its content (LibreOffice gives the cell editor no accessible text); Linda+Alt+F reads the formula.
# Impress: a shape or text box that takes the focus says the text inside it; the slide's name is said
#   when the slide changes.
import time

import api
import appModuleHandler
import controlTypes
import core
import eventHandler
import speech
import textInfos
import ui
from logHandler import log
from NVDAObjects import NVDAObject
from scriptHandler import script

R = controlTypes.Role
S = controlTypes.State

#: When a document paragraph last took the focus.
_paragraphFocusTime = 0.0
#: A caret script finishing this soon after a paragraph took the focus would say the line again.
REPEAT_WINDOW = 0.5
#: Seconds after a formatting key in which toolbar changes are said.
FORMAT_WINDOW = 2.0


def _atspiRole(obj) -> str:
	return getattr(obj, "atspiRole", "") or ""


def _parentAtspiRole(obj) -> str:
	return getattr(obj, "atspiParentRole", "") or ""


def _descendantText(obj, limit: int = 40) -> str:
	"""The text of a shape's paragraphs, a few levels down."""
	words = []
	stack = [(obj, 0)]
	seen = 0
	while stack and seen < limit:
		node, depth = stack.pop(0)
		seen += 1
		try:
			if node is not obj and node.role in (R.PARAGRAPH, R.HEADING, R.STATICTEXT, R.EDITABLETEXT):
				info = node.makeTextInfo(textInfos.POSITION_ALL)
				text = info.text.strip()
				if text:
					words.append(text)
				continue
			if depth < 4:
				stack.extend((child, depth + 1) for child in (node.children or []))
		except Exception:
			continue
	return " ".join(words)


class WriterParagraph(NVDAObject):
	"""A paragraph or heading of a Writer document (or of a cell, text box or note being edited)."""

	def _get_name(self):
		# LibreOffice names a paragraph "Paragraph: 3 First words" (Impress describes it so); its text
		# is read anyway.
		return ""

	def _get_description(self):
		return None

	def _get_roleText(self):
		# "paragraph" is never said, as NVDA says nothing of a Word paragraph on Windows.
		if self.role == R.PARAGRAPH:
			return " "
		return super().roleText

	def _get_states(self):
		states = super().states
		states.discard(S.MULTILINE)
		states.discard(S.EDITABLE)
		return states

	def _get_isPresentableFocusAncestor(self):
		return False

	def _get__hasNavigableText(self):
		# Its line is still read as it takes the focus, without "editable".
		return True

	def event_gainFocus(self):
		global _paragraphFocusTime
		_paragraphFocusTime = time.time()
		super().event_gainFocus()

	def _caretScriptPostMovedHelper(self, speakUnit, gesture, info=None):
		# The caret moved into another paragraph, whose focus already said its line: say it once.
		recent = time.time() - _paragraphFocusTime < REPEAT_WINDOW
		if (
			speakUnit in (textInfos.UNIT_LINE, textInfos.UNIT_PARAGRAPH)
			and (recent or eventHandler.isPendingEvents("gainFocus"))
		):
			try:
				import braille

				braille.handler.handleCaretMove(api.getFocusObject())
			except Exception:
				pass
			return
		super()._caretScriptPostMovedHelper(speakUnit, gesture, info)


class CalcSheet(NVDAObject):
	"""A Calc sheet: said as its name ("Sheet Budget") when the focus comes to a cell of another sheet."""

	def _get_roleText(self):
		return " "

	def _get_states(self):
		states = super().states
		states.discard(S.EDITABLE)
		states.discard(S.MULTILINE)
		return states


class CalcCell(NVDAObject):
	"""A Calc cell, said coordinate first as NVDA says an Excel cell: "B4, 120"."""

	def _get_name(self):
		return getattr(self, "atspiName", "") or super().name

	def _get_cellCoordsText(self):
		return None

	# The coordinate says the row and column; their numbers would be said again.
	def _get_rowNumber(self):
		raise NotImplementedError

	def _get_columnNumber(self):
		raise NotImplementedError


class ImpressShape(NVDAObject):
	"""A shape or text box on a slide: said as its kind and the text inside it ("Text Frame, Budget
	slide"); Enter edits its text, Escape comes back to it."""

	def _get_name(self):
		return (super().name or "").strip()

	def _get_roleText(self):
		return " "

	def _get_states(self):
		states = super().states
		states.discard(S.EDITABLE)
		return states

	def _get_description(self):
		return _descendantText(self) or None


class AppModule(appModuleHandler.AppModule):
	_formatTime = 0.0
	_formatChanges: list = []

	def chooseNVDAObjectOverlayClasses(self, obj, clsList):
		try:
			role = obj.role
			parentRole = _parentAtspiRole(obj)
			if role in (R.PARAGRAPH, R.HEADING, R.BLOCKQUOTE) and (
				"Text" in getattr(obj, "atspiInterfaces", ())
			):
				clsList.insert(0, WriterParagraph)
			elif any(c.__name__ == "SpreadsheetCell" for c in clsList):
				clsList.insert(0, CalcCell)
			elif role == R.TABLE and parentRole == "document spreadsheet":
				clsList.insert(0, CalcSheet)
			elif parentRole in ("document presentation", "document drawing") and role != R.PARAGRAPH:
				clsList.insert(0, ImpressShape)
		except Exception:
			log.debugWarning("Nova OS soffice: overlay failed", exc_info=True)

	# --- formatting keys say what they changed -------------------------------------------------
	@script(
		gestures=[
			"kb:control+b", "kb:control+i", "kb:control+u", "kb:control+d",
			"kb:control+l", "kb:control+e", "kb:control+r", "kb:control+j",
			"kb:control+shift+p", "kb:control+shift+b",
		],
	)
	def script_formatting(self, gesture):
		self._formatTime = time.time()
		self._formatChanges = []
		gesture.send()

	@script(
		gestures=["kb:control+0", "kb:control+1", "kb:control+2", "kb:control+3", "kb:control+4", "kb:control+5"],
	)
	def script_paragraphStyle(self, gesture):
		# Writer's own keys for the paragraph styles: the style is said, not the bold and size it brings.
		self._formatTime = 0.0
		gesture.send()
		focus = api.getFocusObject()
		if isinstance(focus, WriterParagraph):
			key = gesture.mainKeyName
			ui.message("Body Text" if key == "0" else f"Heading {key}")

	def event_stateChange(self, obj, nextHandler):
		if time.time() - self._formatTime < FORMAT_WINDOW:
			try:
				if obj.role == R.TOGGLEBUTTON and _parentAtspiRole(obj) == "tool bar" and obj.name:
					on = S.CHECKED in obj.states or S.PRESSED in obj.states
					if not self._formatChanges:
						core.callLater(150, self._sayFormatChanges)
					self._formatChanges.append((obj.name, on))
			except Exception:
				log.debugWarning("Nova OS soffice: format change", exc_info=True)
		nextHandler()

	def _sayFormatChanges(self):
		changes, self._formatChanges = self._formatChanges, []
		self._formatTime = 0.0
		seen = {}
		for name, on in changes:
			seen[name] = on
		# Alignment switches one button off and another on: the one that came on is the news.
		said = [f"{name} on" for name, on in seen.items() if on] or [f"{name} off" for name in seen]
		if said:
			ui.message(", ".join(said))

	# --- Calc ----------------------------------------------------------------------------------
	@script(
		description="Calc: reads the formula of the current cell",
		gesture="kb:NVDA+alt+f",
	)
	def script_readFormula(self, gesture):
		focus = api.getFocusObject()
		attrs = getattr(focus, "atspiAttributes", {}) or {}
		formula = attrs.get("Formula") or attrs.get("formula")
		if formula:
			ui.message(f"formula {formula if formula.startswith('=') else '=' + formula}")
		elif getattr(focus, "cellCoordsText", None):
			ui.message("no formula")
		else:
			gesture.send()

	@script(gesture="kb:f2")
	def script_editCell(self, gesture):
		focus = api.getFocusObject()
		coords = getattr(focus, "cellCoordsText", None)
		gesture.send()
		if coords:
			value = focus.value or "blank"
			ui.message(f"editing {coords}, {value}")

	# --- Impress: Page Down and Page Up say the slide they come to ------------------------------
	@script(gestures=["kb:pageDown", "kb:pageUp", "kb:control+home", "kb:control+end"])
	def script_slide(self, gesture):
		gesture.send()
		focus = api.getFocusObject()
		if _atspiRole(focus) in ("document presentation", "document drawing"):
			core.callLater(350, self._saySlide)

	def _saySlide(self):
		focus = api.getFocusObject()
		if _atspiRole(focus) not in ("document presentation", "document drawing"):
			return
		texts = []
		try:
			for child in (focus.children or [])[:12]:
				text = _descendantText(child)
				if text:
					texts.append(text)
		except Exception:
			log.debugWarning("Nova OS soffice: slide text", exc_info=True)
		number = self._slideNumber()
		speech.cancelSpeech()
		ui.message(". ".join(([number] if number else []) + texts) or "empty slide")

	def _slideNumber(self) -> str:
		"""The status bar's "Slide 2 of 5"."""
		try:
			bar = api.getStatusBar()
			for child in (bar.children if bar else []):
				for text in (child.name or "", getattr(child, "value", None) or ""):
					if text.startswith("Slide ") and " of " in text:
						return text
				if "Text" in getattr(child, "atspiInterfaces", ()):
					text = child.makeTextInfo(textInfos.POSITION_ALL).text
					if text.startswith("Slide ") and " of " in text:
						return text
		except Exception:
			log.debugWarning("Nova OS soffice: status bar", exc_info=True)
		return ""
