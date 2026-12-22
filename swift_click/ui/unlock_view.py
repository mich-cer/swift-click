"""Manual Zwift unlock for the Click V2 left pod.

Swift Click disconnects while the dialog is open so Zwift can connect to the
pods; Done records the unlock time (see Controller.mark_unlocked) and
reconnects if Swift Click was connected before.
"""
import time

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout

from swift_click.core.i18n import apply_widgets, tr
from swift_click.ui.controls import KeyboardButton

INTRO = ("Swift Click disconnects the Click while this guide is open, so Zwift can connect to it. "
         "The left pod only streams while Zwift's unlock is valid; briefly using Zwift itself refreshes it.")
STEPS = ("<ol>"
         "<li>Open the <b>Zwift</b> app (desktop or mobile — not Zwift Companion).</li>"
         "<li>Log in — a paid subscription is not required.</li>"
         "<li>Go to the device connection screen.</li>"
         "<li>Connect your trainer, then connect your Zwift Click V2.</li>"
         "<li>Keep the Click V2 connected for ~10–30 seconds — confirm by clicking a button on the device.</li>"
         "<li>Close Zwift completely.</li>"
         "<li>Click <b>Done</b> below — Swift Click records the unlock time and reconnects.</li>"
         "</ol>")


def unlock_time(timestamp):
    return time.strftime("%d %b %H:%M", time.localtime(timestamp))


class UnlockDialog(QDialog):
    def __init__(self, parent=None, info=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Unlock the left pod in Zwift"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)
        title = QLabel("Unlock the left pod in Zwift")
        title.setStyleSheet("font-size:16px;font-weight:600")
        layout.addWidget(title)
        intro = QLabel(INTRO)
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        layout.addWidget(intro)
        steps = QLabel(STEPS)
        steps.setWordWrap(True)
        layout.addWidget(steps)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.status.setProperty("i18nUserText", True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.cancel_button = KeyboardButton("Cancel")
        self.done_button = KeyboardButton("Done")
        self.done_button.setObjectName("primary")
        buttons.addWidget(self.cancel_button)
        buttons.addStretch()
        buttons.addWidget(self.done_button)
        layout.addLayout(buttons)
        apply_widgets(self)
        self.render_info(info)

    def render_info(self, info):
        if info is None:
            self.status.setText("")
        elif info["valid"]:
            self.status.setText(tr("Last unlocked in Zwift: {at} · typically valid until {until}").format(
                at=unlock_time(info["at"]), until=unlock_time(info["expires"])))
        else:
            self.status.setText(tr("Zwift unlock recorded {at} has likely expired — unlock again").format(
                at=unlock_time(info["at"])))

    def set_disconnecting(self):
        self.done_button.setEnabled(False)
        self.status.setText(tr("Disconnecting Swift Click so Zwift can connect…"))

    def set_disconnected(self):
        self.done_button.setEnabled(True)
        self.status.setText(tr("Swift Click is disconnected — follow the steps, then click Done."))


def open_unlock_dialog(window):
    """Show the unlock guide, disconnecting the Click first if it was connected."""
    existing = getattr(window, "unlock_dialog", None)
    if existing is not None and existing.isVisible():
        existing.activateWindow()
        return existing
    controller = window.controller
    was_running = bool(controller.task and not controller.task.done())
    dialog = UnlockDialog(window, controller.unlock_info())
    window.unlock_dialog = dialog
    state = {"cancelled": False, "disconnected": not was_running}
    dialog.finished.connect(lambda *_: setattr(window, "unlock_dialog", None))

    def reconnect():
        try:
            controller.start()
        except Exception as exc:
            window.show_error(str(exc))
            return
        window.refresh()

    def done():
        if was_running and not state["disconnected"]:
            return
        controller.mark_unlocked()
        dialog.accept()
        if was_running:
            reconnect()

    def cancel():
        state["cancelled"] = True
        dialog.reject()

    async def disconnect():
        dialog.set_disconnecting()
        try:
            await controller.stop_click()
        finally:
            state["disconnected"] = True
            if state["cancelled"]:
                if was_running:
                    reconnect()
            elif dialog.isVisible():
                dialog.set_disconnected()
            window.refresh()

    dialog.done_button.clicked.connect(done)
    dialog.cancel_button.clicked.connect(cancel)
    if was_running:
        dialog.done_button.setEnabled(False)
    dialog.show()
    if was_running:
        window.launch(disconnect())
    else:
        dialog.set_disconnected()
    window.refresh()
    return dialog
