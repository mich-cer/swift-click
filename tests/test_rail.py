"""The side rail, the folded rail, the green connection cards and the Controller page choice."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from swift_click.app import STYLE, MainWindow
from swift_click.core.i18n import set_language, tr
from swift_click.core.settings import CURRENT_SCHEMA, DEFAULT
from swift_click.ui.desktop import (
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
from swift_click.ui.rail import COMPACT_BELOW, COMPACT_WIDTH, RAIL_WIDTH

TOP_LEVEL_KEYS = {"schema", "address", "left_address", "model", "preferred_model", "idle_recovery_s", "devices", "di2", "buttons",
                  "enabled", "positions", "windows", "window_roles", "routines", "timings", "navigation", "capture",
                  "profiles", "profile"}


class RailTests(unittest.TestCase):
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
        self.env = patch.dict(os.environ, {"SWIFT_CLICK_DATA_DIR": self.temp.name})
        self.env.start()
        self.config = patch("swift_click.ble.controller.CONFIG", Path(self.temp.name) / "controller.json")
        self.config.start()
        self.window = MainWindow(auto_start=False)
        self.window.timer.stop()
        self.window.show()
        self.qt.processEvents()

    def tearDown(self):
        set_language("en")
        self.window.closing = True
        if self.window.tray:
            self.window.tray.hide()
        self.window.hide()
        self.window.deleteLater()
        self.qt.processEvents()
        self.config.stop()
        self.env.stop()
        self.temp.cleanup()

    def resize(self, width, height=740):
        self.window.resize(width, height)
        self.qt.processEvents()

    # Navigation

    def test_rail_replaces_the_top_tabs_and_the_dashboard(self):
        w = self.window
        self.assertFalse(hasattr(w, "subnav"))
        self.assertFalse(hasattr(w, "dashboard_states"))
        self.assertEqual(w.pages.count(), 8)
        groups = [[w.nav[p].name for p in group]
                  for group in ((PAGE_CONTROLLER, PAGE_RIDING_APP, PAGE_BUTTONS),
                                (PAGE_MOUSE, PAGE_WINDOWS, PAGE_ROUTINES), (PAGE_SETTINGS, PAGE_HELP))]
        self.assertEqual(groups, [["Controller", "Riding app", "Buttons"],
                                  ["Mouse positions", "Applications and media", "Routines"],
                                  ["Settings", "Help"]])
        self.assertEqual([c.text() for c in w.rail.captions], ["My actions"])

    def test_current_page_is_the_checked_rail_entry(self):
        w = self.window
        for page in w.nav:
            show_page(w, page)
            self.assertEqual([p for p, button in w.nav.items() if button.isChecked()], [page])

    def test_each_page_in_both_languages_names_itself_like_its_rail_entry(self):
        w = self.window
        french = {PAGE_CONTROLLER: "Manette", PAGE_RIDING_APP: "Appli vélo", PAGE_BUTTONS: "Boutons",
                  PAGE_SETTINGS: "Paramètres", PAGE_HELP: "Aide"}
        w.change_language("fr")
        for page, name in french.items():
            self.assertEqual(w.nav[page].text(), name)
        self.assertEqual(w.rail.captions[0].text(), "Mes actions")

    # Folding

    def test_rail_folds_to_icons_under_900_px_and_unfolds_above(self):
        w = self.window
        self.resize(COMPACT_BELOW)
        self.assertFalse(w.rail.compact)
        self.assertEqual(w.rail.width(), RAIL_WIDTH)
        self.assertEqual(w.nav[PAGE_BUTTONS].text(), "Buttons")
        self.resize(COMPACT_BELOW - 1)
        self.assertTrue(w.rail.compact)
        self.assertEqual(w.rail.width(), COMPACT_WIDTH)
        for page, button in w.nav.items():
            self.assertEqual(button.text(), "")
            self.assertEqual(button.toolTip(), button.name)
            self.assertFalse(button.icon().isNull())
        self.assertFalse(w.rail.captions[0].isVisibleTo(w))
        self.assertFalse(w.version_label.isVisibleTo(w))
        self.assertFalse(w.command_status.isVisibleTo(w))
        self.assertEqual(w.session_button.text(), "")
        self.assertEqual(w.session_button.toolTip().split("\n")[0], "Start session")
        self.resize(COMPACT_BELOW + 100)
        self.assertFalse(w.rail.compact)
        self.assertEqual(w.nav[PAGE_BUTTONS].text(), "Buttons")
        self.assertEqual(w.session_button.text(), "Start session")

    def test_folded_rail_tooltips_follow_the_language(self):
        w = self.window
        self.resize(800)
        w.change_language("fr")
        self.assertEqual(w.nav[PAGE_CONTROLLER].toolTip(), "Manette")
        self.assertEqual(w.session_button.toolTip().split("\n")[0], "Démarrer la séance")
        w.change_language("en")
        self.assertEqual(w.nav[PAGE_CONTROLLER].toolTip(), "Controller")

    def test_every_page_fits_the_minimum_width(self):
        w = self.window
        self.assertEqual(w.minimumWidth(), 760)
        self.resize(760, 620)
        for page in w.nav:
            show_page(w, page)
            self.qt.processEvents()
            current = w.pages.currentWidget()
            scroll = getattr(current, "horizontalScrollBar", None)
            if scroll is not None:
                self.assertEqual(scroll().maximum(), 0, f"page {page} scrolls sideways at 760 px")

    def test_french_names_fit_the_rail(self):
        w = self.window
        w.change_language("fr")
        self.qt.processEvents()
        for button in w.nav.values():
            self.assertLessEqual(button.sizeHint().width(), button.width(), button.text())
            self.assertFalse(button.text().endswith("…"))

    def test_rail_settles_while_the_window_is_idle(self):
        w = self.window
        for width in (760, 900, 1300):
            self.resize(width)
            QTest.qWait(30)
        self.assertEqual(w.pages.currentIndex(), PAGE_CONTROLLER)

    # Session and connection cards

    def test_session_button_is_start_then_stop(self):
        w = self.window
        self.assertEqual(w.session_button.text(), "Start session")
        self.assertEqual(w.session_button.objectName(), "primary")
        w.controller.connected = True
        w.refresh()
        self.assertEqual(w.session_button.text(), "Stop session")
        self.assertNotEqual(w.session_button.objectName(), "primary")
        with patch.object(w.controller, "stop_click", new_callable=AsyncMock) as stop, \
             patch.object(w, "stop_link", new_callable=AsyncMock) as link:
            import asyncio

            async def press():
                w.session_button.click()
                await asyncio.gather(*w.jobs)
            asyncio.run(press())
            stop.assert_awaited_once()
            link.assert_awaited_once()
        w.controller.connected = False
        w.refresh()
        self.assertEqual(w.session_button.text(), "Start session")

    def test_controller_card_turns_green_while_connected(self):
        w = self.window
        w.refresh()
        self.assertFalse(w.click_card.property("live"))
        self.assertFalse(w.rail.rows["click"].property("live"))
        self.assertEqual(w.connect_button.text(), "Connect")
        w.controller.connected = True
        w.refresh()
        self.assertTrue(w.click_card.property("live"))
        self.assertTrue(w.rail.rows["click"].property("live"))
        self.assertTrue(w.click_photo.property("live"))
        self.assertFalse(w.click_photo.image.dim)
        self.assertEqual(w.connect_button.text(), "Disconnect")
        self.assertEqual(w.rail.rows["click"].state, "Connected")
        w.controller.connected = False
        w.refresh()
        self.assertFalse(w.click_card.property("live"))
        self.assertTrue(w.click_photo.image.dim)

    def test_controller_photo_follows_the_model(self):
        w = self.window
        self.assertEqual(w.click_photo.image.accessibleName(), "Right-hand Zwift Click V2 controller")
        controller = w.controller
        controller.save(dict(copy.deepcopy(controller.config), model="click_v1"))
        w.refresh()
        self.assertEqual(w.click_photo.image.accessibleName(), "Zwift Click V1 controller")
        self.assertEqual(w.model_title.text(), "Zwift Click V1")

    def test_di2_card_turns_green_with_the_same_rule(self):
        w = self.window
        w.devices_choice.choose(w.devices_choice.findData("both"))
        w.refresh()
        self.assertFalse(w.di2_card.property("live"))
        w.controller.di2.connected = True
        try:
            w.refresh()
            self.assertTrue(w.di2_card.property("live"))
            self.assertTrue(w.rail.rows["di2"].property("live"))
            self.assertEqual(w.di2_connect.text(), "Disconnect")
            # A controller still searching keeps the session waiting.
            self.assertFalse(w.rail.state.property("live"))
        finally:
            w.controller.di2.connected = False
            w.refresh()
        self.assertFalse(w.di2_card.property("live"))

    def test_riding_app_card_turns_green_when_an_app_is_connected(self):
        w = self.window
        w.refresh()
        self.assertFalse(w.app_card.property("live"))
        with patch("swift_click.ui.app_link.connected_apps",
                   return_value=[{"id": "mywhoosh", "name": "MyWhoosh", "version": "5.7.0", "buttons": []}]):
            w.refresh()
            self.assertTrue(w.app_card.property("live"))
            self.assertTrue(w.rail.rows["app"].property("live"))
        w.refresh()
        self.assertFalse(w.app_card.property("live"))

    def test_rail_rows_follow_the_controllers_in_use(self):
        w = self.window
        shown = lambda key: w.rail.rows[key].isVisibleTo(w)
        self.assertEqual((shown("click"), shown("di2"), shown("app")), (True, False, True))
        w.devices_choice.choose(w.devices_choice.findData("di2"))
        self.assertEqual((shown("click"), shown("di2")), (False, True))
        w.devices_choice.choose(w.devices_choice.findData("both"))
        self.assertEqual((shown("click"), shown("di2")), (True, True))

    # Controller page choice

    def test_controller_choice_chips_show_the_matching_cards(self):
        w = self.window
        show_page(w, PAGE_CONTROLLER)
        self.assertEqual([w.devices_choice.itemData(i) for i in range(w.devices_choice.count())],
                         ["click", "di2", "both"])
        self.assertEqual([w.devices_choice.itemText(i) for i in range(w.devices_choice.count())],
                         ["Zwift Click", "Shimano Di2", "Both"])
        visible = lambda widget: widget.isVisibleTo(w)
        self.assertEqual((visible(w.click_card), visible(w.click_settings_button), visible(w.di2_card)), (True, True, False))
        w.devices_choice.choose(w.devices_choice.findData("di2"))
        self.assertEqual((visible(w.click_card), visible(w.click_settings_button), visible(w.di2_card)), (False, False, True))
        w.devices_choice.choose(w.devices_choice.findData("both"))
        self.assertEqual((visible(w.click_card), visible(w.di2_card)), (True, True))
        # The Click card comes first, the Di2 card below it.
        self.assertLess(w.click_card.mapTo(w, w.click_card.rect().topLeft()).y(),
                        w.di2_card.mapTo(w, w.di2_card.rect().topLeft()).y())
        self.assertEqual(w.controller.config["devices"], "both")

    def test_settings_button_opens_the_model_and_forget_controls_in_the_card(self):
        w = self.window
        show_page(w, PAGE_CONTROLLER)
        self.assertFalse(w.model_choice.isVisibleTo(w))
        self.assertFalse(w.forget_button.isVisibleTo(w))
        w.click_settings_button.click()
        self.assertTrue(w.click_settings_button.isChecked())
        self.assertTrue(w.click_card.isAncestorOf(w.model_choice))
        self.assertTrue(w.model_choice.isVisibleTo(w))
        self.assertTrue(w.forget_button.isVisibleTo(w))
        self.assertEqual(w.forget_button.objectName(), "danger")
        self.assertFalse(w.click_settings_hint.isVisibleTo(w))
        w.controller.connected = True
        w.refresh()
        self.assertFalse(w.model_choice.isEnabled())
        self.assertTrue(w.click_settings_hint.isVisibleTo(w))
        w.controller.connected = False
        w.click_settings_button.click()
        self.assertFalse(w.model_choice.isVisibleTo(w))

    def test_buttons_page_chips_switch_the_editor_only_with_both_controllers(self):
        w = self.window
        show_page(w, PAGE_BUTTONS)
        self.assertFalse(w.buttons_device.isVisibleTo(w))
        w.devices_choice.choose(w.devices_choice.findData("both"))
        self.assertTrue(w.buttons_device.isVisibleTo(w))
        w.buttons_device.choose(w.buttons_device.findData("di2"))
        self.assertTrue(w.editor.cards["di2_left_outer"].isVisibleTo(w.editor))
        w.buttons_device.choose(w.buttons_device.findData("click"))
        self.assertTrue(w.editor.cards["y"].isVisibleTo(w.editor))

    def test_di2_card_and_rail_row_show_the_levers_drawing(self):
        from swift_click.ui.desktop import LeversImage
        w = self.window
        show_page(w, PAGE_CONTROLLER)
        self.assertIsInstance(w.di2_photo.image, LeversImage)
        self.assertEqual(w.di2_photo.size(), w.click_photo.size())
        self.assertTrue(w.di2_photo.image.dim)
        w.controller.di2.connected = True
        w.refresh()
        self.assertFalse(w.di2_photo.image.dim)
        self.assertEqual(w.di2_photo.property("live"), True)
        row = w.rail.rows["di2"]
        # Too small for the drawing, the rail row shows a lever symbol of its own.
        self.assertEqual(row.symbol, "levers")
        self.assertFalse(row.picture.pixmap().isNull())
        self.assertNotEqual(w.rail.rows["click"].symbol, row.symbol)

    def test_rail_shows_no_english_in_french(self):
        import re

        from PySide6.QtWidgets import QAbstractButton, QLabel
        from swift_click.core.i18n import _french, _patterns
        w = self.window
        w.change_language("fr")
        w.controller.connected = True
        w.controller.di2.connected = True
        w.controller.config["devices"] = "both"
        w.service_task = type("Running", (), {"done": lambda self: False})()

        def english(text):
            if text in _french.values():
                return False
            if text in _french and _french[text] != text:
                return True
            return any(pattern.fullmatch(text) and target != text for pattern, _, target in _patterns)
        # The commands the controller reports, then an error raised while sending.
        for command in ("Sent to MyWhoosh", "Sent to the app", "Sent as a keyboard arrow", "Action completed",
                        "Not available in MyWhoosh", "No riding app connected", ""):
            w.controller.last_command = command
            w.refresh()
            self.qt.processEvents()
            found = []
            for widget in w.rail.findChildren(QLabel) + w.rail.findChildren(QAbstractButton):
                if widget.isVisibleTo(w.rail):
                    found += [widget.text(), widget.toolTip(), widget.accessibleName()]
            for row in w.rail.rows.values():
                found += [tr(row.name), tr(row.state)]
            found = [re.sub(r"\s+", " ", text) for text in found if text]
            self.assertEqual([text for text in found if english(text)], [], command)
            for page in (PAGE_CONTROLLER, PAGE_RIDING_APP):
                root = w.pages.widget(page)
                shown = [re.sub(r"\s+", " ", widget.text()) for widget in root.findChildren(QLabel) + root.findChildren(QAbstractButton)
                         if widget.isVisibleTo(root) and widget.text()]
                self.assertEqual([text for text in shown if english(text)], [], (page, command))
            if command:
                self.assertNotEqual(w.command_status.text(), command)

    # Fixes from the integration review

    def test_editor_follows_the_mode_a_wired_di2_really_uses(self):
        from swift_click.core.settings import DI2_BUTTON_KEYS, DI2_CHANNEL_KEYS
        w = self.window
        w.controller.config["devices"] = "di2"
        show_page(w, PAGE_BUTTONS)
        w.refresh()
        self.assertEqual(set(w.editor.keys), set(DI2_BUTTON_KEYS))
        self.assertFalse(w.buttons_note.isVisibleTo(w))
        # The wired fallback answers on D-Fly channels although the setting says buttons.
        w.controller.di2.mode = "dfly"
        w.refresh()
        self.assertEqual(set(w.editor.keys), set(DI2_CHANNEL_KEYS))
        self.assertTrue(w.buttons_note.isVisibleTo(w))
        # Choosing an input again forgets the earlier session's mode.
        from swift_click.ui.devices_view import choose_di2_input
        choose_di2_input(w, "dfly")
        choose_di2_input(w, "buttons")
        self.assertIsNone(w.controller.di2.mode)
        self.assertEqual(set(w.editor.keys), set(DI2_BUTTON_KEYS))

    def test_reset_only_restores_the_view_shown(self):
        from swift_click.core import profiles, riding_app
        DEFAULTS = profiles.defaults(riding_app.current())
        w = self.window
        config = copy.deepcopy(w.controller.config)
        config["devices"] = "di2"
        for key in ("di2_ch1", "di2_right_outer"):
            config["buttons"][key]["short"] = "shift_up"
        w.controller.save(config)
        w.load_bindings()
        show_page(w, PAGE_BUTTONS)
        w.refresh()
        w.restore_assignments()  # the lever switches are shown
        self.assertEqual(w.controller.config["buttons"]["di2_ch1"]["short"], "shift_up")
        self.assertEqual(w.controller.config["buttons"]["di2_right_outer"], DEFAULTS["buttons"]["di2_right_outer"])
        config = copy.deepcopy(w.controller.config)
        config["di2"]["input"] = "dfly"
        config["buttons"]["di2_right_outer"]["short"] = "shift_down"
        w.controller.save(config)
        w.refresh()
        w.restore_assignments()  # now the channels are shown
        self.assertEqual(w.controller.config["buttons"]["di2_ch1"], DEFAULTS["buttons"]["di2_ch1"])
        self.assertEqual(w.controller.config["buttons"]["di2_right_outer"]["short"], "shift_down")

    def test_network_adapter_lives_in_settings_and_the_log_in_help(self):
        w = self.window
        settings, help_page = w.pages.widget(PAGE_SETTINGS), w.pages.widget(PAGE_HELP)
        for owned in (w.network, w.network_refresh):
            self.assertTrue(settings.isAncestorOf(owned))
            self.assertFalse(help_page.isAncestorOf(owned))
        self.assertTrue(help_page.isAncestorOf(w.activity))
        self.assertFalse(settings.isAncestorOf(w.activity))

    def test_folded_rail_keeps_the_command_in_tooltips(self):
        w = self.window
        self.resize(800)
        w.controller.last_command = "Not available in MyWhoosh"
        w.controller.last_command_error = True
        w.refresh()
        self.assertTrue(w.rail.compact)
        self.assertIn("Not available in MyWhoosh", w.rail.session.toolTip())
        self.assertIn("Not available in MyWhoosh", w.rail.session_button.toolTip())
        self.assertEqual(w.rail.last_toast, "Not available in MyWhoosh")
        self.resize(1000)
        w.refresh()
        self.assertEqual(w.rail.session.toolTip(), "")

    def test_start_up_connects_only_the_controllers_in_use(self):
        w = self.window
        config = copy.deepcopy(w.controller.config)
        config["devices"] = "di2"
        config["address"] = "AA:BB:CC:DD:EE:01"
        config["di2"]["address"] = "AA:BB:CC:DD:EE:02"
        w.controller.save(config)
        with patch.object(w, "launch") as launch, patch.object(w, "connect_ble", create=True) as click, \
                patch("swift_click.ui.devices_view.connect_di2") as di2:
            w.connect_devices(saved_only=True)
        click.assert_not_called()
        di2.assert_called_once()
        launch.assert_called_once()
        config["devices"] = "click"
        w.controller.save(config)
        with patch.object(w, "launch"), patch.object(w, "connect_ble") as click, \
                patch("swift_click.ui.devices_view.connect_di2") as di2:
            w.connect_devices(saved_only=True)
        click.assert_called_once()
        di2.assert_not_called()
        # Nothing saved for a controller: nothing to reconnect at start-up.
        config["devices"] = "both"
        config["address"] = ""
        w.controller.save(config)
        with patch.object(w, "launch"), patch.object(w, "connect_ble") as click, \
                patch("swift_click.ui.devices_view.connect_di2") as di2:
            w.connect_devices(saved_only=True)
        click.assert_not_called()
        di2.assert_called_once()

    def test_no_satellite_card(self):
        w = self.window
        config = copy.deepcopy(w.controller.config)
        config["devices"] = "di2"
        w.controller.save(config)
        show_page(w, PAGE_BUTTONS)
        w.refresh()
        self.assertEqual(len(w.editor.keys), 6)
        self.assertFalse(any(key.endswith("_sat") for key in w.editor.keys))

    def test_di2_status_and_log_lines_are_translated(self):
        set_language("fr")
        for text in ("Ready · click Connect", "Di2 · disconnected after 12 s · reconnecting",
                     "Di2 · button mode on, firmware unknown · shifting resumes when Swift Click disconnects",
                     "Di2 · D-Fly channels, firmware unknown", "Di2 · paired",
                     "The Di2 disconnected during the login · retrying",
                     "Di2 · wired system: its presses come through D-Fly channels only"):
            translated = tr(text)
            self.assertNotEqual(translated, text, text)
            for word in ("reconnecting", "unknown", "click Connect", "disconnected"):
                self.assertNotIn(word, translated, text)

    def test_both_controller_cards_are_built_alike_and_nothing_folds_under_them(self):
        from swift_click.ui.card_parts import CardFooter, CardTray, GuideDrawer
        w = self.window
        w.devices_choice.choose(w.devices_choice.findData("both"))
        for surface, guide, settings, connect in ((w.click_card, w.click_guide_button, w.click_settings_button,
                                                   w.connect_button),
                                                  (w.di2_card, w.di2_guide_button, w.di2_settings_button,
                                                   w.di2_connect)):
            for button in (guide, settings, connect):
                self.assertTrue(surface.isAncestorOf(button))
            self.assertEqual(guide.objectName(), settings.objectName())
            self.assertEqual(guide.size(), settings.size())
            self.assertEqual(len(surface.findChildren(CardTray)), 1)
            self.assertEqual(len(surface.findChildren(CardFooter)), 1)
        self.assertEqual(w.click_guide_button.size(), w.di2_guide_button.size())
        # The guides live in the panels beside the pages, never in a card.
        self.assertEqual(len(w.findChildren(GuideDrawer)), 2)
        for guide in (w.controller_guide, w.game_guide, w.di2_guide, w.dfly_guide, w.tpv_guide):
            self.assertTrue(w.controller_guides.isAncestorOf(guide) or w.app_guides.isAncestorOf(guide))
            self.assertFalse(w.click_card.isAncestorOf(guide) or w.di2_card.isAncestorOf(guide))

    def test_di2_guide_button_opens_the_guide_of_the_input_chosen(self):
        w = self.window
        w.devices_choice.choose(w.devices_choice.findData("di2"))
        w.di2_guide_button.click()
        self.assertEqual(w.controller_guides.current, "di2")
        w.di2_input.choose(w.di2_input.findData("dfly"))
        # Choosing D-Fly shows how to set the channels up; the button stays checked on it.
        self.assertEqual(w.controller_guides.current, "dfly")
        self.assertTrue(w.di2_guide_button.isChecked())
        w.di2_input.choose(w.di2_input.findData("buttons"))
        self.assertEqual(w.controller_guides.current, "di2")
        # A controller no longer in use takes its guide with it.
        w.devices_choice.choose(w.devices_choice.findData("click"))
        self.assertIsNone(w.controller_guides.current)
        self.assertFalse(w.controller_guides.isVisibleTo(w))

    # Riding app page

    def test_riding_app_page_asks_which_app_and_shows_mywhoosh_options_only_for_it(self):
        w = self.window
        show_page(w, PAGE_RIDING_APP)
        self.assertEqual([w.service_choice.itemData(i) for i in range(w.service_choice.count())],
                         ["mywhoosh", "incyclist", "tpv"])
        w.refresh()
        self.assertFalse(w.mywhoosh_options.isHidden())
        w.app_guide_button.click()
        self.assertEqual(w.app_guides.current, "mywhoosh")
        self.assertEqual(w.open_game_button.text(), "Open MyWhoosh")
        w.service_choice.choose(w.service_choice.findData("tpv"))
        self.assertTrue(w.mywhoosh_options.isHidden())
        # The same buttons for both apps, named after the one chosen.
        self.assertTrue(w.open_game_button.isVisibleTo(w))
        self.assertEqual(w.open_game_button.text(), "Open TPV")
        self.assertEqual(w.app_title.text(), "TPV")
        # The open guide follows the app chosen.
        self.assertEqual(w.app_guides.current, "tpv")
        self.assertTrue(w.tpv_guide.isVisibleTo(w))
        self.assertFalse(w.game_guide.isVisibleTo(w))

    def test_restore_link_button_shows_only_when_the_link_is_in_error(self):
        w = self.window
        show_page(w, PAGE_RIDING_APP)
        w.refresh()
        self.assertFalse(w.recover_button.isVisibleTo(w))
        w.link_failures = 2
        w.refresh()
        self.assertTrue(w.recover_button.isVisibleTo(w))
        w.link_failures = 0
        w.refresh()

    # Settings and Help

    def test_settings_hold_preferences_riding_app_options_capture_backup_and_updates(self):
        w = self.window
        page = w.pages.widget(PAGE_SETTINGS)
        for owned in (w.appearance_group.buttons()[0], w.language_select, w.capture_settings, w.route_via,
                      w.route_duration, w.intensity_clicks, w.network, w.update_button, w.automatic_updates):
            self.assertTrue(page.isAncestorOf(owned))
        self.assertFalse(page.isAncestorOf(w.timing_settings))
        self.assertTrue(w.timing_dialog.isAncestorOf(w.timing_settings))
        self.assertTrue(w.pages.widget(PAGE_BUTTONS).isAncestorOf(w.timing_button))
        self.assertFalse(w.pages.widget(PAGE_RIDING_APP).isAncestorOf(w.route_via))

    def test_help_holds_guides_trouble_network_and_about(self):
        w = self.window
        page = w.pages.widget(PAGE_HELP)
        for owned in (w.activity_panel, w.activity, w.report_button, w.donate_button,
                      *w.guide_links.values()):
            self.assertTrue(page.isAncestorOf(owned))

    def test_help_links_open_the_guide_on_its_page(self):
        w = self.window
        show_page(w, PAGE_HELP)
        w.guide_links["mywhoosh"].click()
        self.assertEqual(w.pages.currentIndex(), PAGE_RIDING_APP)
        self.assertEqual(w.app_guides.current, "mywhoosh")
        self.assertTrue(w.app_guide_button.isChecked())
        show_page(w, PAGE_HELP)
        w.guide_links["controller"].click()
        self.assertEqual(w.pages.currentIndex(), PAGE_CONTROLLER)
        self.assertEqual(w.controller_guides.current, "controller")
        self.assertTrue(w.click_guide_button.isChecked())

    # Settings keep their keys: only where they are edited moves

    def test_no_settings_key_changed(self):
        self.assertEqual(CURRENT_SCHEMA, 9)
        self.assertEqual(set(DEFAULT), TOP_LEVEL_KEYS)
        self.assertEqual(set(DEFAULT["navigation"]), {"press_ms", "route_via", "intensity_clicks"})
        self.assertEqual(set(DEFAULT["timings"]), {"double_ms", "long_ms", "hold_ms", "volume_repeat_ms",
                                                   "video_repeat_ms"})

    def test_moved_settings_still_save_under_the_same_keys(self):
        w = self.window
        before = copy.deepcopy(w.controller.config)
        w.route_via.choose(w.route_via.findData("keyboard"))
        w.route_duration.setValue(700)
        w.intensity_clicks.setValue(5)
        from swift_click.ui.navigation_settings import save_navigation
        save_navigation(w)
        saved = json.loads((Path(self.temp.name) / "controller.json").read_text(encoding="utf8"))
        self.assertEqual(saved["navigation"]["route_via"], "keyboard")
        self.assertEqual(saved["navigation"]["press_ms"], 700)
        self.assertEqual(saved["navigation"]["intensity_clicks"], 5)
        self.assertEqual(set(saved), set(before))
        self.assertEqual(saved["schema"], CURRENT_SCHEMA)
        w.timing_settings.fields["double_ms"].setValue(420)
        w.timing_settings.persist()
        saved = json.loads((Path(self.temp.name) / "controller.json").read_text(encoding="utf8"))
        self.assertEqual(saved["timings"]["double_ms"], 420)
        self.assertEqual(set(saved), set(before))

    def test_new_strings_have_a_french_translation(self):
        from swift_click.core import i18n
        for text in ("Which controller do you use?", "Which app do you ride with?", "My actions", "Ready to ride",
                     "Session running", "Start session", "Stop session",
                     "Directions sent by", "Direction key duration", "Gesture timings",
                     "Zwift Click settings", "Shimano Di2 guide", "Disconnect to change these settings.", "TPV guide", "Open {app}",
                     "Also for the other OpenBikeControl apps.", "Activity log", "About Swift Click", "Controller", "Riding app", "Buttons", "Settings", "Help"):
            self.assertIn(text, i18n._french, text)
        set_language("fr")
        self.assertEqual(tr("Gesture timings · double press 300 ms, long press 650 ms"),
                         "Durées des gestes · double appui 300 ms, appui long 650 ms")


if __name__ == "__main__":
    unittest.main()
