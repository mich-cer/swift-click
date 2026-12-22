"""Recognition boundaries, cancellation and migration from the shipped 1.0 format."""
import asyncio
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from swift_click.ble.controller import Controller, PressRouter
from swift_click.core.settings import CURRENT_SCHEMA, DEFAULT, validate


class MigrationTests(unittest.TestCase):
    def test_schema_two_preserves_bindings_connections_and_backup_once(self):
        old = copy.deepcopy(DEFAULT)
        old["schema"] = 2
        old.pop("left_address")
        for key in ("left", "up", "right", "down", "minus",*(k for k in old["buttons"] if k.startswith("di2_"))):
            del old["buttons"][key]
        for mapping in old["buttons"].values():
            del mapping["double"]
        for name in ("enabled","windows","routines"):
            del old[name]
        old.update(address="test-device",auto_connect=False,language="fr")
        old["buttons"]["a"].update(short="shift_up",long="media_next",hold="volume_up")
        with tempfile.TemporaryDirectory() as folder,patch("swift_click.ble.controller.CONFIG",Path(folder)/"controller.json"):
            path = Path(folder)/"controller.json"
            raw = json.dumps(old).encode()
            path.write_bytes(raw)
            controller = Controller(Mock())
            self.assertEqual(controller.config["schema"],CURRENT_SCHEMA)
            self.assertEqual(controller.config["address"],"test-device")
            self.assertEqual(controller.config["language"],"fr")
            self.assertEqual(controller.config["buttons"]["a"]["long"],"media_next")
            self.assertEqual(controller.config["enabled"]["a"],dict(short=True,double=False,long=True,hold=True))
            self.assertEqual(controller.config["enabled"]["y"],dict(short=True,double=False,long=False,hold=False))
            self.assertEqual(path.with_name("controller.pre-v3.json").read_bytes(),raw)
            changed = copy.deepcopy(controller.config)
            changed["enabled"]["a"]["long"] = False
            controller.save(changed)
            reopened = Controller(Mock())
            self.assertFalse(reopened.config["enabled"]["a"]["long"])
            self.assertEqual(reopened.config["buttons"]["a"]["long"],"media_next")
            self.assertEqual(path.with_name("controller.pre-v3.json").read_bytes(),raw)

    def test_deeply_nested_settings_load_defaults_instead_of_crashing(self):
        with tempfile.TemporaryDirectory() as folder, patch("swift_click.ble.controller.CONFIG", Path(folder)/"controller.json"):
            (Path(folder)/"controller.json").write_text("["*100000 + "]"*100000, encoding="utf-8")
            controller = Controller(Mock())
            self.assertIn("could not be read", controller.config_error)
            self.assertEqual(controller.config["schema"], CURRENT_SCHEMA)

    def test_schema_rejects_handles_and_unsafe_hold_actions(self):
        config = copy.deepcopy(DEFAULT)
        config["windows"]["video"] = {"path":"edge.exe","title":"video","handle":123}
        with self.assertRaises(ValueError):
            validate(config)
        for action in ("switch_windows","routine","mouse_click","media_next"):
            config = copy.deepcopy(DEFAULT)
            config["buttons"]["y"]["hold"] = action
            with self.assertRaises(ValueError):
                validate(config)


class GestureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.config = copy.deepcopy(DEFAULT)
        self.config["buttons"]["y"].update(short="shift_up",double="media_next",long="mouse_click",hold="volume_up")
        self.config["enabled"]["y"].update(double=True,long=True,hold=True)
        self.now = 0.
        self.events = []
        async def emit(key,kind,binding,stop):
            self.events.append((kind,binding))
            return True
        self.router = PressRouter(emit,self.config,clock=lambda:self.now)

    async def asyncTearDown(self):
        self.router.reset()
        await asyncio.sleep(0)

    async def press(self, duration=.1):
        await self.router.update({"y"})
        await self.router.update({"y"})
        self.now += duration
        await self.router.update(set())
        await asyncio.sleep(0)

    async def test_double_excludes_simple_even_with_duplicate_notifications(self):
        await self.press()
        self.assertEqual(self.events,[])
        self.now += .3
        await self.press(.649)
        await asyncio.sleep(.32)
        self.assertEqual(self.events,[("double","media_next")])

    async def test_incomplete_double_delivers_simple_after_window(self):
        await self.press()
        async with asyncio.timeout(1):
            while not self.events:
                await asyncio.sleep(.01)
        self.assertEqual(self.events,[("short","shift_up")])

    async def test_late_second_press_is_two_singles(self):
        await self.press()
        self.now += .301
        await self.press()
        async with asyncio.timeout(1):
            while len(self.events) < 2:
                await asyncio.sleep(.01)
        self.assertEqual(self.events,[("short","shift_up")]*2)

    async def test_long_second_press_cancels_first_simple(self):
        await self.press()
        self.now += .2
        await self.press(.650)
        await asyncio.sleep(.32)
        self.assertEqual(self.events,[("long","mouse_click")])

    async def test_disabled_long_and_hold_leave_prolonged_simple(self):
        self.config["enabled"]["y"].update(double=False,long=False,hold=False)
        await self.press(8)
        self.assertEqual(self.events,[("short","shift_up")])

    async def test_disabled_long_falls_back_before_hold(self):
        self.config["enabled"]["y"].update(double=False,long=False)
        await self.press(1.499)
        await self.press(1.5)
        self.assertEqual(self.events,[("short","shift_up"),("hold","volume_up")])

    async def test_disabled_simple_does_not_fall_back_to_long(self):
        self.config["enabled"]["y"].update(short=False,double=False)
        await self.press(.649)
        self.assertEqual(self.events,[])

    async def test_mapping_and_enabled_flags_are_snapshotted(self):
        self.config["enabled"]["y"]["double"] = False
        await self.router.update({"y"})
        self.config["enabled"]["y"]["long"] = False
        self.config["buttons"]["y"]["long"] = "media_previous"
        self.now += .7
        await self.router.update(set())
        await asyncio.sleep(0)
        self.assertEqual(self.events,[("long","mouse_click")])

    async def test_double_in_progress_keeps_first_press_binding(self):
        await self.press()
        self.config["buttons"]["y"]["double"] = "media_previous"
        self.config["enabled"]["y"]["double"] = False
        self.now += .1
        await self.press()
        self.assertEqual(self.events,[("double","media_next")])

    async def test_disconnect_discards_pending_double(self):
        await self.press()
        self.router.reset()
        await asyncio.sleep(.32)
        self.assertEqual(self.events,[])

    async def test_error_cancels_other_pending_and_waits_for_release(self):
        self.config["enabled"]["y"].update(double=False)
        self.router.hold_s = .01
        async def fail(*_):
            self.events.append("failed")
            return False
        self.router.emit = fail
        await self.router.update({"y"})
        await asyncio.sleep(.05)
        await self.router.update({"y"})
        await asyncio.sleep(.05)
        self.assertEqual(self.events,["failed"])
        await self.router.update(set())
        await self.router.update({"y"})
        await asyncio.sleep(.05)
        self.assertEqual(self.events,["failed"]*2)
