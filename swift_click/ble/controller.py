"""Zwift Click V2 / Click V1 BLE input and exclusive configurable gesture routing.

The Shimano Di2 has its own link (swift_click/ble/di2.py) and its own PressRouter;
both routers deliver through Controller.emit, so actions behave the same.

Wire format references: the Zwift protobuf definitions (zwift.pb.dart and
zwift.pbenum.dart) published by OpenBikeControl contributors (active-low buttonMap, field 1).
The left Click V2 masks (D-pad 0x1-0x8, minus 0x100) are verified against the
actual 1.2.0 controller's packets (see tests); Ride enum names differ.
The right pod (0x0A) is never locked. The left pod (0x0B) keeps streaming only
while Zwift's daily unlock is valid, renewed manually in the Zwift app; its
FF03 challenge and FF05 stopped-reporting frames are surfaced in the log.
Click V1 (manufacturer byte 0x09) uses the same GATT service and RideOn handshake
but reports 0x37 + ClickKeyPadStatus: field 1 plus, field 2 minus, ON (0) pressed,
an absent field keeping the protobuf default ON. Same public sources: their Click V1
device handler (zwift_click.dart) and zwift.pb.dart.
"""
import asyncio
import copy
import hashlib
import json
import logging
import re
import sys
import threading
import time
from collections import deque

from bleak import BleakClient, BleakScanner

from swift_click.core.paths import config_dir, install_root
from swift_click.system.media_controls import MEDIA_KEYS, send_media_key
from swift_click.ble.oad import cancel_session, image_status, open_session
from swift_click.core.settings import (
    ACTIONS,
    ASSIGNABLE,
    CURRENT_SCHEMA,
    DEFAULT,
    TIMING_DEFAULTS,
    action_id,
    enabled_gestures,
    model_keys,
    validate,
    write_config,
)

LOG = logging.getLogger("swift_click.ble")
WRITE_CHAR = "00000003-19ca-4651-86e5-fa29dcdd09d1"
BATTERY_CHAR = "00002a19-0000-1000-8000-00805f9b34fb"
# Click V2 active-low masks for both pods (0 = pressed in the packet); the
# Click V1 minus has no mask (0x37 message) but shares this label.
BUTTONS = {"left": (1, "Left"), "up": (2, "Up"), "right": (4, "Right"), "down": (8, "Down"),
           "minus": (256, "−"), "a": (16, "A"), "b": (32, "B"), "y": (64, "Y"),
           "z": (128, "Z"), "plus": (4096, "+")}
# Manufacturer-data byte after Zwift's company ID 0x094A (2378).
ZWIFT_COMPANY = 2378
CLICK_V1, CLICK_V2_RIGHT, CLICK_V2_LEFT = 0x09, 0x0A, 0x0B
SUPPORTED_KINDS = {CLICK_V2_RIGHT: "click_v2_right", CLICK_V1: "click_v1"}
LEFT_POD_MESSAGE = ("Click V2 left side found: it needs Zwift's daily unlock. "
                    "Press a button on the right side instead.")
# A Click V2 pod posts FF03 (unlock challenge) on connect and FF05 when it
# stops reporting buttons; both mean the left pod may need its daily unlock.
UNLOCK_VALID_S = 24 * 60 * 60  # Zwift's left-pod unlock typically lasts about a day.
POD_NOTICES = {b"\xff\x03": "Controller unlock challenge received: if the left buttons stop, "
                             "open Zwift briefly to renew its daily unlock",
               b"\xff\x05": "Controller stopped reporting: press a button, and renew the Zwift "
                            "unlock if the left buttons stay dead"}
BUTTON_MESSAGES = (b"\x23", b"\x37")
KEEP_AWAKE_ENDED = "Keep awake ended · preventive reconnection"
# The controller ends an OAD session about 15 s after it opens (08 05) but stays awake while its
# status is read every 15 s, and a new session is opened every three minutes. With one session per
# Connect (29/11 to 16/12/2026), preventive reconnection dropped the link for about 6 s every 52 s.
OAD_RENEW_S = 180
# OpenBikeControl navigation Left/Right. Used when MyWhoosh advertises them, so
# junction choices no longer depend on keyboard focus. Keyboard A / D remain the fallback.
# OpenBikeControl Steer Left/Right; 0x12/0x13 only navigate menus or look around.
ROUTE_BUTTONS = {"whoosh_left": 0x18, "whoosh_right": 0x19}
CONFIG = config_dir() / "controller.json"


def varint(data, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            raise ValueError("Truncated varint")
        byte = data[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
    raise ValueError("Varint too long")


def decode_click_v1(packet):
    """Pressed + / - from a Click V1 0x37 ClickKeyPadStatus notification."""
    states = {1: 0, 2: 0}  # Protobuf default ON (0): an omitted button is pressed.
    pos = 1
    while pos < len(packet):
        tag, pos = varint(packet, pos)
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            value, pos = varint(packet, pos)
            if field in states:
                states[field] = value
        elif wire == 2:
            size, pos = varint(packet, pos)
            pos += size
        elif wire in (1, 5):
            pos += 8 if wire == 1 else 4
        else:
            raise ValueError("Unknown protobuf field")
        if pos > len(packet):
            raise ValueError("Truncated field")
    return {name for field, name in ((1, "plus"), (2, "minus")) if states[field] == 0}


def decode_buttons(packet, model="click_v2_right"):
    if model == "click_v1":
        return decode_click_v1(packet) if packet and packet[0] == 0x37 else None
    if not packet or packet[0] != 0x23:
        return None
    pos = 1
    while pos < len(packet):
        tag, pos = varint(packet, pos)
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            value, pos = varint(packet, pos)
            if field == 1:
                # A left pod streams the pair's full mask (its own D-pad/minus plus
                # the right pod's buttons relayed through it), so the left and pair
                # models decode the same bits; the right model keeps its own five.
                keys = model_keys({"model": "click_v2_pair" if model == "click_v2_left" else model})
                return {name for name in keys if value & BUTTONS[name][0] == 0}
        elif wire == 2:
            size, pos = varint(packet, pos)
            pos += size
        elif wire in (1, 5):
            pos += 8 if wire == 1 else 4
        else:
            raise ValueError("Unknown protobuf field")
        if pos > len(packet):
            raise ValueError("Truncated field")
    return None


def pod_notice(packet):
    """The POD_NOTICES message for a packet's first two bytes, or None."""
    return POD_NOTICES.get(bytes(packet[:2])) if packet else None


class PodLink:
    """One Click pod's BLE session state: a pair has two links, other models one."""

    def __init__(self, key, address, kind_byte, decode_model):
        self.key, self.address = key, address
        self.kind_byte, self.decode_model = kind_byte, decode_model
        self.queue = asyncio.Queue(maxsize=256)
        self.connected = False
        self.firmware = None
        self.battery = None
        self.connected_at = None
        self.last_pressed = ()
        self.last_button_at = time.monotonic()
        self.refreshing = False
        self.pressed = set()

    @property
    def label(self):
        return {"left": "Left controller", "right": "Right controller"}.get(self.key, "Click V1")


class PressRouter:
    def __init__(self, emit, config, *, clock=time.monotonic, long_s=.650, hold_s=1.5, double_s=.300):
        self.emit, self.config = emit, config
        self.clock, self.long_s, self.hold_s = clock, long_s, hold_s
        self.double_s = double_s
        self.held = {}
        self.pending = {}
        self.blocked = set()
        self.jobs = set()
        self.stops = set()
        # When each key was last pressed, so the interface can light its card even for a quick tap.
        self.pressed_at = {}

    def launch(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return task

    def press_timings(self):
        timing = copy.deepcopy(self.config.get('timings',TIMING_DEFAULTS))
        for key,value,default in (('long_ms',self.long_s,.650),('hold_ms',self.hold_s,1.5),('double_ms',self.double_s,.300)):
            if value != default:
                timing[key]=round(value*1000)
        return timing

    async def update(self, pressed, started=None):
        """Feed the complete set of pressed keys.

        started may give a press time for a key just pressed, when the device
        reports a press late (a Di2 D-Fly long press, for instance)."""
        self.blocked.intersection_update(pressed)
        for key in list(self.held):
            if key not in pressed:
                state = self.held.pop(key)
                state["stop"].set()
                state["task"].cancel()
                released = self.clock()
                if state["repeating"]:
                    continue
                flags = state["enabled"]
                kind = "hold" if flags["hold"] and released >= state["start"] + state['timing']['hold_ms']/1000 else "long" if flags["long"] and released >= state["start"] + state['timing']['long_ms']/1000 else "short"
                if released < state["start"] + state['timing']['long_ms']/1000 and (flags["double"] or state["first"]):
                    if state["second"]:
                        self.send(key,"double",state["first"])
                    else:
                        state["released"] = released
                        self.pending[key] = state
                        state["timer"] = self.launch(self.finish_simple(key,state))
                elif flags[kind]:
                    self.send(key,kind,state)
        for key in pressed - self.blocked:
            if key not in self.held:
                self.pressed_at[key] = self.clock()
                if key not in self.config["buttons"]:
                    continue
                first = self.pending.pop(key,None)
                flags = enabled_gestures(self.config,key)
                second = first is not None and self.clock() <= first["released"] + first['timing']['double_ms']/1000
                if first:
                    first["timer"].cancel()
                    if not second:
                        self.send(key,"short",first)
                state = {"start":(started or {}).get(key,self.clock()), "mapping":copy.deepcopy(self.config["buttons"][key]),
                         "timing":copy.deepcopy(first['timing'] if second else self.press_timings()),
                         "enabled":flags, "second":second, "first":first if second else None,
                         "repeating":False, "stop":threading.Event()}
                self.held[key] = state
                state["task"] = self.launch(self.repeat(key,state))

    def send(self, key, kind, state):
        if state["enabled"][kind]:
            stop = threading.Event()
            stop.released = True
            self.launch(self.deliver(key,kind,state["mapping"].get(kind,"none"),stop))

    async def finish_simple(self, key, state):
        await asyncio.sleep(max(0,state["released"] + state['timing']['double_ms']/1000 - self.clock()))
        if self.pending.get(key) is state:
            del self.pending[key]
            self.send(key,"short",state)

    async def deliver(self, key, kind, binding, stop):
        if action_id(binding) == "none" or stop.is_set():
            return True
        self.stops.add(stop)
        try:
            result = await self.emit(key,kind,binding,stop)
            if result is False:
                self.reset(suppress=True)
            return result
        finally:
            self.stops.discard(stop)

    async def repeat(self, key, state):
        action = state["mapping"].get("hold","none")
        if not state["enabled"]["hold"]:
            return
        await asyncio.sleep(state['timing']['hold_ms']/1000)
        if self.held.get(key) is not state:
            return
        state["repeating"] = True
        if action == "none":
            return
        interval = state['timing']['volume_repeat_ms' if action in ("volume_down","volume_up") else 'video_repeat_ms']/1000
        while self.held.get(key) is state and not state["stop"].is_set():
            if await self.deliver(key,"hold",action,state["stop"]) is False:
                return
            if action in ("whoosh_left","whoosh_right"):
                return  # The focus service owns key-down until this press is released.
            await asyncio.sleep(interval)

    def lit(self, now=None, linger=.45):
        """Keys held, or pressed a moment ago: a tap stays visible long enough to see."""
        now = self.clock() if now is None else now
        return set(self.held) | {key for key, at in self.pressed_at.items() if now - at < linger}

    def reset(self, *, suppress=False):
        self.blocked = set(self.held) if suppress else set()
        for stop in self.stops:
            stop.set()
        for state in self.held.values():
            state["stop"].set()
        for task in list(self.jobs):
            task.cancel()
        self.held.clear()
        self.pending.clear()


def key_label(key):
    """Label of a pressed key in the activity log: a Click letter or a Di2 switch."""
    if key in BUTTONS:
        return BUTTONS[key][1]
    from swift_click.ble.di2 import key_label as di2_label
    return "Di2 · " + di2_label(key)


def address_usable(address, platform=None):
    """Windows names a controller by its MAC address, macOS by a per-Mac UUID."""
    platform = platform or sys.platform
    if platform == "darwin":
        return not re.fullmatch(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}", address)
    if platform == "win32":
        return not re.fullmatch(r"[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}", address)
    return True


class Controller:
    def __init__(self, shifter):
        self.shifter = shifter
        self.input_suspended = False
        self.config = copy.deepcopy(DEFAULT)
        legacy = install_root() / "controller.json"
        source = CONFIG if CONFIG.exists() else legacy
        self.config_error = None
        self.unreadable_source = None
        if source.exists():
            try:
                original = json.loads(source.read_text(encoding="utf-8"))
                self.config = validate(original)
                if original.get("schema",1) < CURRENT_SCHEMA:
                    suffix = f".pre-v{max(2, original.get('schema',1) + 1)}.json"
                    backup = source.with_name(source.stem + suffix)
                    if not backup.exists():
                        with backup.open("xb") as file:
                            file.write(source.read_bytes())
                    write_config(CONFIG,self.config)
            except (ValueError, TypeError, KeyError, OSError, RecursionError) as exc:
                self.unreadable_source = source
                self.config_error = f"Settings could not be read: defaults loaded. {exc or type(exc).__name__}"
        self.events = deque(maxlen=30)
        if not address_usable(self.config["address"]):
            # Settings restored from another system name the controller differently.
            self.config["address"] = ""
            self.event("Controller saved on another system: find it again")
        if self.config.get("left_address") and not address_usable(self.config["left_address"]):
            self.config["left_address"] = ""
        self._links = self._make_links()
        self.state = "Ready · click Connect"
        self.connected = False
        self.model = self.config.get("model", "click_v2_right")
        self.left_pod_seen = False
        self._pod_notices = set()
        self.firmware = None
        self.battery = None
        self.last_input = None
        self.last_command = ""
        self.last_command_error = False
        self.last_pressed = ()
        self.connected_at = None
        self.last_button_at = time.monotonic()
        self.refreshing = False
        self.shutdown_lock = asyncio.Lock()
        self.maintenance_allowed = CONFIG.with_name("maintenance-v1.enabled").exists()
        self.oad_pending = self.oad_marker().exists()
        self.monitor_oad = False
        self.oad_attempted = False
        self.oad_status = ""
        # Set while a link is up, so the switch can be changed without reconnecting.
        self.maintenance_change = None
        self.last_exit_result = ""
        self.gatt_lock = asyncio.Lock()
        self.task = None
        self.queue = asyncio.Queue(maxsize=256)
        self.router = PressRouter(self.emit, self.config)
        from swift_click.ble.di2 import Di2Link
        self.di2_router = PressRouter(self.emit, self.config)
        self.di2 = Di2Link(self, self.di2_router)
        from swift_click.system.window_actions import WindowActions
        self.windows = WindowActions()
        # Set by the desktop window: screenshots and recordings use Qt Multimedia.
        self.capture = None
        if self.config_error:
            self.event(self.config_error)

    def _make_links(self):
        """Per-pod session state for the saved model: both pods for a pair, else one."""
        config = getattr(self, "config", None) or DEFAULT
        model = self.__dict__.get("model") or config.get("model", "click_v2_right")
        if model == "click_v2_pair":
            return {"right": PodLink("right", config.get("address", ""), CLICK_V2_RIGHT, "click_v2_right"),
                    "left": PodLink("left", config.get("left_address", ""), CLICK_V2_LEFT, "click_v2_pair")}
        if model == "click_v1":
            return {"v1": PodLink("v1", config.get("address", ""), CLICK_V1, "click_v1")}
        return {"right": PodLink("right", config.get("address", ""), CLICK_V2_RIGHT, "click_v2_right")}

    def _sync_links(self):
        """Adopt the saved model/addresses without dropping live per-pod state."""
        desired = self._make_links()
        current = self.__dict__.get("_links", {})
        if set(current) == set(desired):
            for key, link in current.items():
                link.address = desired[key].address
                link.kind_byte = desired[key].kind_byte
                link.decode_model = desired[key].decode_model
            self._links = current
            return
        primary = self._primary_link() if current else None
        for key, link in desired.items():
            old = current.get(key) or primary
            if old is not None:
                link.queue = old.queue
                link.connected, link.firmware, link.battery = old.connected, old.firmware, old.battery
                link.connected_at, link.last_pressed = old.connected_at, old.last_pressed
                link.last_button_at, link.refreshing, link.pressed = old.last_button_at, old.refreshing, old.pressed
        self._links = desired

    def _primary_link(self):
        """The link the legacy single-controller attributes delegate to (right pod first)."""
        links = self.__dict__.get("_links")
        if not links:
            links = self.__dict__["_links"] = self._make_links()
        for key in ("right", "left", "v1"):
            if key in links:
                return links[key]
        return next(iter(links.values()))

    # Legacy single-controller attributes, delegated to the primary link so the
    # right-only path (and its tests) keep working unchanged in pair mode.
    @property
    def connected(self):
        return any(link.connected for link in self.__dict__.get("_links", {}).values())

    @connected.setter
    def connected(self, value):
        self._primary_link().connected = value

    @property
    def queue(self):
        return self._primary_link().queue

    @queue.setter
    def queue(self, value):
        self._primary_link().queue = value

    @property
    def firmware(self):
        return self._primary_link().firmware

    @firmware.setter
    def firmware(self, value):
        self._primary_link().firmware = value

    @property
    def battery(self):
        return self._primary_link().battery

    @battery.setter
    def battery(self, value):
        self._primary_link().battery = value

    @property
    def last_button_at(self):
        return self._primary_link().last_button_at

    @last_button_at.setter
    def last_button_at(self, value):
        self._primary_link().last_button_at = value

    @property
    def last_pressed(self):
        return self._primary_link().last_pressed

    @last_pressed.setter
    def last_pressed(self, value):
        self._primary_link().last_pressed = value

    @property
    def connected_at(self):
        return self._primary_link().connected_at

    @connected_at.setter
    def connected_at(self, value):
        self._primary_link().connected_at = value

    @property
    def refreshing(self):
        return self._primary_link().refreshing

    @refreshing.setter
    def refreshing(self, value):
        self._primary_link().refreshing = value

    @property
    def pair_mode(self):
        return len(self.__dict__.get("_links", {})) > 1

    def _pod_state(self, link, text):
        self.state = f"{link.label} · {text}" if self.pair_mode else text

    def _pod_event(self, link, text):
        self.event(f"{link.label} · {text}" if self.pair_mode else text)

    def event(self, text):
        LOG.info(text)
        self.events.appendleft(time.strftime("%H:%M:%S") + " · " + text)

    async def emit(self, key, kind, binding, stop=None):
        stop = stop if stop is not None else threading.Event()
        action = action_id(binding)
        ident, label = ACTIONS[action]
        try:
            if stop.is_set() or self.input_suspended:
                return False
            if action in MEDIA_KEYS:
                def send():
                    if not stop.is_set():
                        send_media_key(action)
                await asyncio.to_thread(send)
            elif action == "key_shortcut":
                from swift_click.system.keyboard_shortcuts import send_shortcut, shortcut_label
                def press():
                    if not stop.is_set():
                        send_shortcut(binding)
                await asyncio.to_thread(press)
                label = shortcut_label(binding)
            elif action.startswith("capture_"):
                if self.capture is None:
                    raise RuntimeError("Captures need the Swift Click window")
                label = await self.capture.run(action, self.config)
            elif (action in ROUTE_BUTTONS and self.config.get("navigation",{}).get("route_via","network") == "network"
                  and self.shifter.supports(ROUTE_BUTTONS[action])):
                ident = ROUTE_BUTTONS[action]
                if kind == "hold" and not getattr(stop,"released",False):
                    sent = await self.shifter.hold(ident, stop)
                else:
                    press_ms = self.config.get("navigation",{}).get("press_ms",500)
                    sent = await self.shifter.shift(ident, state=1, duration=min(press_ms,2000)/1000)
                if not sent:
                    raise RuntimeError(self.shifter.last_error or "No riding app connected")
            elif action in ("seek_forward","seek_back","whoosh_left","whoosh_right","switch_windows","routine","mouse_click","mouse_position",
                            "junction_left","junction_straight","junction_right","junction_next","intensity_down","intensity_up"):
                completed = await self.windows.run(binding,copy.deepcopy(self.config),stop,hold=kind == "hold" and not getattr(stop,"released",False))
                if not completed:
                    return True
            elif ident is not None:
                if self.shifter.supports(ident) is False:
                    raise RuntimeError(f"Not available in {self.shifter.app_name()}")
                if kind == "hold" and not getattr(stop,"released",False):
                    sent = await self.shifter.hold(ident, stop)
                else:
                    sent = await self.shifter.shift(ident,state=1,duration=.1)
                if not sent:
                    raise RuntimeError(self.shifter.last_error or "No riding app connected")
            app = self.shifter.app_name(ident) if ident is not None else ""
            self.last_command = ((f"Sent to {app}" if app else "Sent to the app")
                                 if ident is not None else
                                 "Sent as a keyboard arrow" if action in ROUTE_BUTTONS else "Action completed")
            self.last_command_error = False
            self.event(f"{key_label(key)} · {label}")
            return True
        except Exception as exc:
            self.last_command = str(exc)
            self.last_command_error = True
            self.event(str(exc))
            return False

    def save(self, data, force=False):
        config = validate(data)
        if not force and (config["address"] != self.config["address"]
                          or config.get("left_address", "") != self.config.get("left_address", "")) \
                and (self.oad_pending or (self.task and not self.task.done())):
            raise ValueError("Disconnect before changing controllers")
        di2 = getattr(self, "di2", None)
        if di2 is not None and di2.running and config["di2"] != self.config["di2"]:
            raise ValueError("Disconnect the Di2 before changing its settings")
        if self.unreadable_source is not None:
            # Preserve the original before the first successful replacement.
            import uuid
            backup = self.unreadable_source.with_name("controller.recovery-" + uuid.uuid4().hex + ".json")
            with backup.open("xb") as file:
                file.write(self.unreadable_source.read_bytes())
            self.unreadable_source = None
            self.event(f"Unreadable settings kept as {backup.name}")
        write_config(CONFIG,config)
        self.config_error = None
        self.config = config
        self.model = config.get("model", "click_v2_right")
        if not (self.task and not self.task.done()):
            self._sync_links()
        self.router.config = config
        if getattr(self, "di2_router", None) is not None:
            self.di2_router.config = config

    def _save_pair_addresses(self, right_address, left_address):
        """Record which saved address belongs to which pod, and point the links at them."""
        links = self.__dict__.get("_links", {})
        if self.config.get("address") != right_address or self.config.get("left_address", "") != left_address:
            self.save(dict(self.config, address=right_address, left_address=left_address), force=True)
        if "right" in links:
            links["right"].address = right_address
        if "left" in links:
            links["left"].address = left_address

    def _unlock_file(self):
        return CONFIG.with_name("left-unlock.json")

    def unlock_info(self):
        """The recorded manual Zwift unlock for the saved left pod, or None.

        Swift Click cannot verify Zwift's real expiry: `valid` only means the
        rider recorded an unlock within the usual ~24 hours."""
        try:
            data = json.loads(self._unlock_file().read_text(encoding="utf-8"))
            at = float(data["at"])
        except (OSError, ValueError, TypeError, KeyError):
            return None
        saved = (self.config.get("left_address") or "").upper()
        if saved and data.get("address", "").upper() not in ("", saved):
            return None
        return {"at": at, "expires": at + UNLOCK_VALID_S, "valid": time.time() < at + UNLOCK_VALID_S}

    def mark_unlocked(self):
        """Record that the rider just renewed the left pod's unlock in Zwift."""
        write_config(self._unlock_file(), {"address": self.config.get("left_address", ""), "at": time.time()})
        self.event("Left pod Zwift unlock recorded · typically valid for about a day")

    async def scan(self):
        """Supported controllers matching the preferred model.

        self.left_pod_seen records a Click V2 left pod so the caller can
        explain why it was not offered outside pair mode. With the pair
        preferred, one scan's left and right pods are offered together as a
        single pair result (a missing pod is adopted by its session loop);
        several pods of one kind stay separate results, so the caller can
        refuse to guess which pair they belong to."""
        found = await BleakScanner.discover(timeout=5, return_adv=True)
        preferred = self.config.get("preferred_model", "auto")
        self.left_pod_seen = False
        entries = []
        for device, adv in found.values():
            kind = adv.manufacturer_data.get(ZWIFT_COMPANY, b"")[:1]
            if kind == bytes([CLICK_V2_LEFT]):
                self.left_pod_seen = True
            entries.append((device, adv, kind[0] if kind else None))
        if preferred == "click_v2_pair":
            rights = [e for e in entries if e[2] == CLICK_V2_RIGHT]
            lefts = [e for e in entries if e[2] == CLICK_V2_LEFT]
            if len(rights) > 1 or len(lefts) > 1:
                return [{"address": (r or l)[0].address if k == CLICK_V2_RIGHT else "",
                         "left_address": (r or l)[0].address if k == CLICK_V2_LEFT else "",
                         "name": (r or l)[0].name or (r or l)[1].local_name or "Zwift",
                         "model": "click_v2_pair"}
                        for k, r, l in ([(CLICK_V2_RIGHT, e, None) for e in rights]
                                        + [(CLICK_V2_LEFT, None, e) for e in lefts])]
            if rights or lefts:
                device, adv = (rights or lefts)[0][:2]
                return [{"address": rights[0][0].address if rights else "",
                         "left_address": lefts[0][0].address if lefts else "",
                         "name": device.name or adv.local_name or "Zwift",
                         "model": "click_v2_pair"}]
            return []
        results = []
        for device, adv, kind in entries:
            model = SUPPORTED_KINDS.get(kind) if kind else None
            if model and preferred in ("auto", model):
                results.append({"address": device.address, "name": device.name or adv.local_name or "Zwift",
                                "model": model})
        return results

    def forget(self):
        """Clear the saved controller(s) so the next Connect scans again."""
        self.save(dict(self.config, address="", left_address=""))
        self.event("Controller forgotten")

    def start(self):
        if not self.config["address"] and not self.config.get("left_address"):
            raise ValueError("Find and select the right controller before connecting")
        self._sync_links()
        if self.shutdown_lock.locked():
            raise ValueError("Still disconnecting the controller; try again in a moment")
        if not self.task or self.task.done():
            self.oad_pending = self.oad_marker().exists()
            self.oad_attempted = self.oad_pending
            self.oad_status = "Keep awake needs checking" if self.oad_pending else ""
            self.task = asyncio.create_task(self.run())

    async def stop(self):
        """Disconnect every controller (quit, server shutdown)."""
        di2 = getattr(self, "di2", None)
        if di2 is not None:
            await di2.stop()
        await self.stop_click()

    async def stop_click(self):
        self.router.reset()
        await self.windows.close()
        async with self.shutdown_lock:
            if self.task:
                if not self.task.cancelling():
                    self.task.cancel()
                await asyncio.shield(asyncio.gather(self.task, return_exceptions=True))
            if self.oad_pending:
                # The radio may have dropped just before Quit. Reconnect only
                # to cancel the existing session, never to start another one.
                try:
                    async with asyncio.timeout(12):
                        device = await BleakScanner.find_device_by_filter(
                            lambda d, a: d.address.upper() == self.config["address"].upper()
                            and a.manufacturer_data.get(ZWIFT_COMPANY, b"")[:1] == bytes([CLICK_V2_RIGHT]), timeout=4)
                        if device is None:
                            raise RuntimeError("controller out of range")
                        async with BleakClient(device, timeout=4) as client:
                            await self.finish_oad(client)
                except Exception as exc:
                    self.event(f"OAD exit not confirmed · {exc or type(exc).__name__}")
            self.router.reset()
            for link in self.__dict__.get("_links", {}).values():
                link.connected = False
            self.state = "Disconnected"
            # Cleared last: start() is refused until the keep-awake exit is done.
            self.task = None

    async def run(self):
        if not self.pair_mode:
            await self._run_pod(self._primary_link())
            return
        await self._resolve_pair_addresses()
        await asyncio.gather(*(self._run_pod(link) for link in self._links.values()))

    async def _resolve_pair_addresses(self):
        """Map saved pair addresses to pod kinds once (a pair saved by the
        single-pod build kept the left pod's address in the right's field)."""
        links = self._links
        saved = {link.address.upper() for link in links.values() if link.address}
        if not saved:
            return
        try:
            found = await BleakScanner.discover(timeout=5, return_adv=True)
        except Exception:
            return
        by_kind = {}
        for device, adv in found.values():
            if device.address.upper() in saved:
                kind = (adv.manufacturer_data.get(ZWIFT_COMPANY, b"")[:1] or b"\0")[0]
                if kind in (CLICK_V2_RIGHT, CLICK_V2_LEFT):
                    by_kind[kind] = device.address
        claimed = {address.upper() for address in by_kind.values()}
        right = by_kind.get(CLICK_V2_RIGHT) or \
            (links["right"].address if links["right"].address.upper() not in claimed else "")
        left = by_kind.get(CLICK_V2_LEFT) or \
            (links["left"].address if links["left"].address.upper() not in claimed else "")
        self._save_pair_addresses(right, left)

    def _adopt_pair_address(self, link, address, kind):
        """A pair loop found the other pod at its address: record it under the correct field."""
        links = self._links
        right, left = links["right"].address, links["left"].address
        if kind == CLICK_V2_RIGHT:
            right, left = address, ("" if left == address else left)
        else:
            left, right = address, ("" if right == address else right)
        self._save_pair_addresses(right, left)

    async def _run_pod(self, link):
        try:
            while True:
                try:
                    self._pod_state(link, "Connecting Bluetooth…")
                    # A fresh scan avoids stale Windows GATT device handles.
                    found = {}
                    def selected(device, advertisement):
                        kind = (advertisement.manufacturer_data.get(ZWIFT_COMPANY, b"")[:1] or b"\0")[0]
                        found["kind"] = kind
                        if link.address:
                            return device.address.upper() == link.address.upper()
                        return kind == link.kind_byte
                    device = await BleakScanner.find_device_by_filter(selected, timeout=8)
                    if device is None:
                        raise RuntimeError(f"{link.label} not found · press a button to wake it" if self.pair_mode
                                           else "Controller not found · press a button to wake it")
                    kind = found.get("kind")
                    if self.pair_mode:
                        if kind != link.kind_byte:
                            self._adopt_pair_address(link, device.address, kind)
                            continue
                        if not link.address:
                            if link.key == "right":
                                self._save_pair_addresses(device.address, self._links["left"].address)
                            else:
                                self._save_pair_addresses(self._links["right"].address, device.address)
                    else:
                        if kind == CLICK_V2_LEFT \
                                and self.config.get("model") != "click_v2_pair" \
                                and self.config.get("preferred_model") != "click_v2_pair":
                            raise RuntimeError(LEFT_POD_MESSAGE)
                        model = "click_v2_pair" if kind == CLICK_V2_LEFT else SUPPORTED_KINDS.get(kind)
                        if model is None:
                            raise RuntimeError("Unsupported controller: use a Click V2 pair, a right Click V2 or a Click V1")
                        preferred = self.config.get("preferred_model", "auto")
                        if preferred not in ("auto", model):
                            raise RuntimeError("This controller does not match the chosen model: "
                                               "forget it or choose Auto-detect")
                        if model != self.config.get("model", "click_v2_right"):
                            # Same address, so the saved model was simply unknown or stale.
                            self.save(dict(self.config, model=model))
                        self.model = model
                    disconnected = asyncio.Event()
                    link.refreshing = False
                    async with BleakClient(device, timeout=10, disconnected_callback=lambda _: disconnected.set()) as client:
                        link.firmware = (await client.read_gatt_char("00002a26-0000-1000-8000-00805f9b34fb")).decode(errors="replace")
                        def notification(_, data, link=link):
                            # Record arrival before action delivery, so a busy
                            # action queue cannot cause an idle reboot mid-use.
                            if data[:1] in BUTTON_MESSAGES:
                                link.last_button_at = time.monotonic()
                            try:
                                link.queue.put_nowait(bytes(data))
                            except asyncio.QueueFull:
                                self.router.reset()
                                self._pod_event(link, "Too many notifications: button states reset")
                        while not link.queue.empty():
                            link.queue.get_nowait()
                        for suffix in (2, 4):
                            await client.start_notify(f"0000000{suffix}-19ca-4651-86e5-fa29dcdd09d1", notification)
                        await client.write_gatt_char(WRITE_CHAR, b"RideOn", response=False)
                        link.last_button_at = time.monotonic()
                        link.connected = True
                        link.last_pressed = ()
                        link.connected_at = time.time()
                        self._pod_state(link, "Bluetooth connected · waiting for button input")
                        if self.pair_mode:
                            self._pod_event(link, f"connected, firmware {link.firmware}")
                        elif self.model == "click_v1":
                            self.event(f"Click V1 connected, firmware {link.firmware}")
                        else:
                            self.event(f"Right controller connected, firmware {link.firmware}")
                        try:
                            if link.key == "right":
                                await self.prepare_maintenance(client, link)
                            await self.session(client, disconnected, link)
                        except asyncio.CancelledError:
                            if link.key == "right" and self.oad_pending and client.is_connected and not disconnected.is_set():
                                try:
                                    await self.finish_oad(client)
                                except Exception as exc:
                                    self.event(f"OAD exit not confirmed · {exc or type(exc).__name__}")
                            raise
                        if not link.refreshing:
                            seconds = int(time.time() - link.connected_at)
                            if self.pair_mode:
                                self._pod_event(link, f"disconnected after {seconds} s · reconnecting")
                            else:
                                self.event(f"Bluetooth disconnected after {seconds} s · reconnecting")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.event("Bluetooth did not respond in time" if isinstance(exc, TimeoutError)
                               else str(exc) or type(exc).__name__)
                finally:
                    link.connected = False
                    link.pressed = set()
                    if link.key == "right" or not self.pair_mode:
                        self.oad_status = ""
                    self.router.reset()
                self._pod_state(link, "Searching for the controller · press a button if it is asleep")
                await asyncio.sleep(.5)
        finally:
            link.connected = False
            self.router.reset()

    def set_maintenance(self, enabled):
        marker = CONFIG.with_name("maintenance-v1.enabled")
        if enabled:
            marker.touch()
        else:
            marker.unlink(missing_ok=True)
        self.maintenance_allowed = enabled
        if self.maintenance_change is not None:
            self.maintenance_change.set()

    async def apply_maintenance_changes(self, client):
        """Apply the switch on the live link, without reconnecting."""
        while True:
            await self.maintenance_change.wait()
            self.maintenance_change.clear()
            async with self.gatt_lock:
                if self.maintenance_allowed:
                    if not self.monitor_oad:
                        await self.prepare_maintenance(client)
                elif self.oad_pending:
                    self.monitor_oad = False
                    try:
                        await self.finish_oad(client)
                    except Exception as exc:
                        self.oad_status = "Keep awake not confirmed"
                        self.event(f"OAD exit not confirmed · {exc or type(exc).__name__}")
                else:
                    self.monitor_oad = False
                    self.oad_status = ""

    async def prepare_maintenance(self, client, link=None):
        # Keep-awake was qualified on the right Click V2 1.2.0 only.
        link = link or self._primary_link()
        supported = link.key == "right" and (link.firmware or "").rstrip("\0") == "1.2.0"
        self.oad_attempted = supported and (self.maintenance_allowed or self.oad_pending)
        self.monitor_oad = False
        if not self.oad_attempted:
            return
        self.oad_status = "Checking keep-awake mode…"
        try:
            if self.oad_pending:
                # A marker records a possible start, never proof of a live session.
                # Establish a known idle state before identifying another image.
                await self.finish_oad(client)
            if self.maintenance_allowed:
                await self.activate_maintenance(client)
        except Exception as exc:
            self.oad_status = "Keep awake not confirmed"
            self.event(f"{self.oad_status} · {exc or type(exc).__name__}")

    async def activate_maintenance(self, client):
        await open_session(client, allow_secondary_slot_erase=True,
                           before_identify=self.mark_oad_pending)
        self.oad_started_at = time.monotonic()
        self.last_oad_code = None
        self.monitor_oad = True
        self.oad_status = "Keep awake active"
        self.event("Controller keep-awake enabled")

    async def inspect_maintenance(self, client):
        # TI Get Image Status is read-only with respect to flash. Only an explicit
        # NOT_STARTED warrants a new session; never re-identify on an unknown reply.
        try:
            code = await image_status(client)
            if self.last_oad_code != code:
                self.event(f"Keep-awake check · response 08 {code:02x}")
            self.last_oad_code = code
            if code == 5:
                # The session ended on the controller's side: keep checking, and open a new one
                # every OAD_RENEW_S. A failed opening hands over to preventive reconnection.
                self.oad_status = "Keep awake active"
                if time.monotonic() - self.oad_started_at >= OAD_RENEW_S:
                    try:
                        await self.activate_maintenance(client)
                    except Exception as exc:
                        self.monitor_oad = False
                        self.oad_status = KEEP_AWAKE_ENDED
                        self.event(f"Keep-awake renewal failed · preventive reconnection instead · "
                                   f"{exc or type(exc).__name__}")
            elif code in (0, 6):
                self.oad_status = "Keep awake active" if code == 6 else "Keep awake requested"
            else:
                self.oad_status = "Keep awake not confirmed"
        except Exception as exc:
            self.oad_status = "Keep awake not confirmed"
            self.event(f"OAD check unavailable · {exc or type(exc).__name__}")

    def oad_marker(self):
        identifier = self.config["address"].upper().encode()
        return CONFIG.with_name("oad-" + hashlib.sha256(identifier).hexdigest()[:16] + ".pending")

    async def finish_oad(self, client):
        self.last_exit_result = await cancel_session(client)
        self.clear_oad_pending()
        self.event(self.last_exit_result)

    def mark_oad_pending(self):
        # Record the device before identification, including an interrupted write.
        self.oad_marker().touch()
        self.oad_pending = True

    def clear_oad_pending(self):
        self.oad_marker().unlink(missing_ok=True)
        self.oad_pending = False
        self.oad_status = ""

    async def check_connection(self, client, interval=15, link=None):
        # A health check detects a lost link even without a disconnect callback.
        # Neither this read nor periodic RideOn prevented the observed 60s sleep.
        link = link or self._primary_link()
        while True:
            await asyncio.sleep(interval)
            async with self.gatt_lock:
                value = await asyncio.wait_for(client.read_gatt_char(BATTERY_CHAR), 5)
                if link.key == "right" and self.monitor_oad:
                    await self.inspect_maintenance(client)
            if value and value[0] <= 100:
                link.battery = value[0]

    def idle_recovery_due(self, now, link=None):
        link = link or self._primary_link()
        delay = self.config.get("idle_recovery_s", 45)
        # Never reboot the pod while an action (a long routine, say) is still running:
        # ending the session resets the router, which cancels it midway.
        # An active keep-awake session replaces the preventive reboot (right pod only).
        return bool(delay and (link.key == "left" or not self.monitor_oad)
                    and not self.router.held and not self.router.stops
                    and now - link.last_button_at >= delay)

    async def recover_before_sleep(self, client, interval=1, link=None):
        # Documented volatile pod reboot, not a factory reset or firmware write:
        # thomaschampagne/zwiftboard internal/ble/ble.go, resetPod / IdleReset.
        # This avoids deep sleep; it does not provide an uninterrupted BLE link.
        link = link or self._primary_link()
        while True:
            await asyncio.sleep(interval)
            if self.idle_recovery_due(time.monotonic(), link):
                async with self.gatt_lock:
                    # Input may have arrived while a battery read was pending.
                    if not self.idle_recovery_due(time.monotonic(), link):
                        continue
                    link.refreshing = True
                    link.connected = False
                    self._pod_state(link, "Preventive reconnection…")
                    self._pod_event(link, "Idle: preventive Bluetooth reconnection")
                    await asyncio.wait_for(client.write_gatt_char(WRITE_CHAR, b"\x18", response=False), 5)
                # Leave time for the reboot to start, then renew subscriptions
                # through a fresh discovery even if Windows misses its callback.
                await asyncio.sleep(.3)
                return

    async def receive(self, link=None):
        link = link or self._primary_link()
        while True:
            packet = await link.queue.get()
            try:
                pressed = decode_buttons(packet, link.decode_model)
                if pressed is not None:
                    # Buttons are flowing again on this pod: its FF03/FF05 may be reported afresh.
                    notices = getattr(self, "_pod_notices", set())
                    notices.difference_update({n for n in notices if n[0] == link.key})
                    self.last_input = time.time()
                    link.last_button_at = time.monotonic()
                    if pressed:
                        link.last_pressed = tuple(sorted(pressed))
                    self._pod_state(link, "Button input")
                    # Publish the union over both pods: a right-pod press arrives on
                    # the right stream and relayed on the left, and must fire once.
                    link.pressed = set(pressed)
                    merged = set().union(*(other.pressed for other in self.__dict__.get("_links", {link.key: link}).values()))
                    await self.router.update(merged)
                elif pod_notice(packet) is not None:
                    notices = getattr(self, "_pod_notices", None)
                    if notices is None:
                        notices = self._pod_notices = set()
                    notice = (link.key, packet[:2])
                    if notice not in notices:
                        notices.add(notice)
                        self._pod_event(link, pod_notice(packet))
                elif packet[:2] == b"\x19\x10" and len(packet) >= 3:
                    link.battery = packet[2]
            except ValueError as exc:
                self.event("Notification ignored: " + str(exc))

    async def session(self, client, disconnected, link=None):
        # Keep link monitoring independent of action delivery; react immediately to
        # disconnects or failed writes and clean up every task before reconnect.
        # Called without a link (single-pod path and its tests), the primary link
        # is used and the task coroutines keep their original call shapes.
        explicit = link is not None
        link = link or self._primary_link()
        legacy_calls = not explicit and link is self._primary_link()
        if link.key == "right":
            self.maintenance_change = asyncio.Event()
        tasks = [asyncio.create_task(self.check_connection(client) if legacy_calls
                                     else self.check_connection(client, link=link)),
                 asyncio.create_task(self.receive() if legacy_calls else self.receive(link)),
                 asyncio.create_task(disconnected.wait())]
        if link.key == "right":
            tasks.append(asyncio.create_task(self.apply_maintenance_changes(client)))
        # The 0x18 reboot was observed on the Click V2 only; a Click V1 is left to
        # sleep and is found again by the reconnection loop on the next press.
        # It also runs with keep-awake: it waits while a session is active and
        # takes over when the session ends or could not be opened.
        if link.key == "right" or (link.key == "left" and self.pair_mode):
            tasks.append(asyncio.create_task(self.recover_before_sleep(client, link=link)))
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            if link.key == "right":
                self.maintenance_change = None
            link.pressed = set()
            self.router.reset()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    def status(self):
        return {"connected": self.connected, "state": self.state, "firmware": self.firmware,
                "battery": self.battery, "last_input": self.last_input, "connected_at": self.connected_at,
                "pressed": list(self.router.held), "last_pressed": list(self.last_pressed),
                "events": list(self.events), "config": self.config,
                "model": self.config.get("model", "click_v2_right"),
                "preferred_model": self.config.get("preferred_model", "auto"),
                "buttons": {k: BUTTONS[k][1] for k in model_keys(self.config)},
                "running": bool(self.task and not self.task.done()),
                "devices": self.config.get("devices", "click"),
                "pods": {key: {"connected": link.connected, "firmware": link.firmware, "battery": link.battery,
                               "address": link.address, "pressed": sorted(link.pressed),
                               "last_pressed": list(link.last_pressed), "connected_at": link.connected_at}
                         for key, link in self.__dict__.get("_links", {}).items()},
                "di2": self.di2.status() if getattr(self, "di2", None) is not None else None,
                "actions": {k: ACTIONS[k][1] for k in ASSIGNABLE}}
