"""Presentation housekeeping executed on the FreeCAD GUI thread. Never edit a model."""
import json
import re

project = (Path.home() / "Documents" / "AEC").resolve()
pointer = project / "live-cycles" / "current.json"
if pointer.is_file() and App.ActiveDocument is not None:
    cycle = json.loads(pointer.read_text(encoding="utf-8"))["id"]
    root = project / "live-cycles"
    current = root / cycle
    active = App.ActiveDocument
    if active.FileName and Path(active.FileName).resolve().is_relative_to(current):
        for name, document in list(App.listDocuments().items()):
            if name == active.Name or not document.FileName:
                continue
            file = Path(document.FileName).resolve()
            if file.is_relative_to(current) or file.suffix.lower() != ".fcstd":
                continue
            legacy = file.parent == project and re.fullmatch(r"Cliff-House-rev\d+[-\w]*\.FCStd", file.name, re.I)
            owned = file.is_relative_to(root) and re.fullmatch(r"run-[a-f0-9]{12}", file.relative_to(root).parts[0])
            if not (legacy or owned) or not file.is_file():
                continue
            if Gui.getDocument(name).Modified or document.isTouched():
                continue
            App.closeDocument(name)

# Opening a saved document can leave only the Start page in the MDI area:
# the document tree exists but FreeCAD has no 3D viewer for this document.
# Restore the viewer only in that state. Preserve active designs, editing
# modes, camera positions and specialized views the worker deliberately opens.
if App.ActiveDocument is not None and App.ActiveDocument.FileName:
    from PySide import QtWidgets
    active = App.ActiveDocument
    file = Path(active.FileName).resolve()
    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    front = mdi.currentSubWindow() if mdi else None
    start = front and front.widget() and front.widget().inherits("StartGui::StartView")
    if file.suffix.lower() == ".fcstd" and file.is_relative_to(project) and mdi and (front is None or start):
        gui_doc = Gui.getDocument(active.Name)
        views = gui_doc.mdiViewsOfType("Gui::View3DInventor")
        if not views:
            gui_doc.createView("Gui::View3DInventor")
            view = gui_doc.activeView()
            if view:
                view.viewAxonometric()
                view.fitAll()
        else:
            for sub in mdi.subWindowList():
                widget = sub.widget()
                if widget and widget.inherits("Gui::View3DInventor") and active.Label in sub.windowTitle():
                    mdi.setActiveSubWindow(sub)
                    break
