"""Headless layout and persistence checks; no Bluetooth hardware needed."""
import asyncio
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from swift_click.app import STYLE, MainWindow
from swift_click.ble.controller import ASSIGNABLE, Controller
from swift_click.ui.desktop import (
    ACTION_GROUPS,
    PAGE_BUTTONS,
    PAGE_CONTROLLER,
    PAGE_HELP,
    PAGE_MOUSE,
    PAGE_RIDING_APP,
    PAGE_ROUTINES,
    PAGE_SETTINGS,
    PAGE_WINDOWS,
    show_page,
)
from swift_click.obc.server import Shifter
from tests.test_positions import point


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.qt.setStyleSheet(STYLE)
        for filename in ("segoeui.ttf", "segoeuib.ttf"):
            path = Path("C:/Windows/Fonts") / filename
            if path.exists():
                QFontDatabase.addApplicationFont(str(path))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_patch = patch.dict(os.environ, {"SWIFT_CLICK_DATA_DIR": self.temp.name})
        self.data_patch.start()
        self.config_patch = patch("swift_click.ble.controller.CONFIG", Path(self.temp.name) / "controller.json")
        self.config_patch.start()
        self.window = MainWindow(auto_start=False)
        self.window.show()
        self.qt.processEvents()

    def tearDown(self):
        self.window.closing = True
        self.window.timer.stop()
        if self.window.tray:
            self.window.tray.hide()
        self.window.hide()
        self.window.deleteLater()
        self.qt.processEvents()
        self.config_patch.stop()
        self.data_patch.stop()
        self.temp.cleanup()

    def test_catalogue_search_clears_hidden_selection_after_reload(self):
        import uuid
        ident = str(uuid.uuid4())
        self.window.controller.config["positions"][ident] = point("Vidéo entraînement")
        page = self.window.mouse_page
        page.reload(ident)
        page.search.field.setText("video entrainement")
        self.assertFalse(page.list.item(0).isHidden())
        page.search.field.setText("missing")
        page.reload(ident)
        self.assertTrue(page.list.item(0).isHidden())
        self.assertIsNone(page.current_id())
        self.assertFalse(page.test.isEnabled())
        self.assertFalse(page.edit_button.isEnabled())
        page.search.field.clear()
        self.assertFalse(page.list.item(0).isHidden())

    def test_duplicate_routine_creates_independent_saved_entry(self):
        import uuid
        ident = str(uuid.uuid4())
        original = {"name": "Pause", "steps": [{"action": "wait", "seconds": 1}], "return": False}
        self.window.controller.config["routines"][ident] = copy.deepcopy(original)
        page = self.window.routines_page
        page.reload(ident)
        page.duplicate()
        self.assertIsNone(page.ident)
        self.assertEqual(len(self.window.controller.config["routines"]), 1)
        page.name.setText("Second pause")
        page.flow.set_steps([{"action": "wait", "seconds": 2}])
        page.update_controls()
        page.persist()
        self.assertEqual(len(self.window.controller.config["routines"]), 2)
        self.assertEqual(self.window.controller.config["routines"][ident], original)
        self.assertEqual(self.window.controller.config["routines"][page.ident]["steps"][0]["seconds"], 2)

    def test_connect_does_not_overwrite_unreadable_settings_silently(self):
        self.window.controller.config_error = "Settings could not be read: defaults loaded. broken"
        self.window.controller.config["address"] = "01:02"
        with patch.object(self.window, "save_bindings") as save, \
             patch.object(self.window.controller, "start") as start:
            asyncio.run(self.window.connect_ble())
        save.assert_not_called()
        start.assert_called_once()
        self.assertIsNotNone(self.window.controller.config_error)

    def test_error_message_does_not_block_the_event_loop(self):
        # exec() inside an asyncio task freezes every other task under qasync.
        from PySide6.QtWidgets import QMessageBox
        self.window.show_error("Controller not found")
        boxes = [box for box in self.window.findChildren(QMessageBox) if box.isVisible()]
        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0].informativeText(), "Controller not found")
        boxes[0].accept()
        self.qt.processEvents()

    def test_backup_restore_through_settings_refreshes_the_application(self):
        from swift_click.ui.configuration_backup import choose_import, export_backup
        config = copy.deepcopy(self.window.controller.config)
        config["buttons"]["a"]["short"] = "volume_up"
        config["timings"]["double_ms"] = 400
        config["preferred_model"] = "click_v1"
        config["model"] = "click_v1"
        path = Path(self.temp.name) / "export.json"
        export_backup(path, config)
        with patch("PySide6.QtWidgets.QFileDialog.getOpenFileName", return_value=(str(path), "")), \
             patch("swift_click.ui.controls.confirm_dialog", return_value=True), \
             patch("swift_click.ui.controls.show_message") as message:
            choose_import(self.window)
        self.assertEqual(self.window.bindings["a", "short"].action, "volume_up")
        self.assertEqual(self.window.timing_settings.fields["double_ms"].value(), 400)
        self.assertEqual(self.window.model_choice.currentData(), "click_v1")
        self.assertEqual(message.call_args.args[1], "Settings restored")
        self.assertEqual(len(list((Path(self.temp.name) / "backups").glob("*.json"))), 1)

    def test_system_appearance_tracks_os_changes_and_explicit_choice_wins(self):
        from unittest.mock import Mock

        from swift_click.ui.theme import PALETTES, color
        app_proxy = Mock(wraps=self.qt)
        hints = Mock()
        app_proxy.styleHints.return_value = hints
        with patch("swift_click.ui.theme.QApplication") as application:
            application.instance.return_value = app_proxy
            hints.colorScheme.return_value = Qt.ColorScheme.Dark
            self.window.change_appearance("system")
            self.assertEqual(self.window.appearance, "system")
            self.assertEqual(self.window.preferences.value("ui/appearance"), "system")
            self.assertEqual(color("canvas"), PALETTES["dark"]["canvas"])
            hints.colorScheme.return_value = Qt.ColorScheme.Light
            self.window.system_appearance_changed(Qt.ColorScheme.Light)
            self.assertEqual(color("canvas"), PALETTES["light"]["canvas"])
            self.window.change_appearance("dark")
            self.window.system_appearance_changed(Qt.ColorScheme.Light)
            self.assertEqual(color("canvas"), PALETTES["dark"]["canvas"])
        self.window.change_appearance("light")

    def test_appearance_switch_preserves_editor_and_persists(self):
        from PySide6.QtCore import QSettings

        from swift_click.ui.theme import color
        page = self.window.routines_page
        page.new()
        page.name.setText("Unfinished routine")
        for mode in ("dark", "light", "dark"):
            self.window.change_appearance(mode)
            self.qt.processEvents()
            self.assertEqual(page.name.text(), "Unfinished routine")
            self.assertEqual(self.qt.palette().color(QPalette.ColorRole.WindowText).name(), color("text"))
            self.assertTrue(self.window.appearance_buttons[mode].isChecked())
        saved = QSettings(self.window.preferences.fileName(), QSettings.Format.IniFormat)
        self.assertEqual(saved.value("ui/appearance"), "dark")
        self.window.change_appearance("light")

    def test_dark_dialog_and_existing_icons_follow_appearance(self):
        from swift_click.ui.controls import message_box
        from swift_click.ui.icons import icon
        from swift_click.ui.theme import color
        symbol = icon("settings")
        light = symbol.pixmap(24, 24).toImage()
        self.window.change_appearance("dark")
        self.assertNotEqual(light, symbol.pixmap(24, 24).toImage())
        box = message_box(self.window, "Confirm", "Readable in dark mode", question=True)
        box.show()
        self.qt.processEvents()
        self.assertEqual(box.grab().toImage().pixelColor(10, 10).name(), color("surface"))
        box.close()
        box.deleteLater()
        self.window.change_appearance("light")

    def test_right_button_settings_survive_reopening(self):
        for key, kind, action in (("y","long","volume_down"), ("b","short","mouse_click"), ("plus","short","shift_down")):
            select = self.window.bindings[key, kind]
            select.click()
            editor = self.window.editor
            self.assertEqual(editor.settings.currentIndex(), 1)
            next(opt for opt in editor.options.buttons() if opt.property("action") == action).click()
            self.assertEqual(editor.settings.currentIndex(), 1)
            self.assertNotEqual(self.window.controller.config["buttons"][key][kind], action)
            editor.save_button.click()
            self.assertEqual(editor.settings.currentIndex(), 0)
            self.assertEqual(Controller(Shifter()).config["buttons"][key][kind], action)
        self.assertIsNone(QApplication.activePopupWidget())

    def test_action_groups_show_existing_assignments_and_allow_reuse_after_save(self):
        self.window.bindings["a","short"].set_action("shift_up")
        self.assertTrue(self.window.save_bindings())
        show_page(self.window,PAGE_BUTTONS)
        self.window.bindings["b","double"].click()
        editor = self.window.editor
        self.assertEqual(editor.pick_pages.currentIndex(),0)
        editor.category_buttons["Riding app"].click()
        self.assertEqual(editor.pick_pages.currentIndex(),1)
        self.assertIn("A · Simple",editor.usage_labels["shift_up"].text())
        self.assertIn("None",editor.current_assignment.text())
        next(opt for opt in editor.options.buttons() if opt.property("action") == "shift_up").click()
        self.assertEqual(self.window.controller.config["buttons"]["b"]["double"],"none")
        self.assertEqual(editor.pending,"shift_up")
        editor.save_button.click()
        self.assertEqual(self.window.controller.config["buttons"]["b"]["double"],"shift_up")
        self.assertEqual(self.window.controller.config["buttons"]["a"]["short"],"shift_up")

    def test_hold_categories_expose_only_supported_action_types(self):
        show_page(self.window,PAGE_BUTTONS)
        self.window.bindings["a","hold"].click()
        editor = self.window.editor
        self.assertTrue(editor.category_buttons["Media"].isEnabled())
        self.assertTrue(editor.category_buttons["Riding app"].isEnabled())
        self.assertNotIn("MyWhoosh", editor.category_buttons)
        editor.show_group("Riding app")
        self.assertTrue(editor.option_cells["whoosh_left"].isVisible())
        self.assertFalse(editor.option_cells["shift_up"].isVisible())
        # Junctions and ERG intensity cannot be held.
        self.assertFalse(editor.option_cells["junction_left"].isVisible())
        self.assertFalse(editor.category_buttons["Routines"].isEnabled())
        editor.show_group("Media")
        self.assertFalse(editor.option_cells["volume_mute"].isVisible())
        self.assertTrue(editor.option_cells["volume_up"].isVisible())
        self.assertFalse(editor.category_buttons["Mouse"].isEnabled())

    def test_mute_can_be_assigned_once_but_not_repeated(self):
        show_page(self.window,PAGE_BUTTONS)
        self.window.bindings['a','short'].click()
        editor=self.window.editor
        editor.category_buttons['Media'].click()
        self.assertTrue(editor.timing.isHidden())
        next(b for b in editor.options.buttons() if b.property('action')=='volume_mute').click()
        editor.save_button.click()
        self.assertEqual(self.window.controller.config['buttons']['a']['short'],'volume_mute')
        self.window.bindings['a','hold'].click()
        editor.category_buttons['Media'].click()
        self.assertFalse(editor.option_cells['volume_mute'].isVisible())

    def test_timing_editor_saves_and_resets_without_resetting_buttons(self):
        from swift_click.core.settings import TIMING_DEFAULTS
        # A button beside Manage presses opens the timings in their own window.
        show_page(self.window,PAGE_BUTTONS)
        self.assertFalse(self.window.timing_dialog.isVisible())
        self.assertTrue(self.window.timing_button.isVisible())
        self.assertEqual(self.window.timing_button.accessibleName(), "Gesture timings")
        self.window.timing_button.click()
        self.qt.processEvents()
        self.assertTrue(self.window.timing_dialog.isVisible())
        panel=self.window.timing_settings
        for field in panel.fields.values():
            self.assertGreater(field.lineEdit().width(),50)
            self.assertTrue(field.lineEdit().text().endswith(' ms'))
        before=copy.deepcopy(self.window.controller.config['buttons'])
        field=panel.fields['video_repeat_ms']
        original=field.value()
        field.setFocus()
        QTest.keyClick(field.lineEdit(), Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(field.lineEdit().hasSelectedText())
        QTest.mouseClick(panel.steppers['video_repeat_ms'][1], Qt.MouseButton.LeftButton)
        self.assertEqual(field.value(),original+field.singleStep())
        self.assertFalse(field.lineEdit().hasSelectedText())
        panel.fields['long_ms'].setValue(1100)
        panel.fields['hold_ms'].setValue(2100)
        panel.save.click()
        self.assertEqual(self.window.controller.config['timings']['long_ms'],1100)
        self.assertEqual(Controller(Shifter()).config['timings']['hold_ms'],2100)
        self.assertEqual(self.window.controller.config['buttons'],before)
        panel.restore.click()
        self.assertEqual(panel.values(),TIMING_DEFAULTS)
        self.assertEqual(self.window.controller.config['timings']['long_ms'],1100)
        panel.save.click()
        self.assertEqual(self.window.controller.config['timings'],TIMING_DEFAULTS)
        panel.fields['long_ms'].setValue(2000)
        self.assertGreaterEqual(panel.fields['hold_ms'].value(),2100)
        # Save closed the window; opening it again starts from the saved values.
        self.assertFalse(self.window.timing_dialog.isVisible())
        self.window.timing_button.click()
        self.assertEqual(panel.values(),TIMING_DEFAULTS)
        self.window.timing_dialog.reject()

    def test_browser_tab_target_is_saved_without_a_temporary_handle(self):
        from swift_click.ui.desktop import PAGE_WINDOWS
        from swift_click.system.window_actions import Window
        page=self.window.windows_page

        async def select_tab():
            show_page(self.window, PAGE_WINDOWS)
            await asyncio.gather(*self.window.jobs)
            page.new()
            page.list.setCurrentRow(0)
            self.assertEqual(page.tab_choices.count(), 2)
            page.chosen_tab(page.tab_choices.item(1))
            self.assertEqual(page.tab_match.text(), "YouTube")
            page.select()

        with patch("swift_click.system.browser_tabs.sys.platform", "win32"), \
             patch.object(self.window.controller.windows.native,'list',return_value=[Window(20,'C:/Browser/msedge.exe','Browser')]), \
             patch("swift_click.ui.window_catalog.list_tabs", return_value=[{"title":"Video - YouTube","selected":True}]) as load:
            asyncio.run(select_tab())
        load.assert_called_once_with(20)
        target=self.window.controller.config['windows'][page.ident]
        self.assertEqual(target['name'],'YouTube')
        # 3.1: the chosen YouTube tab is saved as the site, not as a video title.
        self.assertEqual((target['kind'],target['url']),('website','https://www.youtube.com/'))
        self.assertNotIn('tab_match',target)
        self.assertNotIn('handle',target)

    def test_destinations_take_their_default_role_without_asking(self):
        from swift_click.system.window_actions import Window
        page = self.window.windows_page
        windows = [Window(30, 'C:/Games/MyWhoosh.exe', 'MyWhoosh'), Window(31, 'C:/Player.exe', 'Player'),
                   Window(32, 'C:/Other.exe', 'Other')]
        with patch.object(self.window.controller.windows.native, 'list', return_value=windows):
            for row, name in enumerate(("Game", "Player", "Other")):
                page.new()
                page.list.setCurrentRow(row)
                page.name.setText(name)
                page.select()
        config = self.window.controller.config
        roles = {role: config["windows"][ref]["name"] for role, ref in config["window_roles"].items() if ref}
        # MyWhoosh is the game target; the media window is found when an action needs it.
        self.assertEqual(roles, {"mywhoosh": "Game"})

    def test_double_click_opens_the_window_and_routine_editors(self):
        from swift_click.ui.desktop import PAGE_ROUTINES, PAGE_WINDOWS
        config = self.window.controller.config
        config["windows"]["video"] = {"name":"Player", "path":"C:/Player.exe", "title":"Player"}
        config["routines"]["example"] = {"name":"Pause", "return":False, "steps":[{"action":"wait", "seconds":.5}]}
        for index, page, rows, expected in (
            (PAGE_WINDOWS, self.window.windows_page, self.window.windows_page.saved, "Player"),
            (PAGE_ROUTINES, self.window.routines_page, self.window.routines_page.list, "Pause"),
        ):
            show_page(self.window, index)
            self.qt.processEvents()
            pos = rows.visualItemRect(rows.item(0)).center()
            QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            self.assertEqual(page.stack.currentIndex(), 0)
            QTest.mouseDClick(rows.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            self.assertEqual(page.stack.currentIndex(), 1)
            self.assertEqual(page.name.text(), expected)

    def test_routine_test_alternates_even_after_swift_click_regains_focus(self):
        from swift_click.ui.desktop import PAGE_ROUTINES
        from tests.test_window_actions import FakeWindows
        from swift_click.system.window_actions import WindowActions
        native = FakeWindows()
        engine = WindowActions(native)
        self.window.controller.windows = engine
        config = self.window.controller.config
        config["windows"] = {
            "mywhoosh": dict(native.windows[0].identity(), name="MyWhoosh"),
            "video": dict(native.windows[1].identity(), name="Edge"),
        }
        config["routines"]["switch-test"] = {"name":"Switch", "return":False, "steps":[
            {"action":"switch", "window_id":"mywhoosh", "other_window_id":"video"},
        ]}
        show_page(self.window, PAGE_ROUTINES)
        page = self.window.routines_page
        page.list.setCurrentRow(0)

        async def test_three_clicks():
            for handle, name in ((10, "MyWhoosh"), (20, "Edge"), (10, "MyWhoosh")):
                native.active = 30  # Each click on Test brings the Swift Click UI forward.
                page.test.click()
                await asyncio.gather(*self.window.jobs)
                self.assertEqual(native.active, handle)
                self.assertEqual(page.result.text(), f"Activated · {name}")
            native.active = 30
            await engine.run({"action":"routine","routine_id":"switch-test"}, config)
            self.assertEqual(native.active, 10)  # A normal invocation still uses actual focus.

        asyncio.run(test_three_clicks())

    def test_captured_window_and_thumbnail_survive_save_and_prefill_click_step(self):
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QImage

        from swift_click.ui.desktop import PAGE_ROUTINES
        from swift_click.system.window_actions import Window
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image = QImage(192, 108, QImage.Format.Format_RGB32)
        image.fill(QColor("#245c49"))
        self.assertTrue(image.save(buffer, "JPEG"))
        preview = bytes(data.toBase64()).decode("ascii")
        captured = Window(42, "C:/Player.exe", "Player")
        page = self.window.mouse_page
        show_page(self.window, PAGE_MOUSE)
        page.new()
        page.name.setText("Pause")
        native = self.window.controller.windows.native
        with patch("swift_click.ui.mouse_view.asyncio.sleep", new_callable=AsyncMock), \
             patch("swift_click.system.mouse_controls.capture", return_value=point("Pause")), \
             patch("swift_click.system.mouse_controls.resolve", return_value=(10, 20)), \
             patch.object(native, "window_at", return_value=captured) as under_cursor, \
             patch.object(native, "list", return_value=[captured]), \
             patch("swift_click.ui.mouse_view.capture_preview", return_value=preview):
            asyncio.run(page.capture_point())
            self.assertTrue(page.draft_preview.isVisible())
            page.commit_name()
        under_cursor.assert_called_once_with((10, 20))
        saved = Controller(Shifter()).config
        stored = saved["positions"][page.current_id()]
        self.assertEqual(stored["preview"], preview)
        self.assertEqual(stored["window"], captured.identity())
        self.assertEqual(saved["windows"][stored["window_id"]]["path"], captured.path)
        page.edit_selected()
        self.assertTrue(page.draft_preview.isVisible())
        page.cancel()
        show_page(self.window, PAGE_ROUTINES)
        editor = self.window.routines_page
        editor.new()
        editor.add_action("click")
        editor.pick("position_id")
        editor.picked(editor.target_choices.item(0))
        self.assertEqual(editor.pending_step["window_id"], stored["window_id"])
        self.assertTrue(editor.apply_step_button.isEnabled())

    def test_product_version_has_no_internal_revision_label(self):
        self.assertEqual(self.window.windowTitle(), f"Swift Click {self.window.app_version}")
        self.assertEqual(self.window.version_label.text(), f"v{self.window.app_version}")
        self.assertNotIn("UI ", self.window.windowTitle())

    def test_actions_group_positions_windows_and_routines_in_preparation_order(self):
        from swift_click.ui.desktop import PAGE_ROUTINES, PAGE_WINDOWS
        # "My actions" lists the three in preparation order, one rail entry each.
        pages = list(self.window.nav)
        self.assertEqual(pages[pages.index(PAGE_MOUSE):pages.index(PAGE_MOUSE) + 3],
                         [PAGE_MOUSE, PAGE_WINDOWS, PAGE_ROUTINES])
        self.window.nav[PAGE_MOUSE].click()
        self.assertEqual(self.window.pages.currentIndex(),PAGE_MOUSE)
        self.assertTrue(all(self.window.nav[page].isVisible() for page in (PAGE_MOUSE, PAGE_WINDOWS, PAGE_ROUTINES)))
        self.window.nav[PAGE_RIDING_APP].click()
        self.assertFalse(hasattr(self.window,"action_result"))
        self.assertTrue(self.window.open_game_button.isVisible())

    def test_open_game_discovers_installation_and_restores_button_after_failure(self):
        with patch.object(self.window.controller.windows.native,"list",return_value=[]),patch("swift_click.system.app_launcher.launch",side_effect=RuntimeError("not installed")) as launch:
            with self.assertRaisesRegex(RuntimeError,"not installed"):
                asyncio.run(self.window.open_riding_app())
            launch.assert_called_once()
        self.assertFalse(self.window.opening_game)
        self.assertTrue(self.window.open_game_button.isEnabled())

    def test_open_existing_game_uses_focus_guard_without_changing_targets(self):
        from swift_click.system.window_actions import Window
        before = copy.deepcopy(self.window.controller.config)
        game = Window(123,"C:/Games/MyWhoosh.exe","MyWhoosh")
        with patch.object(self.window.controller.windows.native,"list",return_value=[game]),patch.object(self.window.controller.windows,"run",new_callable=AsyncMock) as run,patch("swift_click.system.app_launcher.launch") as launch:
            asyncio.run(self.window.open_riding_app())
            run.assert_awaited_once()
            launch.assert_not_called()
        self.assertEqual(self.window.controller.config,before)

    def test_existing_routine_can_be_edited_and_cancelled_without_losing_it(self):
        from swift_click.ui.desktop import PAGE_ROUTINES
        show_page(self.window,PAGE_ROUTINES)
        page = self.window.routines_page
        page.new()
        page.name.setText("Video")
        page.add_action("wait")
        self.qt.processEvents()
        self.assertGreater(page.seconds.lineEdit().width(),50)
        QTest.mouseClick(page.wait_up, Qt.MouseButton.LeftButton)
        self.assertFalse(page.seconds.lineEdit().hasSelectedText())
        page.apply_step()
        page.persist()
        self.assertAlmostEqual(self.window.controller.config["routines"][page.ident]["steps"][0]["seconds"],.6)
        self.assertEqual(page.stack.currentIndex(),0)
        page.edit_button.click()
        page.name.setText("Unsaved")
        page.finish()
        self.assertEqual(self.window.controller.config["routines"][page.ident]["name"],"Video")
        page.edit()
        self.assertEqual(page.name.text(),"Video")

    def test_window_chooser_uses_distinct_targets_and_keeps_full_accessible_titles(self):
        from swift_click.ui.desktop import PAGE_WINDOWS
        from swift_click.system.window_actions import Window
        windows = [Window(1,"C:/Games/MyWhoosh.exe","MyWhoosh"),Window(2,"C:/Browser/edge.exe","Video "*30)]
        with patch.object(self.window.controller.windows.native,"list",return_value=windows):
            show_page(self.window,PAGE_WINDOWS)
            page = self.window.windows_page
            page.choose_role("mywhoosh")
            page.list.setCurrentRow(0)
            page.select()
            page.choose_role("video")
            page.list.setCurrentRow(0)
            page.select()
            self.assertNotIn("video",self.window.controller.config["windows"])
            page.list.setCurrentRow(1)
            page.select()
            self.assertTrue(page.open_button.isEnabled())
            self.assertEqual(self.window.controller.config["windows"]["video"]["title"],windows[1].title)
            self.assertNotIn(windows[1].title,page.saved.currentItem().text())

    def test_enabled_gestures_hide_rows_and_keep_disabled_assignments(self):
        show_page(self.window,PAGE_BUTTONS)
        config = copy.deepcopy(self.window.controller.config)
        config["buttons"]["b"]["double"] = "media_next"
        self.window.controller.save(config)
        self.window.load_bindings()
        field = self.window.bindings["b","double"]
        self.assertFalse(field.isVisible())
        toggle = self.window.editor.enable_switches["b","double"]
        self.assertFalse(toggle.isVisible())  # Checks stay hidden until Manage presses.
        self.window.editor.manage.click()
        self.assertTrue(toggle.isVisible())
        self.assertFalse(toggle.isChecked())
        toggle.click()
        self.assertEqual(self.window.editor.settings.currentIndex(), 0)
        self.assertTrue(field.isVisible())
        self.assertEqual(field.action,"media_next")
        toggle.click()
        self.assertFalse(field.isVisible())
        self.window.editor.manage.click()
        self.assertFalse(toggle.isVisible())
        self.assertFalse(self.window.editor.gesture_rows["b","double"][0].isVisible())
        self.assertEqual(self.window.controller.config["buttons"]["b"]["double"],"media_next")

    def test_buttons_page_has_no_hover_tooltips(self):
        from PySide6.QtWidgets import QWidget
        show_page(self.window,PAGE_BUTTONS)
        editor = self.window.editor
        for field in self.window.bindings.values():
            field.click()
            for widget in editor.findChildren(QWidget):
                self.assertEqual(widget.toolTip(),"",widget.objectName())
            editor.end_edit()

    def test_routines_save_and_keep_stable_binding_on_rename(self):
        from swift_click.ui.desktop import PAGE_ROUTINES
        show_page(self.window,PAGE_ROUTINES)
        page = self.window.routines_page
        page.new()
        page.name.setText("My routine")
        page.add_action("wait")
        page.apply_step()
        page.persist()
        ident = page.ident
        self.assertTrue(page.test.isEnabled())
        config = copy.deepcopy(self.window.controller.config)
        config["buttons"]["a"]["double"] = {"action":"routine","routine_id":ident}
        self.window.controller.save(config)
        page.edit()
        page.name.setText("Renamed")
        page.persist()
        self.assertEqual(self.window.controller.config["buttons"]["a"]["double"]["routine_id"],ident)
        self.assertEqual(self.window.bindings["a","double"].full_text,"Renamed")
        page.new()
        page.finish()
        page.reload(ident)
        page.edit()
        self.assertEqual(page.name.text(),"Renamed")

    def test_cancel_and_failed_save_do_not_change_the_button_assignment(self):
        show_page(self.window,PAGE_BUTTONS)
        field = self.window.bindings["y","short"]
        original = field.action
        field.click()
        editor = self.window.editor
        next(opt for opt in editor.options.buttons() if opt.property("action") == "shift_up").click()
        editor.end_edit()
        self.assertEqual(field.action,original)
        self.assertEqual(self.window.controller.config["buttons"]["y"]["short"],original)
        field.click()
        next(opt for opt in editor.options.buttons() if opt.property("action") == "shift_up").click()
        with patch.object(self.window,"save_bindings",return_value=False):
            editor.save_button.click()
        self.assertEqual(editor.settings.currentIndex(),1)
        self.assertEqual(field.action,original)
        self.assertEqual(self.window.controller.config["buttons"]["y"]["short"],original)

    def test_diagram_reorder_and_incomplete_step_cannot_be_saved(self):
        page = self.window.routines_page
        page.new()
        page.name.setText("Sequence")
        page.add_action("wait")
        page.set_seconds(.3)
        page.apply_step()
        self.assertEqual(page.panels.currentIndex(),0)
        self.assertIsNone(page.pending_step)
        page.add_action("wait")
        page.set_seconds(.7)
        page.apply_step()
        page.move(-1)
        self.assertEqual([s['seconds'] for s in page.flow.steps()],[.7,.3])
        page.add_action("click")
        self.assertFalse(page.save.isEnabled())
        self.assertFalse(page.apply_step_button.isEnabled())
        page.choose_action()
        page.persist()
        self.assertEqual([s['seconds'] for s in self.window.controller.config['routines'][page.ident]['steps']],[.7,.3])

    def test_named_window_delete_invalidates_routine_without_deleting_assignment(self):
        import uuid
        ident,routine = str(uuid.uuid4()),str(uuid.uuid4())
        cfg = copy.deepcopy(self.window.controller.config)
        cfg['windows'][ident] = {'name':'Player','path':'edge.exe','title':'Video'}
        cfg['routines'][routine] = {'name':'Show player','steps':[{'action':'activate','window_id':ident}],'return':True}
        cfg['buttons']['a']['short'] = {'action':'routine','routine_id':routine}
        self.window.controller.save(cfg)
        page = self.window.windows_page
        page.ident = ident
        with patch('swift_click.ui.window_catalog.confirm_dialog',return_value=True):
            page.remove()
        cfg = self.window.controller.config
        self.assertNotIn(ident,cfg['windows'])
        self.assertIsNone(cfg['routines'][routine]['steps'][0]['window_id'])
        self.assertEqual(cfg['buttons']['a']['short']['routine_id'],routine)

    def test_switch_hides_return_and_confirm_reopens_action_choices(self):
        page = self.window.routines_page
        self.window.controller.config['windows'] = {
            'video':{'name':'Video','path':'edge.exe','title':'Video'},
            'mywhoosh':{'name':'Ride','path':'game.exe','title':'Ride'}}
        page.new()
        page.name.setText('Switch')
        page.return_previous.setChecked(True)
        page.add_action('switch')
        page.pending_step.update(window_id='video',other_window_id='mywhoosh')
        page.apply_step()
        self.assertEqual(page.panels.currentIndex(),0)
        self.assertIsNone(page.pending_step)
        self.assertFalse(page.return_previous.isChecked())
        self.assertTrue(page.return_previous.isHidden())
        page.show_step(0)
        self.assertEqual(page.panels.currentIndex(),1)
        self.assertEqual(page.pending_step['action'],'switch')

    def test_dropped_action_is_inserted_at_the_drop_position_after_confirmation(self):
        page = self.window.routines_page
        page.new()
        page.name.setText('Sequence')
        page.flow.set_steps([{'action':'wait','seconds':1.0},{'action':'wait','seconds':3.0}])
        page.flow.actionDropped.emit('wait',1)
        self.assertEqual(page.panels.currentIndex(),1)
        self.assertEqual(page.flow.count(),2)
        page.set_seconds(2.0)
        page.apply_step()
        self.assertEqual([s['seconds'] for s in page.flow.steps()],[1.0,2.0,3.0])
        self.assertEqual(page.panels.currentIndex(),0)
        self.assertTrue(page.flow.model().moveRows(page.flow.rootIndex(),0,1,page.flow.rootIndex(),3))
        self.assertEqual([s['seconds'] for s in page.flow.steps()],[2.0,3.0,1.0])
        page.persist()
        self.assertEqual([s['seconds'] for s in self.window.controller.config['routines'][page.ident]['steps']],[2.0,3.0,1.0])

    def test_the_video_window_is_found_by_itself_and_never_saved(self):
        from swift_click.system.window_actions import Window
        actions = self.window.controller.windows
        live = [Window(1,'C:/Games/MyWhoosh.exe','MyWhoosh'),Window(2,'C:/Edge/msedge.exe','Ride - YouTube - Edge')]
        cfg = copy.deepcopy(self.window.controller.config)
        cfg['windows'].pop('video', None)
        cfg['window_roles'].pop('video', None)
        with patch('swift_click.system.window_discovery.playing_windows', return_value=[2]):
            self.assertEqual(actions.target('video', cfg, live).handle, 2)
        with patch('swift_click.system.window_discovery.playing_windows', return_value=[]):
            self.assertEqual(actions.target('video', cfg, live).handle, 2)  # remembered for the session
        actions.session.clear()
        with patch('swift_click.system.window_discovery.playing_windows', return_value=[]), \
             self.assertRaises(RuntimeError):
            actions.target('video', cfg, live)
        self.assertNotIn('video', self.window.controller.config['windows'])

    def test_saved_position_choice_waits_for_button_save(self):
        show_page(self.window,PAGE_BUTTONS)
        ident = "11111111-1111-4111-8111-111111111111"
        self.window.controller.config["positions"] = {ident:point("Target")}
        field = self.window.bindings["a","short"]
        original = field.action
        field.click()
        editor = self.window.editor
        next(opt for opt in editor.options.buttons() if opt.property("action") == "mouse_position").click()
        self.assertFalse(editor.save_button.isEnabled())
        editor.position_choices.setCurrentRow(0)
        self.assertTrue(editor.save_button.isEnabled())
        self.assertEqual(field.action,original)
        with patch.object(self.window,"show_error") as error:
            editor.save_button.click()
            error.assert_not_called()
        self.assertEqual(self.window.controller.config["buttons"]["a"]["short"],
                         {"action":"mouse_position","position_id":ident})

    def test_two_saved_positions_fit_the_compact_picker_without_scrolling(self):
        self.window.controller.config["positions"] = {"one":point("First"),"two":point("Second")}
        show_page(self.window,PAGE_BUTTONS)
        self.window.bindings["a","short"].click()
        editor = self.window.editor
        next(opt for opt in editor.options.buttons() if opt.property("action") == "mouse_position").click()
        self.qt.processEvents()
        self.assertEqual(editor.position_choices.verticalScrollBar().maximum(),0)
        self.assertLess(editor.choices_frame.width(),500)

    def test_position_picker_controls_do_not_overlap_at_minimum_size(self):
        self.window.resize(760,620)
        self.window.controller.config["positions"] = {"one":point("First"),"two":point("Second")}
        show_page(self.window,PAGE_BUTTONS)
        self.window.bindings["a","short"].click()
        editor = self.window.editor
        next(opt for opt in editor.options.buttons() if opt.property("action") == "mouse_position").click()
        editor.position_choices.setCurrentRow(0)
        self.qt.processEvents()
        QTest.qWait(30)
        frame = editor.choices_frame
        list_bottom = editor.position_choices.mapTo(frame,QPoint(0,editor.position_choices.height())).y()
        create_top = editor.add_position.mapTo(frame,QPoint(0,0)).y()
        create_bottom = editor.add_position.mapTo(frame,QPoint(0,editor.add_position.height())).y()
        save_top = editor.save_button.mapTo(frame,QPoint(0,0)).y()
        self.assertLess(list_bottom,create_top)
        self.assertLess(create_bottom,save_top)

    def test_current_position_name_survives_language_switching(self):
        from swift_click.core.i18n import set_language
        ident = "11111111-1111-4111-8111-111111111111"
        binding = {"action":"mouse_position","position_id":ident}
        self.window.controller.config["positions"] = {ident:point("Settings")}
        self.window.controller.config["buttons"]["a"]["short"] = binding
        self.window.load_bindings()
        show_page(self.window,PAGE_BUTTONS)
        self.window.bindings["a","short"].click()
        try:
            set_language("fr")
            self.window.refresh()
            self.assertIn("Action actuelle",self.window.editor.current_assignment.text())
            self.assertIn("Settings",self.window.editor.current_assignment.text())
            set_language("en")
            self.window.refresh()
            self.assertEqual(self.window.editor.current_assignment.text(),"Current action: Settings")
        finally:
            set_language("en")

    def test_session_button_starts_both_links(self):
        async def click():
            with patch.object(self.window, "connect_ble", new_callable=AsyncMock) as ble, patch.object(self.window, "start_link", new_callable=AsyncMock) as game:
                self.window.session_button.click()
                await asyncio.gather(*self.window.jobs)
                ble.assert_awaited_once()
                game.assert_awaited_once()
        asyncio.run(click())

    def test_restore_assignments(self):
        window = self.window
        window.bindings["a", "long"].set_action("none")
        window.save_bindings()
        window.editor.restore.click()
        self.assertEqual(Controller(Shifter()).config["buttons"]["a"]["long"], "media_next")

    def test_unavailable_connections_and_unverified_actions(self):
        # One button per link, and it says what it does: Connect, then Disconnect.
        self.assertEqual(self.window.start_button.text(), "Connect")
        self.assertEqual(self.window.connect_button.text(), "Connect")
        self.window.controller.connected = True
        self.window.refresh()
        self.assertEqual(self.window.connect_button.text(), "Disconnect")
        self.assertTrue(self.window.connect_button.isEnabled())
        self.assertNotEqual(self.window.connect_button.objectName(), "primary")
        for select in self.window.bindings.values():
            self.assertIn(select.action, ASSIGNABLE)

    def test_rail_rows_and_physical_editor_fit(self):
        # MyWhoosh, Zwift Click and Shimano Di2; four gestures for 6 Click keys and 10 Di2 keys.
        self.assertEqual(set(self.window.rail.rows), {"app", "click", "di2"})
        self.assertEqual(len(self.window.bindings), 80)
        self.assertFalse(self.window.rail.rows["di2"].isVisibleTo(self.window))
        self.assertFalse(self.window.editor.cards["minus"].isVisibleTo(self.window.editor))
        self.window.resize(1500, 800)
        show_page(self.window, PAGE_BUTTONS)
        self.qt.processEvents()
        editor = self.window.editor
        self.assertEqual(editor.mode, "around")
        photo = editor.photo.geometry()
        cards = {key: card.geometry() for key, card in editor.cards.items()}
        self.assertLess(cards["y"].bottom(), photo.top())
        self.assertLess(cards["z"].right(), photo.left())
        self.assertGreater(cards["a"].left(), photo.right())
        self.assertGreater(cards["b"].top(), photo.bottom())
        self.assertGreater(cards["plus"].top(), photo.bottom())
        self.assertLess(cards["b"].right(), cards["plus"].left())
        editor.set_pressed({"a"})
        self.assertTrue(editor.cards["a"].property("selected"))
        self.assertFalse(editor.cards["b"].property("selected"))
        self.assertFalse(self.window.network.isVisible())

    def test_devices_choice_shows_matching_cards_and_buttons(self):
        w = self.window
        controller = w.controller
        visible = lambda widget: widget.isVisibleTo(w)
        show_page(w, PAGE_CONTROLLER)
        w.refresh()
        self.assertTrue(visible(w.click_card))
        self.assertFalse(visible(w.di2_card))
        self.assertFalse(visible(w.buttons_device))
        w.devices_choice.choose(w.devices_choice.findData("di2"))
        self.assertEqual(controller.config["devices"], "di2")
        self.assertEqual(Controller(Shifter()).config["devices"], "di2")
        self.assertFalse(visible(w.click_card))
        self.assertTrue(visible(w.di2_card))
        self.assertFalse(w.rail.rows["di2"].isHidden())
        self.assertTrue(w.rail.rows["click"].isHidden())
        w.resize(1500, 800)
        show_page(w, PAGE_BUTTONS)
        self.qt.processEvents()
        editor = w.editor
        shown = {key for key, card in editor.cards.items() if card.isVisibleTo(editor)}
        self.assertEqual(shown, {"di2_left_outer", "di2_left_inner", "di2_left_hood",
                                 "di2_right_outer", "di2_right_inner", "di2_right_hood"})
        self.assertTrue(editor.di2_image.isVisibleTo(editor))
        self.assertFalse(editor.photo.isVisibleTo(editor))
        # Cards sit beside their lever: left switches left of the drawing, right ones right of it.
        drawing = editor.di2_image.geometry()
        self.assertLess(editor.cards["di2_left_outer"].geometry().right(), drawing.left())
        self.assertGreater(editor.cards["di2_right_outer"].geometry().left(), drawing.right())
        editor.set_pressed({"di2_right_outer"})
        self.assertTrue(editor.cards["di2_right_outer"].property("selected"))
        self.assertEqual(editor.di2_image.pressed, {"di2_right_outer"})
        w.di2_input.choose(w.di2_input.findData("dfly"))
        self.assertEqual(controller.config["di2"]["input"], "dfly")
        self.qt.processEvents()
        shown = {key for key, card in editor.cards.items() if card.isVisibleTo(editor)}
        self.assertEqual(shown, {"di2_ch1", "di2_ch2", "di2_ch3", "di2_ch4"})
        # Reset only touches the controller shown.
        config = copy.deepcopy(controller.config)
        config["buttons"]["y"]["short"] = "shift_up"
        config["buttons"]["di2_ch1"]["short"] = "shift_down"
        controller.save(config)
        w.restore_assignments()
        self.assertEqual(controller.config["buttons"]["y"]["short"], "shift_up")
        self.assertEqual(controller.config["buttons"]["di2_ch1"]["short"], "junction_left")  # MyWhoosh default
        w.devices_choice.choose(w.devices_choice.findData("both"))
        self.assertTrue(visible(w.buttons_device))
        self.assertFalse(w.click_card.isHidden() or w.di2_card.isHidden())
        w.buttons_device.choose(w.buttons_device.findData("click"))
        self.qt.processEvents()
        self.assertTrue(editor.cards["y"].isVisibleTo(editor))
        self.assertFalse(editor.cards["di2_ch1"].isVisibleTo(editor))

    def test_di2_passkey_and_forget(self):
        w = self.window
        controller = w.controller
        with patch("swift_click.ui.devices_view.ask_passkey", return_value="246810"):
            w.di2_passkey.click()
        self.assertEqual(controller.config["di2"]["passkey"], "246810")
        w.refresh()
        self.assertIn("246810", w.di2_passkey.text())
        with patch("swift_click.ui.devices_view.ask_passkey", return_value="12"),              patch.object(w, "show_error") as error:
            w.di2_passkey.click()
        error.assert_called_once()
        self.assertEqual(controller.config["di2"]["passkey"], "246810")
        config = copy.deepcopy(controller.config)
        config["di2"].update(address="AA:BB:CC:DD:EE:FF", name="RDR8150 1")
        controller.save(config)
        w.refresh()
        w.di2_forget.click()
        self.assertEqual(controller.config["di2"]["address"], "")
        self.assertEqual(controller.config["di2"]["passkey"], "246810")

    def test_click_v1_shows_only_plus_and_minus(self):
        controller = self.window.controller
        controller.save(dict(copy.deepcopy(controller.config), model="click_v1"))
        self.window.refresh()
        self.window.resize(1500, 800)
        show_page(self.window, PAGE_BUTTONS)
        self.qt.processEvents()
        editor = self.window.editor
        visible = {key for key, card in editor.cards.items() if card.isVisibleTo(editor)}
        self.assertEqual(visible, {"plus", "minus"})
        self.assertTrue(editor.photo.isVisibleTo(editor))
        self.assertFalse(editor.photo.image.isNull())
        self.assertEqual(editor.photo.accessibleName(), "Zwift Click V1 controller")
        self.assertFalse(self.window.maintenance.isVisibleTo(self.window))
        self.assertEqual(self.window.model_title.text(), "Zwift Click V1")
        # + above the photo, − below it, as on the pod.
        self.assertLess(editor.cards["plus"].geometry().bottom(), editor.photo.geometry().top())
        self.assertGreater(editor.cards["minus"].geometry().top(), editor.photo.geometry().bottom())
        editor.set_pressed({"minus"})
        self.assertTrue(editor.cards["minus"].property("selected"))

    def test_model_choice_and_forget(self):
        window, controller = self.window, self.window.controller
        controller.save(dict(copy.deepcopy(controller.config), address="AA:BB", model="click_v2_right"))
        window.refresh()
        self.assertTrue(window.forget_button.isEnabled())
        # Choosing the other model drops the saved right pod and shows V1 buttons.
        window.model_choice.choose(window.model_choice.findData("click_v1"))
        self.qt.processEvents()
        self.assertEqual(controller.config["preferred_model"], "click_v1")
        self.assertEqual(controller.config["model"], "click_v1")
        self.assertEqual(controller.config["address"], "")
        self.assertEqual(window.model_title.text(), "Zwift Click V1")
        self.assertFalse(window.forget_button.isEnabled())
        controller.save(dict(copy.deepcopy(controller.config), address="CC:DD"))
        window.model_choice.choose(window.model_choice.findData("auto"))
        self.assertEqual(controller.config["address"], "CC:DD")
        window.forget_button.click()
        self.assertEqual(controller.config["address"], "")

    def test_assignments_survive_model_switches_and_restart(self):
        window, controller = self.window, self.window.controller
        config = copy.deepcopy(controller.config)
        config["buttons"]["y"]["short"] = "shift_up"
        config["buttons"]["minus"]["short"] = "shift_down"
        config["buttons"]["plus"]["short"] = {"action": "key_shortcut", "modifiers": ["ctrl"], "key": 0x43}
        controller.save(config)
        window.load_bindings()
        expected = copy.deepcopy(controller.config["buttons"])
        for model in ("click_v1", "click_v2_right", "click_v2_pair", "click_v1", "auto"):
            window.model_choice.choose(window.model_choice.findData(model))
            self.qt.processEvents()
            # Saving from the editor while a model hides some cards keeps them all.
            self.assertTrue(window.save_bindings())
            self.assertEqual(controller.config["buttons"], expected)
        reloaded = Controller(Shifter())
        self.assertEqual(reloaded.config["buttons"], expected)
        self.assertEqual(reloaded.config["preferred_model"], "auto")

    def test_pair_model_shows_both_pods_buttons(self):
        from swift_click.core.settings import PAIR_KEYS
        from swift_click.ui.desktop import CONTROLLER_PHOTOS, PAGE_BUTTONS, show_page
        window, controller = self.window, self.window.controller
        show_page(window, PAGE_BUTTONS)
        window.model_choice.choose(window.model_choice.findData("click_v2_pair"))
        self.qt.processEvents()
        self.assertEqual(controller.config["preferred_model"], "click_v2_pair")
        self.assertEqual(controller.config["model"], "click_v2_pair")
        self.assertEqual(set(window.editor.keys), set(PAIR_KEYS))
        for key in PAIR_KEYS:
            self.assertTrue(window.editor.cards[key].isVisibleTo(window.editor), key)
        self.assertFalse(window.editor.photo.image.isNull())
        self.assertTrue(window.editor.photo_left.isVisibleTo(window.editor))
        self.assertFalse(window.editor.photo_left.image.isNull())
        # Stacked like the single-pod views: right pod above, left pod below.
        self.assertLessEqual(window.editor.cards["b"].geometry().bottom(),
                             window.editor.cards["up"].geometry().top())
        self.assertEqual(CONTROLLER_PHOTOS["click_v2_pair"][0], "click-pair.png")
        self.assertTrue(window.save_bindings())

    def test_pair_connect_saves_both_pod_addresses(self):
        controller = self.window.controller
        async def scan():
            return [{"address": "R", "left_address": "L", "name": "Zwift Click", "model": "click_v2_pair"}]
        started = []
        controller.start = lambda: started.append(True)
        with patch.object(controller, "scan", scan):
            asyncio.run(self.window.connect_ble())
        self.assertEqual(controller.config["address"], "R")
        self.assertEqual(controller.config["left_address"], "L")
        self.assertEqual(controller.config["model"], "click_v2_pair")
        self.assertEqual(started, [True])
        self.assertEqual(set(controller._links), {"right", "left"})
        self.assertEqual(controller._links["left"].address, "L")

    def test_left_pod_only_explains_unlock(self):
        controller = self.window.controller
        async def scan():
            controller.left_pod_seen = True
            return []
        with patch.object(controller, "scan", scan):
            with self.assertRaisesRegex(ValueError, "daily unlock"):
                asyncio.run(self.window.connect_ble())

    def test_no_sideways_scrolling_at_minimum_window_size(self):
        self.window.resize(760, 620)
        show_page(self.window, PAGE_BUTTONS)
        self.qt.processEvents()
        self.assertEqual(self.window.pages.widget(PAGE_BUTTONS).findChildren(QScrollArea), [])
        editor = self.window.editor
        for card in editor.cards.values():
            if not card.isVisibleTo(editor):
                continue
            self.assertTrue(editor.rect().contains(card.geometry()))
            # Cards stack under the picture at this width, so the page may scroll down but never sideways.
            self.assertLessEqual(card.mapTo(self.window, card.rect().bottomRight()).x(), self.window.width())
        bar = self.window.pages.widget(PAGE_BUTTONS).horizontalScrollBar()
        self.assertEqual(bar.maximum(), 0)

    def test_standard_window_frame_and_controls_survive_resizing(self):
        flags = self.window.windowFlags()
        self.assertFalse(flags & Qt.WindowType.FramelessWindowHint)
        for flag in (Qt.WindowType.WindowTitleHint, Qt.WindowType.WindowSystemMenuHint,
                     Qt.WindowType.WindowMinimizeButtonHint, Qt.WindowType.WindowMaximizeButtonHint,
                     Qt.WindowType.WindowCloseButtonHint):
            self.assertTrue(flags & flag)
        for width, height in ((760, 620), (1100, 820)):
            self.window.resize(width, height)
            self.qt.processEvents()
            self.assertTrue(self.window.mask().isEmpty())

    def test_action_choices_keep_readable_height_at_minimum_size(self):
        self.window.resize(760, 620)
        show_page(self.window, PAGE_BUTTONS)
        self.window.bindings["a", "short"].click()
        self.qt.processEvents()
        editor = self.window.editor
        # Keyboard opens the recording dialog directly: no intermediate screen.
        with patch("swift_click.ui.shortcut_dialog.ask_shortcut", return_value=None) as ask:
            editor.category_buttons["Keyboard"].click()
        ask.assert_called_once()
        for group, actions in ACTION_GROUPS.items():
            if group == "Keyboard":
                continue
            editor.category_buttons[group].click()
            self.qt.processEvents()
            if group == "Routines":
                # No intermediate screen: the routine list opens directly.
                self.assertEqual(editor.pick_pages.currentIndex(), 3)
                editor.back_to_actions.click()
                continue
            if group == "Keyboard":
                continue
            for option in editor.options.buttons():
                if option.property("action") in actions:
                    self.assertTrue(option.isVisible())
                    self.assertGreaterEqual(option.height(), option.fontMetrics().height() + 12)
                    # A long list (MyWhoosh with every app button) may continue below the fold:
                    # the page scrolls to each choice, never cut sideways.
                    scroll = option.parentWidget()
                    while not isinstance(scroll, QScrollArea):
                        scroll = scroll.parentWidget()
                    scroll.ensureWidgetVisible(option)
                    self.qt.processEvents()
                    self.assertTrue(self.window.rect().contains(option.mapTo(self.window, option.rect().bottomRight())))
            editor.back_to_actions.click()

    def test_rail_lists_the_pages_in_configuration_order(self):
        w = self.window
        self.assertEqual(w.pages.count(), 8)
        self.assertEqual([item.text() for item in w.nav.values()],
                         ["Controller", "Riding app", "Buttons", "Mouse positions", "Applications and media",
                          "Routines", "Settings", "Help"])
        self.assertEqual(list(w.nav), [PAGE_CONTROLLER, PAGE_RIDING_APP, PAGE_BUTTONS, PAGE_MOUSE,
                                       PAGE_WINDOWS, PAGE_ROUTINES, PAGE_SETTINGS, PAGE_HELP])
        # The pages open on the Controller page, and one rail entry is current at a time.
        self.assertEqual(w.pages.currentIndex(), PAGE_CONTROLLER)
        for page, item in w.nav.items():
            item.click()
            self.assertEqual(w.pages.currentIndex(), page)
            self.assertEqual([p for p, other in w.nav.items() if other.isChecked()], [page])
        self.assertFalse(hasattr(w, "subnav"))

    def test_create_position_from_button_opens_the_mouse_positions_page(self):
        show_page(self.window, PAGE_BUTTONS)
        self.window.bindings["a", "short"].click()
        self.window.editor.create_position()
        self.assertEqual(self.window.pages.currentIndex(), PAGE_MOUSE)
        self.assertTrue(self.window.nav[PAGE_MOUSE].isChecked())
        self.assertTrue(self.window.mouse_page.edit.isVisible())

    def test_guides_open_beside_the_page_and_leave_the_connection_alone(self):
        w = self.window
        show_page(w, PAGE_RIDING_APP)
        drawer = w.app_guides
        self.assertFalse(drawer.isVisible())
        w.app_guide_button.click()
        self.assertTrue(drawer.isVisible())
        self.assertEqual(drawer.current, "mywhoosh")
        self.assertTrue(w.app_guide_button.isChecked())
        guide = w.game_guide
        self.assertFalse(guide.previous.isEnabled())
        for index in range(len(guide.steps)):
            self.assertEqual(guide.index, index)
            self.assertFalse(guide.image.source.isNull())
            guide.next.click()
        # Close guide, on the last step, closes the panel.
        self.assertFalse(drawer.isVisible())
        self.assertFalse(w.app_guide_button.isChecked())
        self.assertEqual(w.game_status.text(), "Not connected")
        # Opened again, it starts over.
        w.app_guide_button.click()
        self.assertEqual(guide.index, 0)
        w.app_guide_button.click()
        self.assertFalse(drawer.isVisible())

    def test_controller_help_stays_out_of_the_connection_controls(self):
        w = self.window
        show_page(w, PAGE_CONTROLLER)
        self.assertFalse(w.controller_guides.isVisible())
        w.click_guide_button.click()
        self.assertTrue(w.controller_guides.isVisible())
        # The page stays usable beside the guide.
        self.assertTrue(w.connect_button.isVisible())
        self.assertTrue(w.maintenance.isVisible())
        self.assertEqual(w.ble_status.text(), "Not connected")

    def test_closing_a_guide_gives_focus_back_to_its_card_button(self):
        w = self.window
        show_page(w, PAGE_CONTROLLER)
        w.click_guide_button.click()
        guide = w.controller_guide
        guide.go(len(guide.steps) - 1)
        guide.next.setFocus(Qt.FocusReason.OtherFocusReason)
        guide.next.click()
        self.assertFalse(w.controller_guides.isVisible())
        self.assertEqual(self.qt.focusWidget(), w.click_guide_button)

    def test_pointer_has_no_outline_and_keyboard_focus_remains_visible(self):
        show_page(self.window, PAGE_CONTROLLER)
        self.qt.processEvents()
        toggle = self.window.click_settings_button
        before = toggle.grab().toImage()
        for _ in range(3):
            QTest.mouseClick(toggle, Qt.MouseButton.LeftButton)
            self.qt.processEvents()
            QTest.mouseClick(toggle, Qt.MouseButton.LeftButton)
            self.qt.processEvents()
            QTest.qWait(30)
        self.assertFalse(self.window.click_settings.isVisible())
        self.assertEqual(toggle.grab().toImage(), before)
        self.window.click_guide_button.setFocus(Qt.FocusReason.OtherFocusReason)
        QTest.keyClick(self.window.click_guide_button, Qt.Key.Key_Tab)
        self.assertEqual(self.qt.focusWidget(), toggle)
        self.assertNotEqual(toggle.grab().toImage(),before)
        self.window.maintenance.setFocus(Qt.FocusReason.TabFocusReason)
        self.qt.processEvents()
        focused_switch = self.window.maintenance.grab().toImage()
        toggle.setFocus(Qt.FocusReason.OtherFocusReason)
        self.qt.processEvents()
        self.assertEqual(self.window.maintenance.grab().toImage(),focused_switch)
        QTest.mouseClick(toggle, Qt.MouseButton.LeftButton)

    def test_maintenance_switch_stays_usable_while_connected(self):
        show_page(self.window, PAGE_CONTROLLER)
        controller = self.window.controller
        controller.connected = True
        try:
            self.window.refresh()
            self.assertTrue(self.window.maintenance.isEnabled())
            self.assertEqual(self.window.connect_button.text(), "Disconnect")
        finally:
            controller.connected = False
            self.window.refresh()

    def test_maintenance_switch_reverts_rejection_and_keeps_confirmation_for_activation(self):
        show_page(self.window, PAGE_CONTROLLER)
        switch = self.window.maintenance
        self.qt.processEvents()
        def record(allowed):
            self.window.controller.maintenance_allowed = allowed
        def settle(value):
            # Let the switch animation finish; slower CI runners need more than its duration.
            for _ in range(50):
                QTest.qWait(20)
                if abs(switch.offset - value) < 1e-6:
                    return
        with patch.object(self.window.controller, "set_maintenance", side_effect=record) as save:
            with patch("swift_click.app.confirm_dialog", return_value=False) as confirm:
                QTest.mouseClick(switch, Qt.MouseButton.LeftButton, pos=QPoint(25, switch.height() // 2))
                confirm.assert_called_once()
                self.assertIn("secondary firmware slot", confirm.call_args.args[2])
                self.assertIn("Long-term wear is unknown", confirm.call_args.args[2])
                self.assertFalse(switch.isChecked())
                save.assert_called_once_with(False)
            settle(0.0)
            self.assertEqual(switch.offset, 0.0)
            with patch("swift_click.app.confirm_dialog", return_value=True) as confirm:
                QTest.mouseClick(switch, Qt.MouseButton.LeftButton, pos=QPoint(switch.width() - 5, switch.height() // 2))
                confirm.assert_called_once()
                self.assertTrue(switch.isChecked())
                self.assertTrue(self.window.controller.maintenance_allowed)
            settle(1.0)
            self.assertAlmostEqual(switch.offset, 1.0, places=3)
            switch.setEnabled(False)
            QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
            self.assertTrue(switch.isChecked())

    def test_position_double_click_opens_editor_and_cancel_keeps_saved_name(self):
        page = self.window.mouse_page
        self.window.controller.config["positions"] = {
            "first": point("YouTube"), "second": point("MyWhoosh"),
        }
        page.reload("first")
        show_page(self.window, PAGE_MOUSE)
        self.window.resize(760, 620)
        page.list.setCurrentRow(1)
        self.qt.processEvents()
        self.assertFalse(page.edit.isVisible())
        pos = page.list.visualItemRect(page.list.item(1)).center()
        QTest.mouseClick(page.list.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        QTest.mouseDClick(page.list.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        self.assertTrue(page.edit.isVisible())
        self.assertEqual(page.name.text(), "MyWhoosh")
        self.assertFalse(page.save_name.isEnabled())
        page.name.setText("Autre nom")
        self.assertTrue(page.save_name.isEnabled())
        page.cancel()
        self.assertTrue(page.list.isVisible())
        self.assertFalse(page.edit.isVisible())
        self.assertEqual(self.window.controller.config["positions"]["second"]["name"], "MyWhoosh")

    def test_failed_position_capture_keeps_the_new_editor_available_for_retry(self):
        show_page(self.window, PAGE_MOUSE)
        page = self.window.mouse_page
        page.new()
        page.name.setText("Pause vidéo")
        with patch("swift_click.ui.mouse_view.asyncio.sleep", new_callable=AsyncMock), patch(
                "swift_click.ui.mouse_view.mouse_controls.capture", side_effect=OSError("Capture indisponible")):
            asyncio.run(page.capture_point())
        self.assertTrue(page.edit.isVisible())
        self.assertEqual(page.name.text(), "Pause vidéo")
        self.assertTrue(page.capture.isEnabled())
        self.assertIn("Capture indisponible", page.note.text())
        self.assertFalse(self.window.controller.input_suspended)
        self.assertEqual(self.window.controller.config["positions"], {})

    def test_quick_unassigned_press_is_still_visible_after_release(self):
        async def receive_tap():
            controller = self.window.controller
            controller.connected = True
            controller.queue.put_nowait(bytes.fromhex("23 08 ef ff ff ff 0f"))
            controller.queue.put_nowait(bytes.fromhex("23 08 ff ff ff ff 0f"))
            receiver = asyncio.create_task(controller.receive())
            await asyncio.sleep(0)
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)
            controller.router.reset()
        asyncio.run(receive_tap())
        self.window.refresh()
        self.assertEqual(self.window.controller.status()["pressed"], [])
        self.assertEqual(self.window.received_buttons.text(), "Last button received · A")
        self.window.controller.connected = False
        self.window.refresh()
        self.assertIn("waiting for a connection", self.window.received_buttons.text())

    def test_stopping_mywhoosh_keeps_bluetooth_independent(self):
        self.window.controller.stop=AsyncMock()
        asyncio.run(self.window.stop_link())
        self.window.controller.stop.assert_not_awaited()

    def test_position_capture_rename_and_delete_updates_binding(self):
        show_page(self.window, PAGE_MOUSE)
        page = self.window.mouse_page
        page.new()
        page.name.setText("YouTube")
        with patch("swift_click.ui.mouse_view.asyncio.sleep", new_callable=AsyncMock), patch("swift_click.ui.mouse_view.mouse_controls.capture", return_value=point()):
            asyncio.run(page.capture_point())
        self.assertFalse(self.window.controller.input_suspended)
        self.assertEqual(self.window.controller.config["positions"], {})
        self.assertTrue(page.save_name.isEnabled())
        page.commit_name()
        self.assertFalse(page.edit.isVisible())
        ident = page.current_id()
        field = self.window.bindings["a","short"]
        field.set_action({"action":"mouse_position","position_id":ident})
        self.assertTrue(self.window.save_bindings())
        page.edit_selected()
        page.name.setText("Ignorer")
        page.commit_name()
        self.assertEqual(field.full_text,"Ignorer")
        self.assertEqual(self.window.controller.config["buttons"]["a"]["short"]["position_id"],ident)
        with patch("swift_click.ui.mouse_view.confirm_dialog",return_value=True) as confirm:
            page.remove()
        self.assertIn("A · Simple",confirm.call_args.args[2])
        saved = Controller(Shifter()).config
        self.assertEqual(saved["positions"],{})
        self.assertEqual(saved["buttons"]["a"]["short"],"none")

    def test_position_and_button_have_separate_explicit_save_steps(self):
        from swift_click.ui.controls import CountdownOverlay
        show_page(self.window, PAGE_BUTTONS)
        field = self.window.bindings["a", "short"]
        field.click()
        self.window.editor.create_position()
        page = self.window.mouse_page
        page.name.setText("Pause video")
        with patch("swift_click.ui.mouse_view.asyncio.sleep",new_callable=AsyncMock) as sleep, \
             patch.object(CountdownOverlay,"set_remaining",autospec=True) as count, \
             patch("swift_click.ui.mouse_view.mouse_controls.capture",return_value=point("Pause video")):
            asyncio.run(page.capture_point())
        self.assertEqual([c.args[1] for c in count.call_args_list], [3,2,1])
        self.assertEqual([c.args for c in sleep.await_args_list], [(1,),(1,),(1,),(.08,)])
        self.assertIsNone(page.countdown_overlay)
        self.assertTrue(page.save_name.isEnabled())
        self.assertEqual(self.window.controller.config["positions"],{})
        page.save_name.click()
        self.assertEqual(self.window.pages.currentIndex(),PAGE_BUTTONS)
        self.assertEqual(self.window.editor.settings.currentIndex(),1)
        self.assertEqual(self.window.controller.config["buttons"]["a"]["short"],"junction_right")  # still the default
        self.assertTrue(self.window.editor.save_button.isEnabled())
        self.window.editor.save_button.click()
        self.assertEqual(self.window.editor.settings.currentIndex(),0)
        binding = self.window.controller.config["buttons"]["a"]["short"]
        self.assertEqual(binding["action"],"mouse_position")
        self.assertEqual(self.window.controller.config["positions"][binding["position_id"]]["name"],"Pause video")

    def test_confirmation_is_readable_with_a_dark_system_palette(self):
        from PySide6.QtWidgets import QLabel, QMessageBox

        from swift_click.ui.controls import message_box
        box = message_box(self.window,"Keep awake","The secondary firmware slot can be erased.",question=True)
        dark = QPalette()
        dark.setColor(QPalette.ColorRole.Window,QColor("#202020"))
        dark.setColor(QPalette.ColorRole.WindowText,QColor("#fafafa"))
        box.setPalette(dark)
        box.show()
        self.qt.processEvents()
        self.assertTrue(box.testOption(QMessageBox.Option.DontUseNativeDialog))
        self.assertEqual(box.icon(),QMessageBox.Icon.NoIcon)
        self.assertEqual(box.grab().toImage().pixelColor(10,10).name(),"#ffffff")
        text = box.findChild(QLabel,"qt_msgbox_informativelabel")
        from swift_click.ui.theme import color
        self.assertEqual(text.palette().color(QPalette.ColorRole.WindowText).name(), color("muted"))
        self.assertTrue(text.text())
        box.hide()
        box.deleteLater()

    def test_list_focus_has_no_inner_rectangle_or_inline_editor(self):
        from PySide6.QtWidgets import QLineEdit
        page = self.window.mouse_page
        self.window.controller.config["positions"] = {"sample":point("Target")}
        page.reload("sample")
        show_page(self.window,PAGE_MOUSE)
        self.window.nav[2].setFocus(Qt.FocusReason.OtherFocusReason)
        self.qt.processEvents()
        before = page.list.grab().toImage()
        page.list.setFocus(Qt.FocusReason.TabFocusReason)
        self.qt.processEvents()
        self.assertEqual(page.list.grab().toImage(),before)
        QTest.mouseDClick(page.list.viewport(),Qt.MouseButton.LeftButton,
                          pos=page.list.visualItemRect(page.list.item(0)).center())
        self.assertEqual(page.list.findChildren(QLineEdit),[])

    def test_cancelling_a_recapture_preserves_the_saved_point(self):
        page = self.window.mouse_page
        original = point("Target")
        self.window.controller.config["positions"] = {"existing":original}
        page.reload("existing")
        show_page(self.window,PAGE_MOUSE)
        page.edit_selected()
        replacement = point("Target")
        replacement["x"] = 250
        with patch("swift_click.ui.mouse_view.asyncio.sleep",new_callable=AsyncMock), \
             patch("swift_click.ui.mouse_view.mouse_controls.capture",return_value=replacement):
            asyncio.run(page.capture_point())
        self.assertEqual(page.draft["x"],250)
        self.assertEqual(self.window.controller.config["positions"]["existing"]["x"],80)
        page.cancel()
        self.assertEqual(self.window.controller.config["positions"]["existing"],original)
        self.assertFalse(page.edit.isVisible())
        self.assertIsNone(page.draft)

    def test_cancelled_countdown_cleans_overlay_and_restores_controller_input(self):
        show_page(self.window,PAGE_MOUSE)
        page = self.window.mouse_page
        page.new()
        page.name.setText("Target")
        with patch("swift_click.ui.mouse_view.asyncio.sleep",new_callable=AsyncMock,side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(page.capture_point())
        self.assertIsNone(page.countdown_overlay)
        self.assertFalse(self.window.controller.input_suspended)
        self.assertFalse(page.capturing)
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.controller.config["positions"],{})
