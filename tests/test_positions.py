import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

from swift_click.system import mouse_controls as mouse
from swift_click.ble.controller import Controller
from swift_click.core.settings import DEFAULT, validate


def point(name="YouTube"):
    return {"name":name,"x":80,"y":60,
            "screen":{"device":"screen-2","identity":"physical-id","width":1920,"height":1080,"dpi_x":144,"dpi_y":144}}


class PositionTests(unittest.TestCase):
    def test_absolute_coordinates_round_trip_to_the_same_physical_pixel(self):
        for origin in (-1920, 0, 1920):
            for extent in (1080, 1920, 3840, 7680, 15360):
                for offset in (0, 1, 100, extent // 2, extent - 2, extent - 1):
                    encoded = mouse.absolute_axis(origin + offset, origin, extent)
                    self.assertGreaterEqual(encoded, 1)
                    self.assertLessEqual(encoded, 65535)
                    self.assertEqual(origin + encoded * extent // 65536, origin + offset)

#    def test_old_config_backed_up_and_migrated_once(self):
#        with tempfile.TemporaryDirectory() as folder, patch("swift_click.ble.controller.CONFIG",Path(folder)/"controller.json"):
#            path = Path(folder)/"controller.json"
#            raw = json.dumps({"address":"kept","auto_connect":False,"buttons":{"y":{"short":"shift_up","long":"seek_forward"}}})
#            path.write_text(raw)
#            original = Controller(Mock())
#            self.assertEqual(original.config["address"],"kept")
#            self.assertEqual(path.with_name("controller.pre-v2.json").read_text(),raw)
#            original.config["buttons"]["y"]["short"] = "mouse_click"
#            original.save(original.config)
#            self.assertEqual(Controller(Mock()).config["buttons"]["y"]["short"],"mouse_click")
#            self.assertEqual(path.with_name("controller.pre-v2.json").read_text(),raw)

    def test_hold_rejects_clicks_gears_and_tracks(self):
        for action in ("mouse_click","mouse_position","shift_up","media_next","media_play_pause"):
            config = copy.deepcopy(DEFAULT)
            config["buttons"]["a"]["hold"] = action
            with self.assertRaises(ValueError):
                validate(config)

    def test_reference_survives_rename_and_rejects_missing_position(self):
        config = copy.deepcopy(DEFAULT)
        ident = str(uuid.uuid4())
        config["positions"][ident] = point()
        config["buttons"]["a"]["short"] = {"action":"mouse_position","position_id":ident}
        config["positions"][ident]["name"] = "Autre nom"
        self.assertEqual(validate(config)["buttons"]["a"]["short"]["position_id"],ident)
        del config["positions"][ident]
        with self.assertRaises(ValueError):
            validate(config)

    def test_negative_monitor_origin_and_configuration_change(self):
        screen = dict(point()["screen"],left=-1920,top=-200)
        with patch("swift_click.system.mouse_controls.screens",return_value=[screen]),patch("swift_click.system.mouse_controls.position",return_value=(-1840,-140)):
            captured = mouse.capture("YouTube")
            self.assertEqual((captured["x"],captured["y"]),(80,60))
            self.assertEqual(mouse.resolve(captured),(-1840,-140))
            # Another scale on the same monitor: the position stays where it was.
            screen["dpi_x"] = 96
            self.assertEqual(mouse.resolve(captured),(-1840,-140))
            # Another monitor altogether: the position must be captured again.
            screen.update(identity="other-monitor", device="screen-9")
            with self.assertRaisesRegex(RuntimeError,"needs updating"):
                mouse.resolve(captured)
        with patch("swift_click.system.mouse_controls.screens",return_value=[]):
            with self.assertRaisesRegex(RuntimeError,"needs updating"):
                mouse.resolve(point())

    def test_renamed_or_resized_display_keeps_the_position_in_proportion(self):
        saved = point()  # 80, 60 on a 1920 x 1080 display named screen-2
        renamed = dict(saved["screen"], device="screen-1", left=0, top=0)
        self.assertEqual(mouse.on_screen(saved, [renamed]), (80, 60))
        larger = dict(renamed, width=3840, height=2160, dpi_x=192, dpi_y=192, left=100, top=0)
        self.assertEqual(mouse.on_screen(saved, [larger]), (260, 120))
        # Two displays with the same identity cannot be told apart: no guess.
        with self.assertRaisesRegex(RuntimeError, "needs updating"):
            mouse.on_screen(saved, [renamed, dict(renamed, device="screen-3", left=1920)])

    def test_position_follows_the_window_it_was_captured_on(self):
        saved = dict(point(), window={"path": "C:/Games/TPVirtual.exe", "title": "TPV"},
                     anchor={"dx": 200, "dy": 100, "w": 1000, "h": 500, "fx": .2, "fy": .2})
        validate(dict(copy.deepcopy(DEFAULT), positions={str(uuid.uuid4()): saved}))
        with patch.object(mouse, "window_locator", return_value=(300, 50, 1000, 500)):
            self.assertEqual(mouse.resolve(saved), (500, 150))  # moved: same pixel inside it
        with patch.object(mouse, "window_locator", return_value=(0, 0, 2000, 1000)):
            self.assertEqual(mouse.resolve(saved), (400, 200))  # resized: same place in proportion
        screen = dict(saved["screen"], left=0, top=0)
        with patch.object(mouse, "window_locator", return_value=None), \
                patch("swift_click.system.mouse_controls.screens", return_value=[screen]):
            self.assertEqual(mouse.resolve(saved), (80, 60))  # window closed: back to the display
        broken = dict(saved, anchor=dict(saved["anchor"], fx=1.5))
        with self.assertRaises(ValueError):
            validate(dict(copy.deepcopy(DEFAULT), positions={str(uuid.uuid4()): broken}))

    @patch("swift_click.system.mouse_controls.sys.platform", "win32")
    def test_cursor_restored_but_physical_movement_respected(self):
        api = Mock()
        api.GetAsyncKeyState.return_value = 0
        watcher = Mock(moves=10)
        for moved in (False,True):
            cursor = [20,30]
            moves,events = [],[]
            def move(target):
                cursor[:] = target
                moves.append(tuple(target))
            def send(flags):
                events.append(flags)
                if moved and flags == 4:
                    watcher.moves += 1
                    cursor[:] = [300,300]
            with patch("swift_click.system.mouse_controls.user_api",return_value=api), \
                 patch("swift_click.system.mouse_controls.PhysicalMouse",return_value=watcher), \
                 patch("swift_click.system.mouse_controls.position",side_effect=lambda:tuple(cursor)), \
                 patch("swift_click.system.mouse_controls.resolve",return_value=(80,60)), \
                 patch("swift_click.system.mouse_controls.move_to",side_effect=move), \
                 patch("swift_click.system.mouse_controls.send_mouse",side_effect=send):
                mouse.click(point())
            self.assertEqual(events,[2,4])
            self.assertEqual(moves,[(80,60)] if moved else [(80,60),(20,30)])

    @patch("swift_click.system.mouse_controls.sys.platform", "win32")
    def test_cancelled_input_does_not_move_or_click(self):
        import threading
        stopped = threading.Event()
        stopped.set()
        with patch("swift_click.system.mouse_controls.user_api",return_value=Mock()), \
             patch("swift_click.system.mouse_controls.send_mouse") as send, patch("swift_click.system.mouse_controls.move_to") as move:
            mouse.click(point(),stopped)
            send.assert_not_called()
            move.assert_not_called()
