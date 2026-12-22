"""Illustrated connection guides. Screenshots keep their original pixels on disk."""

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from swift_click.core.paths import resource
from swift_click.core.i18n import apply_widgets
from swift_click.ui.controls import KeyboardButton

ASSETS = resource("assets")


def text_label(text, name=None):
    widget = QLabel(text)
    widget.setWordWrap(True)
    if name:
        widget.setObjectName(name)
    return widget


@dataclass(frozen=True)
class Step:
    title: str
    body: str
    image: str
    caption: str
    compact: bool = False
    trim_gap: bool = False


MYWHOOSH_STEPS = (
    Step("Set up MyWhoosh",
         "Open <b>Connectivity</b> in MyWhoosh settings. Enable <b>Direct Connect</b> "
         "for the network connection and <b>Virtual Shifting</b> for gear changes. "
         "<b>Auto Connect</b> is optional and can simplify later sessions.",
         "help/mywhoosh-settings.png", "Compact view · labels and switches are shown closer together.", True),
    Step("Check that LAN is blue",
         "Return to the MyWhoosh pairing screen and check that <b>LAN is blue</b>. "
         "Click <b>Connect</b> on the card to start the Swift Click connection. "
         "If using two devices, connect both to the same local network.",
         "help/mywhoosh-lan.png", "Blue LAN means networking is enabled. The handlebar icon may still be white."),
    Step("Install the connection service",
         "Click the <b>handlebar icon on the far right</b>, which represents OpenBikeControl. "
         "If <b>Dircon Service Unavailable</b> appears, choose <b>YES</b> and complete the installation. "
         "Then <b>close and restart MyWhoosh</b> before connecting again. "
         "Allow Bonjour installation if requested for network discovery. "
         "If there is no prompt, continue to the next step.",
         "help/mywhoosh-service.png", "Choose YES, finish installation, then restart MyWhoosh."),
    Step("Accept the connection",
         "When <b>OpenBikeControl Instance Found</b> appears in MyWhoosh, "
         "click <b>YES</b> to allow the Swift Click connection.",
         "help/mywhoosh-confirm.png", "Compact view · choose YES in MyWhoosh to accept.", trim_gap=True),
    Step("Check the connection and test shifting",
         "The <b>handlebar turns blue</b> in MyWhoosh and Swift Click shows <b>Connected</b>. "
         "On the <b>Buttons</b> page, assign Gear up and Gear down to two gestures. "
         "Start a ride and check that the displayed gear changes.",
         "help/mywhoosh-connected.png", "Blue LAN and a blue handlebar mean MyWhoosh accepted the network connection."),
)

CONTROLLER_STEPS = (
    Step("Wake the controller",
         "Enable Bluetooth on your PC and press a button on the <b>right Zwift Click V2</b>, "
         "on a <b>Zwift Click V1</b>, or on the <b>left pod of a Click V2 pair</b>. Close Zwift and any "
         "other app that may already be connected to it. The left pod also needs Zwift's daily unlock: "
         "open Zwift once, connect the Click, press a button, then close Zwift before connecting here.",
         "click-right.png", "Pressing a button wakes the controller. A left pod needs a daily unlock in Zwift."),
    Step("Unlock the left pod in Zwift (pair only)",
         "Swift Click disconnects the Click while you do this, so Zwift can connect to it. "
         "<ol><li>Open the <b>Zwift</b> app (desktop or mobile — not Zwift Companion).</li>"
         "<li>Log in — a paid subscription is not required.</li>"
         "<li>Go to the device connection screen.</li>"
         "<li>Connect your trainer, then connect your Zwift Click V2.</li>"
         "<li>Keep the Click V2 connected for ~10–30 seconds — confirm by clicking a button on the device.</li>"
         "<li>Close Zwift completely.</li>"
         "<li>Reconnect in Swift Click and connect the Click V2 normally.</li></ol>"
         "The <b>Unlock left pod in Zwift</b> button on the Controller card walks you through this "
         "and records the time; the unlock typically lasts about a day.",
         "click-right.png", "A left pod needs Zwift's daily unlock before Swift Click can use it."),
    Step("Connect and check button input",
         "Click <b>Connect</b> on the card and wait for <b>Connected</b>. Press a button: "
         "the Button input indicator confirms reception even if no action is assigned yet.",
         "click-right.png", "The battery level appears when the controller reports it."),
    Step("Assign actions",
         "Open <b>Buttons</b> to enable Simple, Double, Long or Continuous hold and assign actions. "
         "To control your riding app, connect it on the <b>Riding app</b> page as well. "
         "Save click targets under <b>Mouse positions</b>. Create sequences under <b>Routines</b>.",
         "click-right.png", "Connection settings and button assignments have separate pages."),
)


class GuideImage(QWidget):
    """Fit a source screenshot; optionally omit only its empty middle strip."""

    def __init__(self, parent=None, *, expandable=True):
        super().__init__(parent)
        self.source = QPixmap()
        self.image_path = None
        self.compact = False
        self.trim_gap = False
        self.expandable = expandable
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        if expandable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setToolTip("Click to enlarge image")

    def set_step(self, step):
        if self.image_path != step.image:
            self.source = QPixmap(str(ASSETS / step.image))
            self.image_path = step.image
        self.compact = step.compact
        self.trim_gap = step.trim_gap
        self.setAccessibleName(step.caption + (" · Enlarge" if self.expandable else ""))
        self.update()

    def source_regions(self):
        if self.trim_gap and self.source.height() >= 500:
            return [QRectF(0, 0, self.source.width(), 220),
                    QRectF(0, 460, self.source.width(), self.source.height() - 460)]
        if self.compact and self.source.width() >= 1800:
            # Keep all three labels on the left and all switches on the right.
            return [QRectF(0, 0, 650, self.source.height()),
                    QRectF(1530, 0, self.source.width() - 1530, self.source.height())]
        return [QRectF(self.source.rect())]

    def sizeHint(self):
        return QSize(600, 130)

    def paintEvent(self, event):
        if self.source.isNull():
            return
        regions = self.source_regions()
        width = max(r.width() for r in regions) if self.trim_gap else sum(r.width() for r in regions)
        height = sum(r.height() for r in regions) if self.trim_gap else self.source.height()
        scale = min(self.width() / width, self.height() / height)
        x, y = (self.width() - width * scale) / 2, (self.height() - height * scale) / 2
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for region in regions:
            target = QRectF(x, y, region.width() * scale, region.height() * scale)
            painter.drawPixmap(target, self.source, region)
            if self.trim_gap:
                y += target.height()
            else:
                x += target.width()

    def enlarge(self):
        if not self.expandable or self.source.isNull():
            return
        dialog = QDialog(self.window())
        dialog.setWindowTitle("Guide image")
        dialog.resize(1040, 540)
        dialog.setMinimumSize(600, 350)
        layout = QVBoxLayout(dialog)
        image = GuideImage(expandable=False)
        image.source = self.source
        image.compact = self.compact
        image.trim_gap = self.trim_gap
        layout.addWidget(image, 1)
        layout.addWidget(text_label(self.accessibleName().removesuffix(" · Enlarge"), "muted"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Close")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        apply_widgets(dialog)
        dialog.exec()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.enlarge()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.enlarge()
        else:
            super().keyPressEvent(event)


class StepGuide(QWidget):
    """A guide in steps, each with its screenshot; shown in the guide panel beside the page."""

    finished = Signal()

    def __init__(self, steps):
        super().__init__()
        self.steps = steps
        self.index = 0
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        self.counter = text_label("", "eyebrow")
        self.title = text_label("")
        self.title.setStyleSheet("font-size:17px;font-weight:600")
        self.description = text_label("")
        self.description.setTextFormat(Qt.TextFormat.RichText)
        self.image = GuideImage()
        self.image.setMinimumHeight(120)
        self.image.setMaximumHeight(200)
        self.caption = text_label("", "muted")
        self.caption.setStyleSheet("font-size:12px")
        for item in (self.counter, self.title, self.image, self.caption, self.description):
            body.addWidget(item)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.previous = KeyboardButton("Previous")
        self.previous.clicked.connect(lambda: self.go(self.index - 1))
        self.next = KeyboardButton()
        self.next.setObjectName("primary")
        self.next.clicked.connect(self.advance)
        controls.addWidget(self.previous)
        controls.addStretch()
        controls.addWidget(self.next)
        body.addSpacing(4)
        body.addLayout(controls)
        self.go(0)

    def go(self, index):
        self.index = max(0, min(index, len(self.steps) - 1))
        step = self.steps[self.index]
        self.counter.setText(f"Step {self.index + 1} of {len(self.steps)}")
        self.title.setText(step.title)
        self.description.setText(step.body)
        self.image.set_step(step)
        self.caption.setText(step.caption)
        self.previous.setEnabled(self.index > 0)
        self.next.setText("Close guide" if self.index == len(self.steps) - 1 else "Next")
        apply_widgets(self)

    def advance(self):
        if self.index < len(self.steps) - 1:
            self.go(self.index + 1)
        else:
            self.finished.emit()
