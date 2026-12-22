"""The button editor shows every action name whole, at the minimum width and wider, in both languages."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from swift_click.app import STYLE, MainWindow
from swift_click.core.i18n import set_language, tr
from swift_click.core.settings import ACTIONS, ASSIGNABLE
from swift_click.ui.desktop import PAGE_BUTTONS, show_page

VIEWS = (("click", "click_v2_right", "buttons"), ("click", "click_v1", "buttons"), ("click", "click_v2_pair", "buttons"),
         ("di2", "click_v2_right", "buttons"), ("di2", "click_v2_right", "dfly"))
FIXED = [action for action in ASSIGNABLE if action not in ("mouse_position", "routine", "key_shortcut", "switch_windows")]


class EditorLayoutTests(unittest.TestCase):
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
        self.window.preferences.setValue("updates/automatic", False)
        self.window.update_consent.hide()
        self.window.show()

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

    def show_view(self, view, language, width, height=740):
        w = self.window
        w.change_language(language)
        w.resize(width, height)
        show_page(w, PAGE_BUTTONS)
        w.editor.apply_view(*view)
        self.settle()

    def settle(self):
        for _ in range(4):
            self.qt.processEvents()

    def assign_everywhere(self, action):
        w = self.window
        for (key, kind), field in w.bindings.items():
            w.controller.config["enabled"][key][kind] = True
            field.set_action(action)
        w.editor.refresh_enabled()
        self.settle()

    def elided(self, view):
        """Shown fields whose text lost words: a label may wrap on two lines but never be cut."""
        editor, cut = self.window.editor, []
        for key in editor.keys:
            card = editor.cards[key]
            self.assertTrue(card.isVisibleTo(editor), key)
            self.assertLessEqual(card.geometry().right(), editor.width(), (key, view))
            for kind in ("short", "double", "long", "hold"):
                field = self.window.bindings[key, kind]
                if field.isVisibleTo(editor) and field.text().replace("\n", " ") != field.full_text:
                    cut.append((key, kind, field.text(), field.width()))
        return cut

    def test_default_assignments_show_cards_around_the_picture(self):
        for language in ("en", "fr"):
            for width in (940, 1100, 1400):
                for view in VIEWS:
                    with self.subTest(language=language, width=width, view=view):
                        self.show_view(view, language, width)
                        self.assertEqual(self.window.editor.mode, "around")
                        self.assertEqual(self.elided(view), [])

    def test_assigned_labels_are_never_elided(self):
        longest = {}
        for language in ("en", "fr"):
            self.window.change_language(language)
            metrics = self.window.bindings["y", "short"].fontMetrics()
            longest[language] = max(FIXED, key=lambda a: metrics.horizontalAdvance(tr(ACTIONS[a][1])))
        for language in ("en", "fr"):
            # The default window width and wider; narrower, a cut name keeps its tooltip.
            for width in (1040, 1400):
                for view in VIEWS:
                    with self.subTest(language=language, width=width, view=view):
                        self.show_view(view, language, width)
                        self.assign_everywhere(longest[language])
                        self.assertEqual(self.window.editor.mode, "around")
                        self.assertEqual(self.elided(view), [])

    def test_cards_stay_around_the_picture_whatever_the_labels_and_the_width(self):
        w = self.window
        self.show_view(("di2", "click_v2_right", "buttons"), "fr", 760)
        self.assertEqual(w.editor.mode, "around")
        self.assign_everywhere("intensity_up")
        self.assertEqual(w.editor.mode, "around")
        # Left-hand cards on the left of the levers, right-hand cards on their right.
        picture = w.editor.di2_image.geometry()
        for key in w.editor.keys:
            card = w.editor.cards[key].geometry()
            if key.startswith("di2_left"):
                self.assertLessEqual(card.right(), picture.left(), key)
            else:
                self.assertGreaterEqual(card.left(), picture.right(), key)
        # A cut name keeps its whole text in the field's tooltip.
        for (key, kind), field in w.bindings.items():
            if key in w.editor.keys and field.isVisibleTo(w.editor) and field.text().replace("\n", " ") != field.full_text:
                self.assertEqual(field.toolTip(), field.full_text)

    def test_the_narrowest_window_shows_every_view_whole(self):
        w = self.window
        scroll = w.pages.widget(PAGE_BUTTONS)
        for view in VIEWS:
            for language in ("en", "fr"):
                with self.subTest(view=view, language=language):
                    self.show_view(view, language, 760)
                    self.settle()
                    # A page wider than its scroll area would be cut on the right, with no scroll bar.
                    self.assertLessEqual(scroll.widget().width(), scroll.viewport().width())
                    # Cards a row apart never touch.
                    shown = sorted((w.editor.cards[key].geometry() for key in w.editor.keys), key=lambda r: (r.x(), r.y()))
                    for upper, lower in zip(shown, shown[1:]):
                        if upper.x() == lower.x():
                            self.assertGreater(lower.top(), upper.bottom() + 1, view)


if __name__ == "__main__":
    unittest.main()
