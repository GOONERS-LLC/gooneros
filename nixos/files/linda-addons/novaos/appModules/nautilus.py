# Nova OS add-on for Linda. GNU General Public License version 2 or later.
"""App module for Files (Nautilus), GNOME's file manager.

As with Caja, which Linda covers on MATE, opening a folder renames the window after it and may move
no focus, so the new folder would go unsaid. Its name is spoken as the window is renamed.
"""

import api
import appModuleHandler
import controlTypes
import ui


class AppModule(appModuleHandler.AppModule):
	_lastTitle = ""

	def event_nameChange(self, obj, nextHandler):
		try:
			isWindow = obj == api.getForegroundObject() and obj.role in (controlTypes.Role.FRAME, controlTypes.Role.WINDOW)
		except Exception:
			isWindow = False
		if isWindow and obj.name and obj.name != self._lastTitle:
			self._lastTitle = obj.name
			# Nautilus titles a window "Folder – Files" on some versions; the folder is what matters.
			ui.message(obj.name.split(" – ")[0])
			return
		nextHandler()
