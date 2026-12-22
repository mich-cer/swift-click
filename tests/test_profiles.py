"""Named button configurations, each for one riding app."""
import copy
import unittest
import uuid

from swift_click.core import profiles
from swift_click.core.settings import CURRENT_SCHEMA, DEFAULT, validate


def fresh():
    return profiles.ensure(validate(copy.deepcopy(DEFAULT)), "mywhoosh", "MyWhoosh")


class ProfileTests(unittest.TestCase):
    def test_the_first_configuration_keeps_the_assignments_in_use(self):
        config = copy.deepcopy(DEFAULT)
        config["buttons"]["a"]["short"] = "shift_up"
        config = profiles.ensure(validate(config), "mywhoosh", "MyWhoosh")
        self.assertEqual(profiles.active(config)["name"], "MyWhoosh")
        self.assertEqual(profiles.active(config)["buttons"]["a"]["short"], "shift_up")
        self.assertEqual(config["buttons"]["a"]["short"], "shift_up")
        self.assertIs(profiles.ensure(config, "tpv", "TPV"), config)

    def test_a_fresh_setup_starts_with_the_app_defaults(self):
        config = fresh()
        # The layout the website shows for MyWhoosh.
        buttons = config["buttons"]
        self.assertEqual((buttons["y"]["short"], buttons["y"]["double"], buttons["y"]["long"]),
                         ("shift_up", "junction_straight", "intensity_up"))
        self.assertEqual((buttons["z"]["short"], buttons["z"]["long"], buttons["z"]["hold"]),
                         ("junction_left", "media_previous", "whoosh_left"))
        self.assertEqual((buttons["b"]["short"], buttons["b"]["long"]), ("shift_down", "intensity_down"))
        self.assertEqual((buttons["plus"]["short"], buttons["plus"]["double"], buttons["plus"]["long"]),
                         ("media_play_pause", "capture_screenshot", "capture_replay"))
        self.assertEqual(buttons["di2_right_outer"]["short"], "shift_down")
        # Every assigned press is switched on, and nothing else.
        for key, gestures in buttons.items():
            for kind, action in gestures.items():
                self.assertEqual(config["enabled"][key][kind], kind == "short" or action != "none", (key, kind))
        self.assertEqual(validate(config)["buttons"], config["buttons"])
        for app in ("mywhoosh", "tpv"):
            validate(dict(copy.deepcopy(config), **profiles.defaults(app)))

    def test_a_click_v1_shifts_with_both_its_buttons(self):
        start = profiles.defaults("mywhoosh", "click_v1")
        self.assertEqual((start["buttons"]["plus"]["short"], start["buttons"]["minus"]["short"]), ("shift_up", "shift_down"))
        self.assertFalse(any(start["enabled"]["plus"][kind] for kind in ("double", "long", "hold")))

    def test_di2_small_paddles_make_it_harder(self):
        # Right paddles shift; left ones set the app's intensity or difficulty (bike test, 2026-12-16).
        expected = {"mywhoosh": ("intensity_up", "intensity_down"),
                    "tpv": ("obc_difficulty_up", "obc_difficulty_down"),
                    "incyclist": ("obc_difficulty_up", "obc_difficulty_down")}
        for app, (left_inner, left_outer) in expected.items():
            buttons = profiles.defaults(app)["buttons"]
            self.assertEqual((buttons["di2_right_inner"]["short"], buttons["di2_right_outer"]["short"]),
                             ("shift_up", "shift_down"), app)
            self.assertEqual((buttons["di2_left_inner"]["short"], buttons["di2_left_outer"]["short"]),
                             (left_inner, left_outer), app)

    def test_another_app_starts_from_its_own_defaults(self):
        config = fresh()
        config["buttons"]["a"]["short"] = "junction_left"
        config["buttons"]["y"]["short"] = "intensity_up"
        config["buttons"]["z"]["short"] = "shift_down"
        config = profiles.for_app(validate(config), "tpv", "TPV")
        self.assertEqual(profiles.active(config)["app"], "tpv")
        self.assertEqual((config["buttons"]["a"]["short"], config["buttons"]["y"]["short"]),
                         ("obc_hud", "shift_up"))
        self.assertEqual((config["buttons"]["z"]["short"], config["buttons"]["z"]["hold"]), ("obc_camera", "obc_brake"))
        # Back to MyWhoosh: its own configuration returns whole.
        config = profiles.for_app(validate(config), "mywhoosh", "MyWhoosh")
        self.assertEqual(config["buttons"]["a"]["short"], "junction_left")
        self.assertEqual(config["buttons"]["y"]["short"], "intensity_up")

    def test_the_last_configuration_used_with_an_app_comes_back(self):
        config = fresh()
        config, erg = profiles.create(config, "ERG", "mywhoosh")
        config["buttons"]["a"]["short"] = "intensity_up"
        config = profiles.for_app(validate(config), "tpv", "TPV")
        config = profiles.for_app(validate(config), "mywhoosh", "MyWhoosh")
        self.assertEqual(config["profile"], erg)
        self.assertEqual(config["buttons"]["a"]["short"], "intensity_up")

    def test_deleting_the_active_configuration_switches_to_another(self):
        config = fresh()
        with self.assertRaises(ValueError):
            profiles.delete(config, config["profile"])
        first = config["profile"]
        config, erg = profiles.create(config, "ERG", "mywhoosh")
        config["buttons"]["b"]["short"] = "volume_up"
        config = profiles.delete(validate(config), erg)
        self.assertEqual(config["profile"], first)
        self.assertEqual(config["buttons"]["b"]["short"], "shift_down")
        self.assertEqual(list(config["profiles"]), [first])

    def test_each_app_keeps_its_last_configuration(self):
        config = fresh()
        config = profiles.for_app(validate(config), "tpv", "TPV")
        mywhoosh = next(ident for ident, p in config["profiles"].items() if p["app"] == "mywhoosh")
        # The other app's only configuration is not deleted either.
        with self.assertRaises(ValueError):
            profiles.delete(config, mywhoosh)

    def test_the_configurations_swift_click_makes_show_as_default(self):
        config = fresh()
        mywhoosh = profiles.active(config)
        self.assertTrue(profiles.is_default(mywhoosh))
        self.assertEqual(profiles.label(mywhoosh), "Default")
        self.assertEqual(mywhoosh["name"], "MyWhoosh")
        config = profiles.for_app(validate(config), "tpv", "TPV")
        self.assertEqual(profiles.label(profiles.active(config)), "Default")
        # One the rider makes keeps the name given.
        config, erg = profiles.create(config, "ERG", "tpv")
        self.assertFalse(profiles.is_default(config["profiles"][erg]))
        self.assertEqual(profiles.label(config["profiles"][erg]), "ERG")
        # The flag survives saving and loading.
        loaded = validate(config)
        self.assertEqual([profiles.label(p) for _, p in profiles.ordered(loaded)], ["Default", "Default", "ERG"])

    def test_renaming_the_default_configuration_makes_it_the_riders(self):
        config = fresh()
        ident = config["profile"]
        config = validate(profiles.rename(config, ident, "Mine"))
        self.assertFalse(profiles.is_default(config["profiles"][ident]))
        self.assertEqual(profiles.label(config["profiles"][ident]), "Mine")

    def test_only_the_chosen_apps_configurations_are_listed(self):
        config = fresh()
        config, erg = profiles.create(config, "ERG", "mywhoosh")
        config = profiles.for_app(validate(config), "tpv", "TPV")
        self.assertEqual([p["name"] for _, p in profiles.ordered(config, "mywhoosh")], ["MyWhoosh", "ERG"])
        self.assertEqual([p["app"] for _, p in profiles.ordered(config, "tpv")], ["tpv"])
        self.assertEqual(len(profiles.ordered(config)), 3)

    def test_schema_7_configurations_named_after_their_app_become_default(self):
        config = fresh()
        config = profiles.for_app(validate(config), "tpv", "TPV")
        config = profiles.for_app(validate(config), "incyclist", "Incyclist")
        config, mine = profiles.create(config, "Free ride", "mywhoosh")
        config["buttons"]["a"]["short"] = "volume_up"
        config = profiles.activate(config, mine)
        for profile in config["profiles"].values():
            profile.pop("default", None)
        old = copy.deepcopy(config)
        old["schema"] = 7
        loaded = validate(old)
        self.assertEqual(loaded["schema"], CURRENT_SCHEMA)
        by_name = {p["name"]: p for p in loaded["profiles"].values()}
        self.assertEqual(set(by_name), {"MyWhoosh", "TPV", "Incyclist", "Free ride"})
        for name in ("MyWhoosh", "TPV", "Incyclist"):
            self.assertTrue(profiles.is_default(by_name[name]), name)
            self.assertEqual(profiles.label(by_name[name]), "Default")
        # A configuration the rider named keeps its name; assignments are untouched.
        self.assertFalse(profiles.is_default(by_name["Free ride"]))
        self.assertEqual(loaded["profile"], mine)
        for ident, profile in old["profiles"].items():
            self.assertEqual(loaded["profiles"][ident]["buttons"], profile["buttons"])
            self.assertEqual(loaded["profiles"][ident]["enabled"], profile["enabled"])
        self.assertEqual(loaded["buttons"], old["buttons"])
        # Once migrated, a renamed default is not turned back.
        tpv = next(ident for ident, p in loaded["profiles"].items() if p["name"] == "TPV")
        renamed = validate(profiles.rename(loaded, tpv, "TPV"))
        self.assertFalse(profiles.is_default(renamed["profiles"][tpv]))

    def test_one_default_per_app_and_a_malformed_flag_is_dropped(self):
        config = fresh()
        config, second = profiles.create(config, "Second", "mywhoosh")
        config["profiles"][second]["default"] = True
        first = next(iter(config["profiles"]))
        loaded = validate(config)
        self.assertTrue(profiles.is_default(loaded["profiles"][first]))
        self.assertNotIn("default", loaded["profiles"][second])
        config["profiles"][first]["default"] = "yes"
        config["profiles"][second].pop("default")
        self.assertNotIn("default", validate(config)["profiles"][first])

    def test_saved_configurations_are_repaired_rather_than_refused(self):
        config = fresh()
        stored = config["profiles"][config["profile"]]
        stored["buttons"]["a"]["short"] = {"action": "routine", "routine_id": str(uuid.uuid4())}
        stored["buttons"].pop("b")
        stored["enabled"]["y"]["double"] = "yes"
        stored["extra"] = 1
        repaired = validate(config)["profiles"][config["profile"]]
        self.assertEqual(repaired["buttons"]["a"]["short"], "none")
        self.assertEqual(repaired["buttons"]["b"], DEFAULT["buttons"]["b"])
        self.assertIs(repaired["enabled"]["y"]["double"], False)
        self.assertNotIn("extra", repaired)

    def test_invalid_configurations_are_refused(self):
        for change in (lambda p: p.update(name=""), lambda p: p.update(name="x" * 41), lambda p: p.update(app="zwift"),
                       lambda p: p.update(used=-1)):
            config = fresh()
            change(config["profiles"][config["profile"]])
            with self.assertRaises(ValueError):
                validate(config)
        config = fresh()
        config["profile"] = str(uuid.uuid4())
        self.assertEqual(validate(config)["profile"], "")

    def test_older_settings_load_without_configurations(self):
        config = copy.deepcopy(DEFAULT)
        del config["profiles"], config["profile"]
        loaded = validate(config)
        self.assertEqual((loaded["profiles"], loaded["profile"]), ({}, ""))


if __name__ == "__main__":
    unittest.main()
