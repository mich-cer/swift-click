"""Versioned configuration and named physical screen positions."""
import copy
import json
import os
import tempfile
import uuid

RIGHT_KEYS = ("a", "b", "y", "z", "plus")
# Zwift Click V2 left pod (manufacturer byte 0x0B): D-pad plus its − button,
# which reuses the Click V1 minus key (the two are never in use together).
LEFT_KEYS = ("left", "up", "right", "down", "minus")
PAIR_KEYS = RIGHT_KEYS + LEFT_KEYS
# Zwift Click V1 (manufacturer byte 0x09): a single pod with + and − only.
CLICK_V1_KEYS = ("plus", "minus")
CLICK_KEYS = RIGHT_KEYS + ("minus",)
# Shimano Di2: lever switches in button mode, or the four D-Fly channels.
DI2_SIDES = ("left", "right")
DI2_SWITCHES = ("outer", "inner", "hood")
# Satellite switches were offered before the bike test of 2026-12-16; their keys are dropped on load.
OBSOLETE_DI2_KEYS = ("di2_left_sat", "di2_right_sat")
DI2_BUTTON_KEYS = tuple(f"di2_{side}_{switch}" for side in DI2_SIDES for switch in DI2_SWITCHES)
DI2_CHANNEL_KEYS = tuple(f"di2_ch{channel}" for channel in range(1, 5))
DI2_KEYS = DI2_BUTTON_KEYS + DI2_CHANNEL_KEYS
CONTROLLER_KEYS = PAIR_KEYS + DI2_KEYS
MODELS = {"click_v2_right": RIGHT_KEYS, "click_v1": CLICK_V1_KEYS, "click_v2_pair": PAIR_KEYS}
# Which controllers Swift Click listens to, chosen at any time on the Controller page.
DEVICES = ("click", "di2", "both")
DI2_INPUTS = ("buttons", "dfly")
DI2_DEFAULTS = {"address": "", "name": "", "input": "buttons", "passkey": "000000"}
# Controller filter chosen on the Controller page; "auto" accepts either model.
PREFERRED_MODELS = ("auto",) + tuple(MODELS)
GESTURES = ("short", "double", "long", "hold")
JUNCTION_SIDES = ("left", "straight", "right")
INTENSITY_CLICKS_MAX = 10  # MyWhoosh changes ERG intensity by 1 % per click.
GESTURE_NAMES = {"short":"Simple", "double":"Double", "long":"Long", "hold":"Continuous hold"}
ACTIONS = {"none": (None,"None"), "shift_up": (1,"Gear up"), "shift_down": (2,"Gear down"),
           "volume_down": (None,"Volume down"), "volume_up": (None,"Volume up"),
           "media_previous": (None,"Previous track"), "media_next": (None,"Next track"),
           "media_play_pause": (None,"Play / pause"), "seek_back": (None,"Seek backward"),
           "volume_mute": (None,"Mute / unmute"),
           "seek_forward": (None,"Seek forward"), "mouse_click": (None,"Left click"),
           "mouse_position": (None,"Click saved position"),
           "whoosh_left": (None,"Move left"),
           "whoosh_right": (None,"Move right"),
           "junction_left": (None,"Junction left"), "junction_straight": (None,"Junction straight"),
           "junction_right": (None,"Junction right"), "junction_next": (None,"Junction next direction"),
           "intensity_down": (None,"ERG intensity −"), "intensity_up": (None,"ERG intensity +"),
           "switch_windows": (None,"Switch windows"), "routine": (None,"Run routine"),
           "key_shortcut": (None,"Keyboard shortcut"),
           "capture_screenshot": (None,"Screenshot"), "capture_record": (None,"Start / stop recording"),
           "capture_replay": (None,"Save last 30 seconds")}
# Riding app buttons from the OpenBikeControl list, offered when the connected app accepts them.
OBC_ACTIONS = {"obc_brake": (0x1A,"Brake"), "obc_pause": (0x33,"Pause"), "obc_resume": (0x34,"Resume"),
               "obc_skip_interval": (0x32,"Next interval"), "obc_previous_interval": (0x36,"Previous interval"),
               "obc_difficulty_up": (0x30,"Difficulty +"), "obc_difficulty_down": (0x31,"Difficulty −"),
               "obc_u_turn": (0x37,"U-turn"), "obc_camera": (0x40,"Camera view"),
               "obc_hud": (0x44,"Show / hide HUD"), "obc_map": (0x45,"Show / hide map"),
               "obc_power_up_1": (0x50,"Power-up 1"), "obc_power_up_2": (0x51,"Power-up 2"),
               "obc_power_up_3": (0x52,"Power-up 3"), "obc_cruise": (0x3C,"Cruise control")}
ACTIONS.update(OBC_ACTIONS)
ASSIGNABLE = tuple(ACTIONS)
REPEATABLE = ("volume_down","volume_up","seek_back","seek_forward","whoosh_left","whoosh_right","obc_brake","none")
CURRENT_SCHEMA = 9
# Screenshots and recordings: an empty folder means the default Videos/Swift Click folder.
CAPTURE_SOURCES = ("mywhoosh", "screen")
# folder_confirmed: the person has been asked where captures go (first Capture action).
CAPTURE_DEFAULTS = {"folder": "", "source": "mywhoosh", "folder_confirmed": False}
TIMING_DEFAULTS = {"double_ms":300,"long_ms":650,"hold_ms":1500,"volume_repeat_ms":150,"video_repeat_ms":400}
TIMING_LIMITS = {"double_ms":(100,600,25),"long_ms":(200,2000,50),"hold_ms":(500,5000,50),"volume_repeat_ms":(80,500,10),"video_repeat_ms":(150,2000,50)}
STEP_ACTIONS = {"open":"Open", "activate":"Activate", "minimize":"Minimize", "close":"Close window",
                "switch":"Switch between windows", "click":"Click position", "seek_back":"Seek backward",
                "seek_forward":"Seek forward", "wait":"Wait"}
DEFAULT = {"schema":CURRENT_SCHEMA,"address":"","left_address":"","model":"click_v2_right","preferred_model":"auto","idle_recovery_s":45,
           "devices":"click","di2":copy.deepcopy(DI2_DEFAULTS),
           "buttons":{key:{kind:"none" for kind in GESTURES} for key in CONTROLLER_KEYS},
           "enabled":{key:{kind:kind == "short" for kind in GESTURES} for key in CONTROLLER_KEYS},
           "positions":{}, "windows":{}, "window_roles":{}, "routines":{},"timings":copy.deepcopy(TIMING_DEFAULTS),
           "navigation":{"press_ms":500,"route_via":"network","intensity_clicks":1},
           "capture":copy.deepcopy(CAPTURE_DEFAULTS),
           # Named button configurations; "buttons" and "enabled" above are the active one's, live.
           "profiles":{}, "profile":""}
PROFILE_NAME_MAX = 40


def model_keys(config):
    """Buttons physically present on the saved controller model."""
    return MODELS.get(config.get("model"), RIGHT_KEYS)


def uses_click(config):
    return config.get("devices", "click") in ("click", "both")


def uses_di2(config):
    return config.get("devices", "click") in ("di2", "both")


def di2_keys(config):
    """Di2 keys for the chosen input: lever switches or D-Fly channels."""
    return DI2_CHANNEL_KEYS if config.get("di2", {}).get("input") == "dfly" else DI2_BUTTON_KEYS


def active_keys(config):
    """Every key whose presses Swift Click currently listens to."""
    return (model_keys(config) if uses_click(config) else ()) + (di2_keys(config) if uses_di2(config) else ())


def role_ref(config, role):
    return config.get("window_roles",{}).get(role,role)


def routine_steps(routine, config):
    """Convert the previous guided format without changing its behaviour."""
    if "steps" in routine:
        return copy.deepcopy(routine["steps"])
    target = role_ref(config,routine["target"])
    action = routine["action"]
    steps = [{"action":"activate","window_id":target}]
    if action == "mouse_position":
        steps.append({"action":"click","window_id":target,"position_id":routine["position_id"]})
    elif action in ("seek_back","seek_forward"):
        steps.append({"action":action,"window_id":target})
    return steps


def routine_references(routine, config, *, window_id=None, position_id=None):
    return any((window_id is not None and window_id in (s.get("window_id"),s.get("other_window_id"))) or
               (position_id is not None and s.get("position_id") == position_id) for s in routine_steps(routine,config))


def step_problem(step, config):
    if step["action"] != "wait":
        if step.get("window_id") not in config["windows"]:
            return "Choose a window"
        target = config["windows"][step["window_id"]]
        from swift_click.core.destinations import protected_game
        if step["action"] in ("minimize", "close") and protected_game(target, config, step["window_id"]):
            return "Routines cannot close or minimize MyWhoosh"
        if target.get("needs_review"):
            return "Review this destination in Applications and media"
        if step["action"] in ("minimize", "close") and target.get("kind") == "website":
            return "Choose an entire window for this action"
        if step["action"] in ("minimize", "close") and config["windows"][step["window_id"]].get("tab_match"):
            return "Choose an entire window for this action"
        if step["action"] == "switch" and (step.get("other_window_id") not in config["windows"] or step["other_window_id"] == step["window_id"]):
            return "Choose two different windows"
        if step["action"] == "click" and step.get("position_id") not in config["positions"]:
            return "Choose a saved position"
    return ""


def enabled_gestures(config, key):
    """Legacy in-memory callers use the pre-1.1 inference; persisted data is explicit."""
    mapping = config["buttons"][key]
    return {kind: config.get("enabled",{}).get(key,{}).get(kind,
                kind == "short" or (kind != "double" and action_id(mapping.get(kind,"none")) != "none"))
            for kind in GESTURES}


def action_id(binding):
    return binding.get("action") if isinstance(binding,dict) else binding


def validate_position(point):
    if not isinstance(point,dict) or not isinstance(point.get("name"),str) or not point["name"].strip() or len(point["name"]) > 60:
        raise ValueError("Position name required (60 characters maximum)")
    screen = point.get("screen")
    if not isinstance(screen,dict) or any(not isinstance(screen.get(k),str) or not screen[k] for k in ("device","identity")):
        raise ValueError("Invalid display")
    for key in ("width","height","dpi_x","dpi_y"):
        if type(screen.get(key)) is not int or screen[key] <= 0:
            raise ValueError("Invalid display dimensions")
    for key,limit in (("x",screen["width"]),("y",screen["height"])):
        if type(point.get(key)) is not int or not 0 <= point[key] < limit:
            raise ValueError("Position outside the display")
    if "window" in point:
        window = point["window"]
        if (not isinstance(window, dict) or set(window) != {"path", "title"}
                or any(not isinstance(value, str) or not value for value in window.values())):
            raise ValueError("Invalid captured window")
    if "anchor" in point:
        anchor = point["anchor"]
        if (not isinstance(anchor, dict) or set(anchor) != {"dx", "dy", "w", "h", "fx", "fy"} or "window" not in point
                or any(type(anchor[k]) is not int for k in ("dx", "dy", "w", "h"))
                or any(type(anchor[k]) is not float or not 0 <= anchor[k] < 1 for k in ("fx", "fy"))
                or anchor["w"] <= 0 or anchor["h"] <= 0
                or not 0 <= anchor["dx"] < anchor["w"] or not 0 <= anchor["dy"] < anchor["h"]):
            raise ValueError("Invalid captured window")
    if "window_id" in point and not isinstance(point["window_id"], str):
        raise ValueError("Invalid captured window")
    if "preview" in point:
        preview = point["preview"]
        if not isinstance(preview, str) or not 0 < len(preview) <= 65536 or not preview.isascii():
            raise ValueError("Invalid position preview")


def validate(config):
    """Normalize supported saved data and expose malformed structures as ValueError."""
    try:
        return _validate(config)
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError("Invalid configuration structure") from exc


def _validate(config):
    if not isinstance(config,dict) or not isinstance(config.get("address"),str):
        raise ValueError("Bluetooth address missing")
    result = copy.deepcopy(config)
    timings = result.setdefault("timings",copy.deepcopy(TIMING_DEFAULTS))
    if not isinstance(timings,dict) or set(timings) != set(TIMING_DEFAULTS):
        raise ValueError("Invalid gesture timing settings")
    for key,value in timings.items():
        low,high,_ = TIMING_LIMITS[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError("Gesture timing outside the allowed range")
    if timings['hold_ms'] < timings['long_ms']+100:
        raise ValueError("Continuous hold must start at least 100 ms after Long")
    schema = result.get("schema",1)
    if type(schema) is not int or schema not in (1,2,3,4,5,6,7,8,9):
        raise ValueError("Unsupported configuration version")
    navigation = result.setdefault("navigation", {"press_ms":500})
    if not isinstance(navigation,dict):
        raise ValueError("Route key duration must be between 100 and 2000 ms")
    navigation.setdefault("press_ms", 500)
    navigation.setdefault("route_via", "network")
    navigation.setdefault("intensity_clicks", 1)
    junctions = navigation.get("junctions", {})
    if not isinstance(junctions, dict) or not set(junctions) <= set(JUNCTION_SIDES):
        raise ValueError("Invalid junction buttons")
    if "junctions" in navigation:
        # A deleted position simply leaves that junction button to capture again.
        navigation["junctions"] = {side: ref for side, ref in junctions.items()
                                   if isinstance(ref, str) and ref in result.get("positions", {})}
    if not set(navigation) - {"junctions"} == {"press_ms","route_via","intensity_clicks"} or type(navigation["press_ms"]) is not int or not 100 <= navigation["press_ms"] <= 2000:
        raise ValueError("Route key duration must be between 100 and 2000 ms")
    if type(navigation["intensity_clicks"]) is not int or not 1 <= navigation["intensity_clicks"] <= INTENSITY_CLICKS_MAX:
        raise ValueError("ERG intensity step must be between 1 and 10 %")
    if navigation["route_via"] not in ("network","keyboard"):
        raise ValueError("Choose how MyWhoosh directions are sent")
    capture = result.setdefault("capture", copy.deepcopy(CAPTURE_DEFAULTS))
    if not isinstance(capture, dict) or not set(capture) <= set(CAPTURE_DEFAULTS):
        raise ValueError("Invalid capture settings")
    for key, value in CAPTURE_DEFAULTS.items():
        capture.setdefault(key, value)
    if not isinstance(capture["folder"], str) or len(capture["folder"]) > 1024 or "\0" in capture["folder"]:
        raise ValueError("Invalid capture folder")
    if capture["source"] not in CAPTURE_SOURCES:
        raise ValueError("Choose what to capture")
    if type(capture["folder_confirmed"]) is not bool:
        raise ValueError("Invalid capture settings")
    if schema == 1:
        result["schema"] = 2
        result["buttons"] = copy.deepcopy(DEFAULT["buttons"])
        result["positions"] = {}
    if schema < 3:
        result["schema"] = 3
        result["enabled"] = {}
        if not isinstance(result.get("buttons"),dict) or set(result["buttons"]) - {"minus"} - set(DI2_KEYS) != set(RIGHT_KEYS):
            raise ValueError("All five buttons must be configured")
        for key, mapping in result["buttons"].items():
            if not isinstance(mapping,dict):
                raise ValueError("Invalid button assignments")
            mapping["double"] = "none"
            result["enabled"][key] = {kind:kind == "short" or
                (kind != "double" and action_id(mapping.get(kind,"none")) != "none") for kind in GESTURES}
        result.setdefault("windows",{})
        result.setdefault("routines",{})
    if schema < 6:
        # 3.6 adds the Click V1 minus button; existing assignments stay unchanged.
        if isinstance(result.get("buttons"),dict):
            result["buttons"].setdefault("minus",copy.deepcopy(DEFAULT["buttons"]["minus"]))
        if isinstance(result.get("enabled"),dict):
            result["enabled"].setdefault("minus",copy.deepcopy(DEFAULT["enabled"]["minus"]))
        result.setdefault("model","click_v2_right")
    if schema < 7:
        # Shimano Di2 joins the Click: existing users keep listening to the Click only.
        for section in ("buttons","enabled"):
            if isinstance(result.get(section),dict):
                for key in DI2_KEYS:
                    result[section].setdefault(key,copy.deepcopy(DEFAULT[section][key]))
        result.setdefault("devices","click")
        result.setdefault("di2",copy.deepcopy(DI2_DEFAULTS))
    if schema < 9:
        # A Click V2 pair adds the left pod's D-pad; its minus reuses the existing minus key.
        result.setdefault("left_address","")
        for section in ("buttons","enabled"):
            if isinstance(result.get(section),dict):
                for key in LEFT_KEYS:
                    if key != "minus":
                        result[section].setdefault(key,copy.deepcopy(DEFAULT[section][key]))
    for section in ("buttons","enabled"):
        if isinstance(result.get(section),dict):
            for key in OBSOLETE_DI2_KEYS:
                result[section].pop(key,None)
    if result.get("devices") not in DEVICES:
        raise ValueError("Choose which controllers to use")
    di2 = result.get("di2")
    if not isinstance(di2,dict) or set(di2) != set(DI2_DEFAULTS):
        raise ValueError("Invalid Di2 settings")
    if not isinstance(di2["address"],str) or not isinstance(di2["name"],str) or len(di2["name"]) > 60:
        raise ValueError("Invalid Di2 settings")
    if di2["input"] not in DI2_INPUTS:
        raise ValueError("Choose how the Di2 sends its buttons")
    if not isinstance(di2["passkey"],str) or len(di2["passkey"]) != 6 or not di2["passkey"].isascii() or not di2["passkey"].isdigit():
        raise ValueError("The Di2 passkey has six digits")
    if result.get("model") not in MODELS:
        raise ValueError("Unknown controller model")
    if result.setdefault("preferred_model","auto") not in PREFERRED_MODELS:
        raise ValueError("Unknown preferred controller model")
    if not isinstance(result.setdefault("left_address",""),str):
        raise ValueError("Invalid left controller address")
    result["schema"] = CURRENT_SCHEMA
    result.setdefault("window_roles",{})
    for obsolete in ("media_preset","target_gear","action_durations","long_ms"):
        result.pop(obsolete,None)
    idle = result.setdefault("idle_recovery_s",45)
    if type(idle) is not int or (idle != 0 and not 30 <= idle <= 55):
        raise ValueError("Invalid Bluetooth reconnection interval")
    points = result.get("positions")
    if not isinstance(points,dict):
        raise ValueError("Invalid positions")
    for ident, point in points.items():
        if str(uuid.UUID(ident)) != ident:
            raise ValueError("Invalid position ID")
        validate_position(point)
    if not isinstance(result.get("buttons"),dict) or set(result["buttons"]) != set(CONTROLLER_KEYS):
        raise ValueError("All buttons must be configured")
    windows = result.get("windows")
    if not isinstance(windows,dict):
        raise ValueError("Invalid window targets")
    for ident,target in windows.items():
        if ident not in ("mywhoosh","video") and (not isinstance(ident,str) or str(uuid.UUID(ident)) != ident):
            raise ValueError("Invalid window ID")
        if not isinstance(target,dict) or not {"path","title"} <= set(target) or not set(target) <= {"path","title","name","app_id","tab_match","kind","url","needs_review"} or any(not isinstance(target[k],str) or not target[k] for k in ("path","title")):
            raise ValueError("Select a window")
        from swift_click.core.destinations import migrate_target, website_url
        migrate_target(target)
        if target["kind"] not in ("application", "website", "legacy") or type(target.get("needs_review", False)) is not bool:
            raise ValueError("Invalid destination type")
        if target["kind"] == "website":
            from swift_click.system.browser_tabs import supported
            if not supported(target["path"]):
                from swift_click.system.browser_tabs import unsupported_message
                raise ValueError(unsupported_message())
            target["url"] = website_url(target.get("url", ""))
            target.pop("tab_match", None)
        target.setdefault("name",{"mywhoosh":"MyWhoosh","video":"Video"}.get(ident,target["title"][:60]))
        if not isinstance(target["name"],str) or not 1 <= len(target["name"].strip()) <= 60 or not isinstance(target.get("app_id",""),str):
            raise ValueError("Window name required (60 characters maximum)")
        if 'tab_match' in target:
            from swift_click.system.browser_tabs import supported
            if not supported(target['path']) or not isinstance(target['tab_match'],str) or not 1<=len(target['tab_match'].strip())<=300:
                raise ValueError('Select a browser tab')
    roles = result["window_roles"]
    if not isinstance(roles,dict) or not set(roles) <= {"mywhoosh","video"} or any(ref is not None and ref not in windows for ref in roles.values()):
        raise ValueError("Invalid default windows")
    for role in ("mywhoosh","video"):
        if role in windows:
            roles.setdefault(role,role)
    routines = result.get("routines")
    if not isinstance(routines,dict):
        raise ValueError("Invalid routines")
    for ident, routine in routines.items():
        if str(uuid.UUID(ident)) != ident or not isinstance(routine,dict):
            raise ValueError("Invalid routine")
        if not isinstance(routine["name"],str) or not 1 <= len(routine["name"].strip()) <= 60:
            raise ValueError("Routine name required (60 characters maximum)")
        if "steps" not in routine:
            if set(routine) != {"name","target","action","return","position_id"} or routine["target"] not in ("mywhoosh","video") or routine["action"] not in ("show","seek_back","seek_forward","mouse_position"):
                raise ValueError("Invalid routine fields")
            result["routines"][ident] = routine = {"name":routine["name"],"return":routine["return"],"steps":routine_steps(routine,result)}
        if set(routine) != {"name","steps","return"} or type(routine["return"]) is not bool:
            raise ValueError("Invalid routine fields")
        if not isinstance(routine["steps"],list) or not 1 <= len(routine["steps"]) <= 32:
            raise ValueError("A routine needs 1 to 32 steps")
        for step in routine["steps"]:
            if not isinstance(step,dict) or step.get("action") not in STEP_ACTIONS:
                raise ValueError("Invalid routine action")
            action = step["action"]
            fields = {"action","seconds"} if action == "wait" else {"action","window_id"}
            if action == "switch": fields.add("other_window_id")
            if action == "click": fields.add("position_id")
            if set(step) != fields:
                raise ValueError("Invalid step fields")
            if action == "wait":
                if type(step["seconds"]) not in (int,float) or not .1 <= step["seconds"] <= 10:
                    raise ValueError("Wait must be between 0.1 and 10 seconds")
            else:
                for field in fields - {"action"}:
                    ref = step[field]
                    valid = windows if "window" in field else points
                    if ref is not None and ref not in valid and not ("window" in field and ref in ("mywhoosh","video")):
                        raise ValueError("Invalid step reference")
        # A final switch is persistent: returning would immediately undo it.
        if routine["steps"][-1]["action"] == "switch":
            routine["return"] = False
    enabled = result.get("enabled")
    if not isinstance(enabled,dict) or set(enabled) != set(CONTROLLER_KEYS):
        raise ValueError("Missing enabled gestures")
    for flags in enabled.values():
        if not isinstance(flags,dict) or set(flags) != set(GESTURES) or any(type(v) is not bool for v in flags.values()):
            raise ValueError("Invalid enabled gestures")
    for gestures in result["buttons"].values():
        if not isinstance(gestures,dict) or set(gestures) != set(GESTURES):
            raise ValueError("Each button requires four gestures")
        for kind,binding in gestures.items():
            check_binding(kind, binding, points, routines)
    validate_profiles(result, points, routines)
    if schema < 8:
        mark_default_profiles(result)
    return result


def check_binding(kind, binding, points, routines):
    action = action_id(binding)
    if action not in (REPEATABLE if kind == "hold" else ASSIGNABLE):
        raise ValueError("Action not allowed for this gesture")
    if action == "mouse_position":
        if not isinstance(binding,dict) or set(binding) != {"action","position_id"} or binding["position_id"] not in points:
            raise ValueError("Choose a saved position")
    elif action == "routine":
        if not isinstance(binding,dict) or set(binding) != {"action","routine_id"} or binding["routine_id"] not in routines:
            raise ValueError("Choose a routine")
    elif action == "key_shortcut":
        from swift_click.system.keyboard_shortcuts import validate_shortcut
        validate_shortcut(binding)
    elif not isinstance(binding,str):
        raise ValueError("Invalid assignment")


def stored_assignments(buttons, enabled, points, routines):
    """A saved configuration's assignments, repaired rather than refused.

    Only the active configuration is checked as it is edited: in the others, a deleted position or
    routine, or a button unknown to this version, simply becomes None."""
    buttons = buttons if isinstance(buttons, dict) else {}
    enabled = enabled if isinstance(enabled, dict) else {}
    clean_buttons, clean_enabled = copy.deepcopy(DEFAULT["buttons"]), copy.deepcopy(DEFAULT["enabled"])
    for key in CONTROLLER_KEYS:
        gestures, flags = buttons.get(key), enabled.get(key)
        for kind in GESTURES:
            if isinstance(gestures, dict) and kind in gestures:
                try:
                    check_binding(kind, gestures[kind], points, routines)
                except (ValueError, TypeError, KeyError, AttributeError):
                    pass
                else:
                    clean_buttons[key][kind] = copy.deepcopy(gestures[kind])
            if isinstance(flags, dict) and type(flags.get(kind)) is bool:
                clean_enabled[key][kind] = flags[kind]
    return clean_buttons, clean_enabled


def validate_profiles(result, points, routines):
    from swift_click.core.riding_app import APPS
    profiles = result.setdefault("profiles", {})
    if not isinstance(profiles, dict):
        raise ValueError("Invalid configurations")
    flagged = set()
    for ident, profile in profiles.items():
        if not isinstance(ident, str) or str(uuid.UUID(ident)) != ident or not isinstance(profile, dict):
            raise ValueError("Invalid configuration")
        name = profile.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= PROFILE_NAME_MAX:
            raise ValueError("Configuration name required (40 characters maximum)")
        if profile.get("app") not in APPS:
            raise ValueError("Invalid configuration")
        used = profile.setdefault("used", 0)
        if type(used) is not int or used < 0:
            raise ValueError("Invalid configuration")
        buttons, enabled = stored_assignments(profile.get("buttons"), profile.get("enabled"), points, routines)
        clean = {"name": name, "app": profile["app"], "used": used, "buttons": buttons, "enabled": enabled}
        # The built-in configuration of its app, shown as "Default": one per app at most.
        if profile.get("default") is True and profile["app"] not in flagged:
            flagged.add(profile["app"])
            clean["default"] = True
        profiles[ident] = clean
    if result.setdefault("profile", "") not in profiles:
        result["profile"] = ""


def mark_default_profiles(result):
    """Schema 8: the configuration Swift Click made for each app was named after the app; it now
    shows as "Default". The stored name and the assignments stay; configurations the rider named
    keep their names."""
    from swift_click.core.riding_app import NAMES
    flagged = {profile["app"] for profile in result["profiles"].values() if profile.get("default")}
    for profile in result["profiles"].values():
        app = profile["app"]
        if app not in flagged and profile["name"].strip() == NAMES[app]:
            flagged.add(app)
            profile["default"] = True


def write_config(path, config):
    """Replace a file atomically after its complete contents reach the filesystem."""
    payload = json.dumps(config, ensure_ascii=False, indent=2, allow_nan=False)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as file:
            temporary = file.name
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)
