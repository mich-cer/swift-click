"""Swift Click desktop UI. Qt and BLE share a single asyncio event loop."""

import asyncio
import copy
import logging
import platform
import sys
import threading
import time
from argparse import Namespace
from logging.handlers import RotatingFileHandler

import ifaddr
from PySide6.QtCore import QLockFile, QSettings, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QMenu,
    QProgressBar,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qasync import QEventLoop

from swift_click.core.paths import config_dir, log_dir, resource, version
from swift_click.ble.controller import Controller
from swift_click.obc.server import DEFAULT_PORTS, Shifter, local_ip
from swift_click.obc.server import main as run_server

VERSION = version()
from swift_click.ui.desktop import STYLE, build_ui, refresh_ui
from swift_click.core.i18n import apply_widgets, language, set_language, tr
from swift_click.core.settings import role_ref
from swift_click.ui.controls import confirm_dialog, open_message, show_message

# Longest wait for the controller and the network link to close before quitting anyway.
# The installer waits 35 s for the window to close.
SHUTDOWN_TIMEOUT = 30


def install_crash_logging():
    """Record unhandled errors in the log: the installed app has no console."""
    log = logging.getLogger("swift_click")

    def record(kind, value, trace):
        if issubclass(kind, KeyboardInterrupt):
            return
        log.critical("Unhandled error", exc_info=(kind, value, trace))

    sys.excepthook = record
    threading.excepthook = lambda args: record(args.exc_type, args.exc_value, args.exc_traceback)


def app_icon():
    return QIcon(str(resource("assets", "app.ico")))


class MainWindow(QMainWindow):
    def __init__(self, *, auto_start=False):
        super().__init__()
        self.app_version = VERSION
        self.setWindowTitle(f"Swift Click {VERSION}")
        self.setWindowIcon(app_icon())
        self.resize(1040, 740)
        self.setMinimumSize(760, 620)
        self.service_task = None
        self.jobs = set()
        self.stopping = False
        self.closing = False
        self.shutdown_complete = False
        self.is_ready = False
        self.link_requested = False
        self.recovering_link = False
        self.bound_ip = None
        self.link_failures = 0
        self.link_retry_at = 0.
        self.refreshed_token = None
        self.refreshed_at = 0.
        self.last_link_poll = time.time()
        self.connecting_ble = False
        self.opening_game = False
        self.ready_event = asyncio.Event()
        self.shifter = Shifter()
        self.controller = Controller(self.shifter)
        from swift_click.system.screen_capture import CaptureService
        from swift_click.ui.capture_badge import CaptureBadge
        self.capture = CaptureService(self.controller.windows, CaptureBadge(), on_change=self.capture_changed)
        self.controller.capture = self.capture
        self.messages = []
        self.log_snapshot = None
        self.preferences = QSettings(str(config_dir() / "interface.ini"), QSettings.Format.IniFormat)
        saved_language = self.preferences.value("ui/language", "en")
        set_language(saved_language if saved_language in ("en", "fr") else "en")
        from swift_click.ui.theme import apply_theme
        self.appearance = apply_theme(self.preferences.value("ui/appearance", "light"))
        build_ui(self)
        QApplication.instance().styleHints().colorSchemeChanged.connect(self.system_appearance_changed)
        self.load_networks()
        from swift_click.ui.profiles_view import ensure_profiles
        ensure_profiles(self)
        self.load_bindings()
        for select in self.bindings.values():
            select.changed.connect(self.save_bindings)
        self.statusBar().hide()
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip("Swift Click")
            menu = QMenu(self)
            menu.addAction(tr("Show"), self.showNormal)
            menu.addAction(tr("Quit"), self.close)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: (
                    self.showNormal()
                    if reason == QSystemTrayIcon.ActivationReason.DoubleClick
                    else None
                )
            )
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)
        self.link_timer = QTimer(self)
        self.link_timer.timeout.connect(self.poll_link)
        self.link_timer.start(5000)
        from swift_click.ui.updates import start_update_checks
        start_update_checks(self)
        self.refresh()
        if auto_start:
            QTimer.singleShot(0, lambda: self.launch(self.start_link()))
        elif self.controller.config.get("auto_connect"):
            QTimer.singleShot(0, lambda: self.connect_devices(saved_only=True))

    def capture_changed(self):
        """Recording started or stopped: red dot on the tray icon, Stop button in the header."""
        if getattr(self, "tray", None):
            recording = self.capture.recording_since is not None
            from swift_click.ui.icons import recording_icon
            self.tray.setIcon(recording_icon(self.windowIcon()) if recording else self.windowIcon())
            self.tray.setToolTip("Swift Click · " + tr("Recording") if recording else "Swift Click")
        if hasattr(self, "recording_button"):
            self.refresh()

    async def toggle_recording(self):
        self.message(await self.capture.run("capture_record", self.controller.config))

    def system_appearance_changed(self, scheme):
        if self.appearance == "system" and not self.closing:
            from swift_click.ui.theme import apply_theme
            apply_theme("system")
            self.refresh()

    def change_appearance(self, mode):
        from swift_click.ui.theme import apply_theme
        self.appearance = apply_theme(mode)
        self.preferences.setValue("ui/appearance", self.appearance)
        self.preferences.sync()
        for code, button in self.appearance_buttons.items():
            button.setChecked(code == self.appearance)
        self.refresh()

    def load_networks(self):
        preferred = local_ip()
        self.network.clear()
        seen = set()
        for adapter in ifaddr.get_adapters():
            for ip in adapter.ips:
                if (
                    isinstance(ip.ip, str)
                    and not ip.ip.startswith(("127.", "169.254."))
                    and ip.ip not in seen
                ):
                    self.network.addItem(f"{adapter.nice_name} · {ip.ip}", ip.ip)
                    seen.add(ip.ip)
        if not seen:
            self.network.addItem(
                "No local network. Connect to Wi-Fi or Ethernet", None
            )
        index = self.network.findData(preferred)
        if index >= 0:
            self.network.setCurrentIndex(index)

    def message(self, text):
        self.messages = (self.messages + [text])[-30:]
        logging.getLogger("swift_click.ui").info(text)
        self.refresh()

    def choose_destination(self):
        from PySide6.QtWidgets import QInputDialog
        service = self.controller.windows
        if not service.pending_choice:
            return
        _, _, choices = service.pending_choice
        labels = [f"{i+1}. {label}" for i, (_, _, label) in enumerate(choices)]
        chosen, ok = QInputDialog.getItem(self, tr("Choose destination"), tr("Choose the application or tab to use for this session"), labels, 0, False)
        if ok:
            try:
                service.choose_pending(labels.index(chosen), self.controller.config)
                self.controller.last_command = "Destination selected. Try the action again."
                self.controller.last_command_error = False
            except (OSError, RuntimeError) as exc:
                self.show_error(str(exc))
        self.refresh()

    def show_error(self, text):
        self.message(text)
        # Often reached from an asyncio task (launch): never block the event loop there.
        open_message(self, "Swift Click", text, warning=True)

    def launch(self, operation):
        async def guarded():
            try:
                await operation
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.getLogger("swift_click.ui").exception("Operation failed")
                self.show_error(str(exc))

        task = asyncio.create_task(guarded())
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return task

    def load_bindings(self):
        config = self.controller.config
        for (key, kind), select in self.bindings.items():
            action = config["buttons"][key][kind]
            select.set_action(action)
        self.editor.refresh_enabled()

    def save_bindings(self):
        try:
            config = copy.deepcopy(self.controller.config)
            for (key, kind), select in self.bindings.items():
                config["buttons"][key][kind] = select.action
            self.controller.save(config)
            return True
        except Exception as exc:
            self.show_error(str(exc))
            return False

    def choose_preferred_model(self, preferred):
        config = dict(self.controller.config, preferred_model=preferred)
        if preferred != "auto":
            if config["model"] != preferred:
                # The saved controller is another model: search again. A pair
                # keeps its right pod's address when narrowing to the right pod.
                if preferred == "click_v2_pair":
                    config["address"] = config["left_address"] = ""
                elif config["model"] == "click_v2_pair":
                    config["left_address"] = ""
                else:
                    config["address"] = ""
            config["model"] = preferred
        try:
            self.controller.save(config)
        except Exception as exc:
            self.show_error(str(exc))
            blocked = self.model_choice.blockSignals(True)
            self.model_choice.setCurrentIndex(max(0, self.model_choice.findData(
                self.controller.config.get("preferred_model", "auto"))))
            self.model_choice.blockSignals(blocked)
        self.refresh()

    def forget_controller(self):
        try:
            self.controller.forget()
        except Exception as exc:
            self.show_error(str(exc))
        self.refresh()

    def choose_maintenance(self, checked):
        if checked:
            checked = confirm_dialog(self, "Keep awake",
                "Right Click V2, firmware 1.2.0.\n\n"
                "This mode uses the firmware-update mechanism and can erase the secondary firmware slot.\n\n"
                "It opens a new session every three minutes; if one cannot be opened, preventive reconnection takes over.\n\n"
                "Long-term wear is unknown. Enable this mode?",accept="Enable")
        try:
            self.controller.set_maintenance(checked)
        except OSError as error:
            self.show_error(str(error))
        self.maintenance.setChecked(self.controller.maintenance_allowed)

    def show_page(self, index):
        from swift_click.ui.desktop import show_page
        show_page(self, index)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Under 900 px the rail folds to icons, which leaves the Buttons editor its room.
        if hasattr(self, "rail") and self.rail.fit(event.size().width()):
            self.refresh()

    def toggle_session(self):
        """One button for the whole session: start every link in use, or stop them all."""
        if self.session_active():
            self.stop_session()
        else:
            self.start_session()

    def session_active(self):
        controller = self.controller
        return bool(self.service_task and not self.service_task.done()
                    or controller.task and not controller.task.done() or controller.connected
                    or controller.di2.running or controller.di2.connected)

    def stop_session(self):
        self.launch(self.stop_link())
        controller = self.controller
        if controller.task and not controller.task.done() or controller.connected:
            self.launch(controller.stop_click())
        if controller.di2.running or controller.di2.connected:
            self.launch(controller.di2.stop())

    def start_session(self):
        if not self.service_task or self.service_task.done():
            self.launch(self.start_link())
        self.connect_devices()

    def connect_devices(self, saved_only=False):
        """Connect the controllers in use (Click, Di2 or both); at start-up only those already saved."""
        from swift_click.core.settings import uses_click, uses_di2
        config = self.controller.config
        if (uses_click(config) and not self.connecting_ble and not self.controller.status()["running"]
                and (config["address"] or not saved_only)):
            self.launch(self.connect_ble())
        if (uses_di2(config) and not getattr(self, "connecting_di2", False) and not self.controller.di2.running
                and (config["di2"]["address"] or not saved_only)):
            from swift_click.ui.devices_view import connect_di2
            self.launch(connect_di2(self))

    async def open_riding_app(self):
        """Show the riding app chosen on the Riding app page (MyWhoosh or TPV), or start it."""
        from swift_click.core import riding_app
        if self.opening_game:
            return
        self.opening_game = True
        self.refresh()
        try:
            windows = await asyncio.to_thread(self.controller.windows.native.list)
            candidates = [win for win in windows if riding_app.is_app_path(win.path)]
            game = role_ref(self.controller.config, "mywhoosh")
            if len(candidates) > 1 and self.controller.windows.saved_identity(game, self.controller.config):
                try:
                    selected = await asyncio.to_thread(self.controller.windows.target, game, self.controller.config)
                    candidates = [win for win in candidates if win.handle == selected.handle] or candidates
                except RuntimeError:
                    pass
            if len(candidates) == 1:
                # The riding app's window keeps its historical role name, "mywhoosh".
                config = copy.deepcopy(self.controller.config)
                config["windows"]["mywhoosh"] = candidates[0].identity()
                config["routines"]["open-mywhoosh"] = {"steps":[{"action":"activate","window_id":"mywhoosh"}],"return":False}
                await self.controller.windows.run({"action":"routine","routine_id":"open-mywhoosh"},config)
            elif len(candidates) > 1:
                raise RuntimeError("Several {app} windows are open. Select the target on the Windows page.".format(
                    app=riding_app.name()))
            else:
                from swift_click.system.app_launcher import launch
                await asyncio.to_thread(launch)
        finally:
            self.opening_game = False
            self.refresh()

    def restore_assignments(self):
        from swift_click.core import profiles, riding_app
        config = copy.deepcopy(self.controller.config)
        # Reset only the controller shown on the Buttons page, to the riding app's defaults.
        start = profiles.defaults(riding_app.current(), self.controller.config.get("model"))
        for key in self.editor.device_keys():
            config["buttons"][key] = start["buttons"][key]
            config["enabled"][key] = start["enabled"][key]
        try:
            self.controller.save(config)
        except (OSError, ValueError) as error:
            self.show_error(str(error))
            return
        self.load_bindings()

    async def start_link(self):
        self.link_requested = True
        if self.service_task and not self.service_task.done():
            return
        ip = self.network.currentData()
        if not ip:
            self.load_networks()
            raise ValueError(
                "Connect this computer to a local network, then start the connection."
            )
        self.ready_event.clear()
        self.game_status.setText("Connecting…")
        self.start_button.setEnabled(False)

        from swift_click.ui.app_link import READY_MESSAGES, current_service
        service = current_service(self.preferences)
        default_port = DEFAULT_PORTS[service]
        # The loopback status panel is a development aid, off unless asked for.
        args = Namespace(ip=ip, port=default_port, service=service,
                         web_port=8765 if "--panel" in sys.argv else None)

        def ready(shifter, controller):
            self.shifter, self.controller = shifter, controller
            self.is_ready = True
            self.link_failures = 0
            self.ready_event.set()
            self.load_bindings()
            if args.port != default_port:
                self.message(
                    f"Port {default_port} is busy, so Swift Click uses port {args.port}. If the app cannot find "
                    f"Swift Click, close the program using port {default_port} and reconnect."
                    )
            self.message(READY_MESSAGES[service])
            if controller.config.get("auto_connect"):
                from swift_click.core.settings import uses_click, uses_di2
                config = controller.config
                if (uses_click(config) and config["address"] and not self.connecting_ble
                        and not controller.shutdown_lock.locked()):
                    controller.start()
                if (uses_di2(config) and config["di2"]["address"] and not controller.di2.running
                        and not controller.di2.shutdown_lock.locked()):
                    controller.di2.start()

        self.bound_ip = ip
        self.service_task = asyncio.create_task(
            run_server(args, ready, shifter=self.shifter, controller=self.controller)
        )
        self.service_task.add_done_callback(self.service_finished)

    def service_finished(self, task):
        self.is_ready = False
        if not task.cancelled():
            error = task.exception()
            if error:
                # Retry less and less often: 5 s, 10 s, 20 s… up to one minute.
                self.link_failures += 1
                self.link_retry_at = time.monotonic() + min(60, 5 * 2 ** (self.link_failures - 1))
                self.message("The connection could not start: " + (str(error) or type(error).__name__))
        self.refresh()

    async def stop_link(self, *, keep_requested=False):
        if not keep_requested:
            self.link_requested = False
        if self.stopping:
            return
        self.stopping = True
        try:
            was_running = bool(self.service_task and not self.service_task.done())
            if self.service_task:
                self.service_task.cancel()
                await asyncio.gather(self.service_task, return_exceptions=True)
                self.service_task = None
            self.is_ready = False
            if was_running or not keep_requested:
                self.message("Connection stopped")
        finally:
            self.stopping = False
            self.refresh()

    def poll_link(self):
        now = time.time()
        resumed = now - self.last_link_poll > 20
        self.last_link_poll = now
        if self.closing or not self.link_requested or self.recovering_link or self.stopping:
            return
        addresses = {ip.ip for adapter in ifaddr.get_adapters() for ip in adapter.ips if isinstance(ip.ip,str)}
        running = self.service_task and not self.service_task.done()
        if resumed or not running or self.bound_ip not in addresses:
            if not running and not resumed and time.monotonic() < self.link_retry_at:
                return  # The last start failed: wait before trying again.
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return
            self.launch(self.recover_link())

    async def recover_link(self):
        if self.recovering_link or self.closing:
            return
        self.recovering_link = True
        try:
            self.message("Restoring the app link…")
            await self.stop_link(keep_requested=True)
            self.shifter.reset()
            self.load_networks()
            if self.network.currentData():
                await self.start_link()
            else:
                self.message("Waiting for the local network")
        finally:
            self.recovering_link = False
            self.refresh()

    async def connect_ble(self):
        if self.connecting_ble:
            return
        self.connecting_ble = True
        self.refresh()
        try:
            # Unreadable settings stay flagged until the person saves on purpose:
            # connecting must not silently write the defaults over them.
            if self.controller.config_error is None and not self.save_bindings():
                return
            if not self.controller.config["address"] and not self.controller.config.get("left_address"):
                results = await self.controller.scan()
                if not results:
                    from swift_click.ble.controller import LEFT_POD_MESSAGE
                    if self.controller.left_pod_seen:
                        raise ValueError(LEFT_POD_MESSAGE)
                    raise ValueError(
                        "Controller not found. Press a button to wake it, then try again."
                    )
                if len(results) > 1:
                    raise ValueError(
                        "Multiple controllers found. Turn off the other controllers and try again."
                    )
                config = dict(self.controller.config, address=results[0]["address"],
                              left_address=results[0].get("left_address", ""), model=results[0]["model"])
                self.controller.save(config)
            self.controller.start()
            self.refresh()
        finally:
            self.connecting_ble = False
            self.refresh()

    def refresh_token(self):
        """Live state shown by the interface; a change refreshes it without delay."""
        controller = self.controller
        return (tuple(sorted(controller.router.lit())), controller.state, controller.connected, controller.battery,
                controller.events[0] if controller.events else None, controller.last_command,
                controller.oad_status, controller.windows.result, controller.windows.pending_choice is not None,
                self.capture.recording_since is not None, self.capture.replay_status,
                len(self.shifter.clients), tuple((i["id"], tuple(i["buttons"])) for i in self.shifter.app_info.values()),
                self.is_ready, self.link_failures,
                bool(self.service_task and not self.service_task.done()),
                bool(controller.task and not controller.task.done()), controller.shutdown_lock.locked(),
                tuple(sorted(controller.di2_router.lit())), controller.di2.state, controller.di2.connected,
                controller.di2.battery, controller.di2.running, getattr(self, "connecting_di2", False))

    def tick(self):
        """Timer refresh: at once when live state changed, otherwise once a second."""
        if not self.closing:
            controller = self.controller
            self.capture.maintain(controller.config, bool(controller.task and not controller.task.done()))
        if self.isMinimized():
            return
        if self.refresh_token() != self.refreshed_token or time.monotonic() - self.refreshed_at >= 1:
            self.refresh()

    def refresh(self):
        self.refreshed_token, self.refreshed_at = self.refresh_token(), time.monotonic()
        refresh_ui(self)
        apply_widgets(self)

    def change_language(self, code):
        if self.closing or code == language():
            return
        set_language(code)
        blocked = self.language_select.blockSignals(True)
        self.language_select.setCurrentIndex(self.language_select.findData(code))
        self.language_select.blockSignals(blocked)
        self.preferences.setValue("ui/language", code)
        self.preferences.sync()
        self.log_snapshot = None
        self.mouse_page.refresh_language()
        for index, text in enumerate(("Network (OpenBikeControl)", "Keyboard (A / D)")):
            self.route_via.setItemText(index, tr(text))
        self.load_bindings()
        self.refresh()
        if self.tray:
            actions = self.tray.contextMenu().actions()
            actions[0].setText(tr("Show"))
            actions[1].setText(tr("Quit"))

    def closeEvent(self, event):
        if self.shutdown_complete:
            event.accept()
            return
        if self.closing:
            event.ignore()
            return
        event.ignore()
        self.closing = True
        self.timer.stop()
        self.controller.router.reset()
        pending = self.controller.oad_pending
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(80, 40, 80, 40)
        layout.addStretch()
        title = QLabel(tr("Closing Swift Click"))
        title.setObjectName("title")
        layout.addWidget(title)
        detail = QLabel(
            tr("Exiting controller keep-awake mode…" if pending else
               "Saving the recording…" if self.capture.recording_since is not None else "Disconnecting…")
        )
        layout.addWidget(detail)
        progress = QProgressBar()
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        layout.addWidget(progress)
        layout.addStretch()
        self.pages.addWidget(page)
        self.pages.setCurrentWidget(page)
        self.rail.setEnabled(False)

        async def shutdown():
            # Whatever happens while disconnecting, the application must still quit.
            try:
                async with asyncio.timeout(SHUTDOWN_TIMEOUT):
                    other_jobs = [
                        task for task in self.jobs if task is not asyncio.current_task()
                    ]
                    for task in other_jobs:
                        task.cancel()
                    await asyncio.gather(*other_jobs, return_exceptions=True)
                    try:
                        # First: an open recording becomes a complete, playable file.
                        await self.capture.shutdown()
                    except Exception:
                        logging.getLogger("swift_click.ui").exception("Capture did not stop cleanly")
                    await self.controller.stop()
                    await self.stop_link()
                progress.setRange(0, 1)
                progress.setValue(1)
                if pending:
                    detail.setText(
                        tr("Exit not confirmed · controller response unavailable")
                        if self.controller.oad_pending
                        else tr(self.controller.last_exit_result)
                    )
                    await asyncio.sleep(3 if self.controller.oad_pending else 1.5)
            except Exception:
                logging.getLogger("swift_click.ui").exception("Shutdown did not finish cleanly")
            finally:
                if self.tray:
                    self.tray.hide()
                self.shutdown_complete = True
                QApplication.instance().quit()

        self.launch(shutdown())


def run():
    from swift_click.system.mouse_controls import configure_dpi
    configure_dpi()
    if sys.platform == "win32":
        from bleak.backends.winrt.util import allow_sta

        allow_sta()
    log = RotatingFileHandler(
        log_dir() / "swift-click.log",
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    log.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logging.basicConfig(level=logging.INFO, handlers=[log], force=True)
    install_crash_logging()
    logging.getLogger("swift_click").info("Swift Click %s starting; %s", VERSION, ("Windows %s" % (sys.getwindowsversion(),)) if sys.platform == "win32" else ("macOS %s" % platform.mac_ver()[0] if sys.platform == "darwin" else sys.platform))
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qt = QApplication(sys.argv)
    qt.setApplicationName("Swift Click")
    qt.setApplicationVersion(VERSION)
    qt.setOrganizationName("SwiftClick")
    qt.setStyle("Fusion")
    qt.setStyleSheet(STYLE)
    instance_lock = QLockFile(str(config_dir() / "desktop.lock"))
    if not instance_lock.tryLock(100):
        show_message(
            None,
            "Swift Click",
            "Swift Click is already open. Find its window or its icon in the system tray.",
        )
        return
    preferences = QSettings(str(config_dir() / "interface.ini"), QSettings.Format.IniFormat)
    # Only a true first launch asks: an upgrade already has controller.json and
    # keeps English unless the language was changed before.
    if not preferences.contains("ui/language") and not (config_dir() / "controller.json").exists():
        from swift_click.ui.language_picker import ask_first_language
        chosen = ask_first_language()
        if chosen:
            preferences.setValue("ui/language", chosen)
            preferences.sync()
        # Then which app the rider uses, which sets the announced network service.
        from swift_click.core import riding_app
        from swift_click.ui.app_link import ask_first_app, save_app
        set_language(chosen or "en")
        save_app(preferences, ask_first_app() or riding_app.MYWHOOSH)
        preferences.sync()
    del preferences
    loop = QEventLoop(qt)
    asyncio.set_event_loop(loop)
    restart_links = "--connect" in sys.argv
    window = MainWindow(auto_start=restart_links)
    if restart_links and not window.controller.config.get("auto_connect"):
        QTimer.singleShot(0, window.connect_devices)
    if "--mouse" in sys.argv:
        from swift_click.ui.desktop import PAGE_MOUSE, show_page
        show_page(window, PAGE_MOUSE)
    window.show()
    if sys.platform == "darwin":
        from swift_click.system import mac_native
        # Keys, clicks and window switching need Accessibility; macOS shows its own prompt once.
        QTimer.singleShot(800, lambda: mac_native.accessibility_trusted(prompt=True))
    with loop:
        loop.run_forever()


if __name__ == "__main__":
    run()
