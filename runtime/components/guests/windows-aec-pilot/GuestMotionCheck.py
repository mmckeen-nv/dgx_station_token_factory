"""Transient native-pixel motion and click target inside the existing FreeCAD GUI."""
import time
from PySide import QtCore, QtGui, QtWidgets

class MotionCheck(QtWidgets.QWidget):
    def __init__(self):
        super().__init__(None, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint |
                         QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        self.started = time.monotonic()
        self.clicked = False
        self.patch = QtCore.QRect(335, 12, 68, 40)
        self.resize(416, 64)
        self.move(16, 80)
        self.setAttribute(QtCore.Qt.WA_OpaquePaintEvent)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def finish(self):
        self.timer.stop()
        self.hide()
        if getattr(App, "_aec_motion_check", None) is self:
            del App._aec_motion_check
        self.deleteLater()

    def tick(self):
        if time.monotonic() - self.started >= 10:
            self.finish()
        else:
            self.raise_()
            self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(0, 0, 0))
        p.setPen(QtGui.QColor(255, 255, 255))
        p.setFont(QtGui.QFont("Consolas", 18))
        p.drawText(7, 31, str(time.time_ns() // 1_000_000))
        x = int((time.monotonic() - self.started) * 300) % 290
        p.fillRect(QtCore.QRect(x, 42, 25, 15), QtGui.QColor(0, 191, 255))
        color = QtGui.QColor(0, 255, 0) if self.clicked else QtGui.QColor(255, 0, 255)
        p.fillRect(self.patch, color)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self.patch.contains(event.pos()):
            self.clicked = not self.clicked
            self.repaint()
        event.accept()

prior = getattr(App, "_aec_motion_check", None)
if prior is not None:
    try:
        prior.timer.stop()
        prior.hide()
        prior.deleteLater()
    except RuntimeError:
        pass
test = MotionCheck()
App._aec_motion_check = test
test.show()
test.raise_()
print("Motion overlay at", test.mapToGlobal(QtCore.QPoint(0, 0)))
