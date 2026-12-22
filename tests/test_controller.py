import asyncio
import copy
import unittest
from collections import deque

from swift_click.ble.controller import DEFAULT, PressRouter, decode_buttons, pod_notice, validate
from swift_click.obc.server import Shifter


class DecoderTests(unittest.TestCase):
    def test_left_pod_masks_are_not_right_buttons(self):
        # Real left Click V2 packets (up, right, down, left, minus) press nothing
        # on the right pod: the left pod is not supported.
        for payload in ("23 08 fd ff ff ff 0f", "23 08 fb ff ff ff 0f", "23 08 f7 ff ff ff 0f",
                        "23 08 fe ff ff ff 0f", "23 08 ff fd ff ff 0f", "23 08 ff ff ff ff 0f"):
            self.assertEqual(decode_buttons(bytes.fromhex(payload)), set())

    def test_truncated_packet_is_rejected(self):
        with self.assertRaises(ValueError):
            decode_buttons(bytes.fromhex("23 08 ff"))
        self.assertIsNone(decode_buttons(bytes.fromhex("19 10 64")))

    def test_right_controller_varint_masks(self):
        for bit, key in [(4, "a"), (5, "b"), (6, "y"), (7, "z"), (12, "plus")]:
            value = 0xffffffff ^ (1 << bit)
            packet = bytearray([0x23, 0x08])
            while value > 127:
                packet.append((value & 127) | 128)
                value >>= 7
            packet.append(value)
            self.assertEqual(decode_buttons(packet, "click_v2_right"), {key})

    def test_config_rejects_unknown_action(self):
        config = copy.deepcopy(DEFAULT)
        config["buttons"]["y"]["short"] = "invalid"
        with self.assertRaises(ValueError):
            validate(config)

    def test_pair_controller_varint_masks(self):
        # The pair model decodes both pods: D-pad and left minus on the left,
        # Y/Z/A/B/+ on the right, all from the one active-low mask.
        for bit, key in [(0, "left"), (1, "up"), (2, "right"), (3, "down"), (4, "a"), (5, "b"),
                         (6, "y"), (7, "z"), (8, "minus"), (12, "plus")]:
            value = 0xffffffff ^ (1 << bit)
            packet = bytearray([0x23, 0x08])
            while value > 127:
                packet.append((value & 127) | 128)
                value >>= 7
            packet.append(value)
            self.assertEqual(decode_buttons(packet, "click_v2_pair"), {key})
            self.assertEqual(decode_buttons(packet, "click_v2_left"), {key})

    def test_real_left_pod_packets_decode_on_pair_only(self):
        # Real left Click V2 packets (up, right, down, left, minus, none).
        for payload, expected in [("23 08 fd ff ff ff 0f", {"up"}), ("23 08 fb ff ff ff 0f", {"right"}),
                                  ("23 08 f7 ff ff ff 0f", {"down"}), ("23 08 fe ff ff ff 0f", {"left"}),
                                  ("23 08 ff fd ff ff 0f", {"minus"}), ("23 08 ff ff ff ff 0f", set())]:
            self.assertEqual(decode_buttons(bytes.fromhex(payload), "click_v2_pair"), expected)

    def test_pod_notices(self):
        self.assertIn("unlock challenge", pod_notice(b"\xff\x03" + bytes(80)))
        self.assertIn("stopped reporting", pod_notice(bytes.fromhex("ff 05 00 ea 05")))
        self.assertIsNone(pod_notice(bytes.fromhex("23 08 ff ff ff ff 0f")))
        self.assertIsNone(pod_notice(b""))

    def test_all_actions_start_empty(self):
        # Five right Click V2 buttons, four left D-pad buttons and the shared minus,
        # then the Di2 switches and D-Fly channels.
        from swift_click.core.settings import DI2_KEYS
        self.assertEqual(set(DEFAULT["buttons"]),
                         {"a","b","y","z","plus","left","up","right","down","minus",*DI2_KEYS})
        self.assertEqual(len(DI2_KEYS),10)
        self.assertTrue(all(value == "none" for mapping in DEFAULT["buttons"].values() for value in mapping.values()))


class ClickV1Tests(unittest.TestCase):
    # ClickKeyPadStatus: field 1 plus, field 2 minus, ON = 0 pressed, OFF = 1.
    def test_explicit_button_states(self):
        for payload, expected in [("37 08 01 10 01", set()),
                                  ("37 08 00 10 01", {"plus"}),
                                  ("37 08 01 10 00", {"minus"}),
                                  ("37 08 00 10 00", {"plus", "minus"})]:
            self.assertEqual(decode_buttons(bytes.fromhex(payload), "click_v1"), expected)

    def test_omitted_field_keeps_protobuf_default_on(self):
        # Proto3 omits default values: only the released button is written.
        self.assertEqual(decode_buttons(bytes.fromhex("37 10 01"), "click_v1"), {"plus"})
        self.assertEqual(decode_buttons(bytes.fromhex("37 08 01"), "click_v1"), {"minus"})

    def test_v1_packets_ignored_for_click_v2(self):
        self.assertIsNone(decode_buttons(bytes.fromhex("37 08 01 10 01"), "click_v2_right"))
        self.assertIsNone(decode_buttons(bytes.fromhex("19 10 64"), "click_v1"))
        with self.assertRaises(ValueError):
            decode_buttons(bytes.fromhex("37 08"), "click_v1")

    def test_schema_5_gains_minus_and_keeps_assignments(self):
        old = copy.deepcopy(DEFAULT)
        old["schema"] = 5
        old.pop("model")
        del old["buttons"]["minus"], old["enabled"]["minus"]
        old["buttons"]["plus"]["short"] = "shift_up"
        config = validate(old)
        self.assertEqual(config["model"], "click_v2_right")
        self.assertEqual(config["buttons"]["plus"]["short"], "shift_up")
        self.assertEqual(config["buttons"]["minus"], DEFAULT["buttons"]["minus"])
        self.assertEqual(config["enabled"]["minus"], DEFAULT["enabled"]["minus"])

    def test_unknown_model_rejected(self):
        with self.assertRaises(ValueError):
            validate(dict(copy.deepcopy(DEFAULT), model="click_v2_left"))

    def test_scan_lists_supported_controllers_and_the_pair_together(self):
        import types
        from unittest import mock

        from swift_click.ble import controller as module
        def entry(address, kind):
            return (types.SimpleNamespace(address=address, name="Zwift Click"),
                    types.SimpleNamespace(local_name=None, manufacturer_data={2378: bytes([kind, 1])}))
        found = {a: entry(a, k) for a, k in (("V1", 0x09), ("R", 0x0A), ("L", 0x0B), ("RIDE", 0x07))}
        async def discover(**_):
            return found
        ctrl = module.Controller.__new__(module.Controller)
        ctrl.config = copy.deepcopy(DEFAULT)
        with mock.patch.object(module.BleakScanner, "discover", discover):
            results = asyncio.run(ctrl.scan())
            self.assertEqual({r["address"]: r["model"] for r in results}, {"V1": "click_v1", "R": "click_v2_right"})
            self.assertTrue(ctrl.left_pod_seen)
            for preferred, expected in (("click_v1", {"V1"}), ("click_v2_right", {"R"})):
                ctrl.config["preferred_model"] = preferred
                self.assertEqual({r["address"] for r in asyncio.run(ctrl.scan())}, expected)
            # The pair is one scan result carrying both pods' addresses.
            ctrl.config["preferred_model"] = "click_v2_pair"
            self.assertEqual(asyncio.run(ctrl.scan()),
                             [{"address": "R", "left_address": "L", "name": "Zwift Click", "model": "click_v2_pair"}])

    def test_preferred_model_defaults_and_validation(self):
        old = copy.deepcopy(DEFAULT)
        old.pop("preferred_model")
        self.assertEqual(validate(old)["preferred_model"], "auto")
        with self.assertRaises(ValueError):
            validate(dict(copy.deepcopy(DEFAULT), preferred_model="click_v2_left"))

    def test_schema_8_gains_left_dpad_and_left_address(self):
        old = copy.deepcopy(DEFAULT)
        old["schema"] = 8
        old.pop("left_address")
        for key in ("left", "up", "right", "down"):
            del old["buttons"][key], old["enabled"][key]
        old["buttons"]["y"]["short"] = "shift_up"
        old["buttons"]["minus"]["short"] = "shift_down"
        config = validate(old)
        self.assertEqual(config["schema"], 9)
        self.assertEqual(config["left_address"], "")
        self.assertEqual(config["buttons"]["y"]["short"], "shift_up")
        self.assertEqual(config["buttons"]["minus"]["short"], "shift_down")
        for key in ("left", "up", "right", "down"):
            self.assertEqual(config["buttons"][key], DEFAULT["buttons"][key])
            self.assertEqual(config["enabled"][key], DEFAULT["enabled"][key])

    def test_pair_model_and_preference_are_valid(self):
        from swift_click.core.settings import PAIR_KEYS, model_keys
        config = validate(dict(copy.deepcopy(DEFAULT), model="click_v2_pair",
                               preferred_model="click_v2_pair", left_address="AA:BB"))
        self.assertEqual(model_keys(config), PAIR_KEYS)
        self.assertEqual(set(PAIR_KEYS), {"a", "b", "y", "z", "plus", "left", "up", "right", "down", "minus"})
        with self.assertRaises(ValueError):
            validate(dict(copy.deepcopy(DEFAULT), left_address=42))


class PairSessionTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def packet(*keys):
        from swift_click.ble.controller import BUTTONS
        value = 0xffffffff
        for key in keys:
            value ^= BUTTONS[key][0]
        data = bytearray([0x23, 0x08])
        while value > 127:
            data.append((value & 127) | 128)
            value >>= 7
        data.append(value)
        return bytes(data)

    def pair_controller(self):
        from swift_click.ble.controller import CLICK_V2_LEFT, CLICK_V2_RIGHT, PodLink
        from swift_click.ble import controller as module
        ctrl = module.Controller.__new__(module.Controller)
        ctrl.config = copy.deepcopy(DEFAULT)
        ctrl.config.update(model="click_v2_pair", address="R", left_address="L")
        ctrl.model = "click_v2_pair"
        ctrl.events = deque(maxlen=30)
        ctrl._pod_notices = set()
        ctrl.last_input = None
        ctrl.state = ""
        ctrl.task = None
        ctrl._links = {"right": PodLink("right", "R", CLICK_V2_RIGHT, "click_v2_right"),
                       "left": PodLink("left", "L", CLICK_V2_LEFT, "click_v2_pair")}
        return ctrl

    async def test_pressed_sets_from_both_pods_merge_without_double_firing(self):
        ctrl = self.pair_controller()
        ctrl.config["buttons"]["a"]["short"] = "shift_down"
        ctrl.config["buttons"]["up"]["short"] = "shift_up"
        events = []
        async def emit(key, kind, binding, stop):
            if not stop.is_set():
                events.append((key, kind, binding))
            return True
        ctrl.router = PressRouter(emit, ctrl.config)
        tasks = [asyncio.create_task(ctrl.receive(link)) for link in ctrl._links.values()]
        try:
            ctrl._links["right"].queue.put_nowait(self.packet("a"))
            # The same right press relayed on the left stream, plus the left pod's own Up.
            ctrl._links["left"].queue.put_nowait(self.packet("a", "up"))
            await asyncio.sleep(.05)
            ctrl._links["right"].queue.put_nowait(self.packet())
            ctrl._links["left"].queue.put_nowait(self.packet())
            async with asyncio.timeout(2):
                while len(events) < 2:
                    await asyncio.sleep(.01)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.assertEqual(sorted(events), [("a", "short", "shift_down"), ("up", "short", "shift_up")])

    def test_pair_links_report_per_pod_status(self):
        ctrl = self.pair_controller()
        async def emit(*_args):
            return True
        ctrl.router = PressRouter(emit, ctrl.config)
        ctrl._links["right"].battery = 80
        ctrl._links["left"].battery = 60
        ctrl._links["left"].connected = True
        status = ctrl.status()
        self.assertTrue(status["connected"])  # either pod up counts as connected
        self.assertEqual(status["battery"], 80)  # primary (right) link, as before
        self.assertEqual(status["pods"]["left"]["battery"], 60)
        self.assertTrue(status["pods"]["left"]["connected"])
        self.assertFalse(status["pods"]["right"]["connected"])


class PodNoticeTests(unittest.IsolatedAsyncioTestCase):
    async def test_notices_reported_once_until_buttons_flow_again(self):
        from swift_click.ble import controller as module
        ctrl = module.Controller.__new__(module.Controller)
        ctrl.model = "click_v2_pair"
        ctrl.events = deque(maxlen=30)
        ctrl._pod_notices = set()
        ctrl.queue = asyncio.Queue()
        ctrl.last_input = None
        ctrl.last_pressed = ()
        ctrl.state = ""
        async def emit(*_args):
            return True
        ctrl.router = PressRouter(emit, copy.deepcopy(DEFAULT))
        for packet in (b"\xff\x03" + bytes(80), b"\xff\x03" + bytes(80), bytes.fromhex("ff 05 00 ea 05"),
                       bytes.fromhex("23 08 ff ff ff ff 0f"), b"\xff\x03" + bytes(80)):
            ctrl.queue.put_nowait(packet)
        task = asyncio.create_task(ctrl.receive())
        try:
            async with asyncio.timeout(2):
                while sum("unlock challenge" in event for event in ctrl.events) < 2:
                    await asyncio.sleep(.01)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        messages = list(ctrl.events)
        self.assertEqual(sum("unlock challenge" in event for event in messages), 2)
        self.assertEqual(sum("stopped reporting" in event for event in messages), 1)


class PressTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        async def emit(key,kind,binding,stop):
            if not stop.is_set():
                self.events.append((key,kind,binding))
            return True
        self.config = copy.deepcopy(DEFAULT)
        self.config["buttons"]["y"] = {"short":"shift_up","double":"media_next","long":"mouse_click","hold":"volume_up"}
        self.config["enabled"]["y"].update(long=True,hold=True)
        self.now = 0.
        self.router = PressRouter(emit,self.config,clock=lambda:self.now)

    async def asyncTearDown(self):
        self.router.reset()
        await asyncio.sleep(0)

    async def release_at(self, duration):
        await self.router.update({"y"})
        await self.router.update({"y"})
        self.now += duration
        await self.router.update(set())
        await asyncio.sleep(0)

    async def test_short_and_exact_long_threshold(self):
        await self.release_at(.649)
        await self.release_at(.650)
        self.assertEqual(self.events,[("y","short","shift_up"),("y","long","mouse_click")])

    async def test_hold_threshold_never_triggers_mouse_or_short(self):
        await self.release_at(1.5)
        self.assertEqual(self.events,[("y","hold","volume_up")])

    async def test_long_without_hold_is_delivered_only_on_release(self):
        self.config["buttons"]["y"]["hold"] = "none"
        self.config["enabled"]["y"]["hold"] = False
        await self.router.update({"y"})
        self.now = 8
        await asyncio.sleep(0)
        self.assertEqual(self.events,[])
        await self.router.update(set())
        await asyncio.sleep(0)
        self.assertEqual(self.events,[("y","long","mouse_click")])

    async def test_press_keeps_a_copy_of_mapping(self):
        await self.router.update({"y"})
        self.config["buttons"]["y"]["short"] = "mouse_click"
        self.now = .1
        await self.router.update(set())
        await asyncio.sleep(0)
        self.assertEqual(self.events,[("y","short","shift_up")])

    async def test_disconnect_discards_queued_click(self):
        await self.router.update({"y"})
        self.now = .1
        await self.router.update(set())
        self.router.reset()
        await asyncio.sleep(0)
        self.assertEqual(self.events,[])

    async def test_twenty_short_inputs_are_preserved(self):
        for _ in range(20):
            await self.release_at(.01)
        self.assertEqual(len(self.events),20)

    async def test_repeat_stops_on_release_and_error(self):
        self.router.hold_s = .01
        await self.router.update({"y"})
        async with asyncio.timeout(1):
            while len(self.events) < 2:
                await asyncio.sleep(.01)
        self.assertEqual(self.events,[("y","hold","volume_up")]*2)
        await self.router.update(set())
        await asyncio.sleep(.18)
        self.assertEqual(len(self.events),2)
        self.events.clear()
        async def fail(*args):
            self.events.append("error")
            return False
        self.router.emit = fail
        await self.router.update({"y"})
        await asyncio.sleep(.18)
        self.assertEqual(self.events,["error"])


class AppInformationTests(unittest.IsolatedAsyncioTestCase):
    async def test_fragmented_mywhoosh_capabilities_and_disconnect(self):
        shifter = Shifter()
        server = await asyncio.start_server(shifter.client, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            self.assertEqual(await reader.readexactly(3), b"\x02\xff\x01")
            packet = b"\x04\x01\x08mywhoosh\x055.7.0\x04\x01\x14\x15\x16"
            for part in (packet[:4], packet[4:11], packet[11:]):
                writer.write(part)
                await writer.drain()
                await asyncio.sleep(.01)
            self.assertTrue(shifter.supports(0x16))
            self.assertFalse(shifter.supports(0x33))
            self.assertFalse(shifter.supports(0x35))
            self.assertTrue(await shifter.shift(1))
            self.assertEqual(await reader.readexactly(6), bytes.fromhex("01 01 01 01 01 00"))
            # Buttons MyWhoosh did not announce are never sent.
            self.assertFalse(await shifter.shift(3, state=13, duration=.05))
            self.assertTrue(await shifter.shift(0x15, state=13, duration=.05))
            self.assertEqual(await reader.readexactly(6), bytes.fromhex("01 15 0d 01 15 00"))
            self.assertTrue(await shifter.shift(0x16, duration=0))
            self.assertEqual(await reader.readexactly(6), bytes.fromhex("01 16 01 01 16 00"))
            held = asyncio.create_task(shifter.shift(0x14, duration=2))
            self.assertEqual(await reader.readexactly(3), bytes.fromhex("01 14 01"))
            held.cancel()
            await asyncio.gather(held, return_exceptions=True)
            self.assertEqual(await reader.readexactly(3), bytes.fromhex("01 14 00"))
            writer.close()
            await writer.wait_closed()
            for _ in range(20):
                if not shifter.clients:
                    break
                await asyncio.sleep(.01)
            self.assertEqual(shifter.app_info, {})
            self.assertIsNone(shifter.supports(0x16))

    async def test_failed_transmission_is_not_reported_as_success(self):
        class FailedWriter:
            def write(self, data):
                raise OSError("disconnected")
            def close(self):
                pass
        writer = FailedWriter()
        shifter = Shifter()
        shifter.clients.add(writer)
        shifter.app_info[writer] = {"id": "mywhoosh", "version": "test", "buttons": []}
        self.assertFalse(await shifter.shift(1))
        self.assertEqual(shifter.clients, set())
        self.assertEqual(shifter.app_info, {})


if __name__ == "__main__":
    unittest.main()
