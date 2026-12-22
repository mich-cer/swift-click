"""Release gates independent of the interface and Bluetooth hardware."""
import html
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release.artifacts import verify_payload
from release.prepare import version_tuple

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_windows_version_is_bounded_and_unambiguous(self):
        self.assertEqual(version_tuple("0.15.0"), (0, 15, 0, 0))
        for version in ("0.15", "0.15.0-beta", "65536.0.0", "0.1.2\nmalformed"):
            with self.assertRaises(ValueError):
                version_tuple(version)

    def test_payload_check_covers_every_bundled_file(self):
        import re
        from glob import glob

        from release import artifacts
        spec = (artifacts.ROOT / "release/SwiftClick.spec").read_text(encoding="utf8")
        datas = re.search(r"DATAS = \[(.*?)\n\]", spec, re.DOTALL).group(1)
        bundled = []
        for source, folder in re.findall(r"\('([^']+)',\s*'([^']+)'\)", datas):
            for path in glob(str(artifacts.ROOT / source)):
                name = Path(path).name
                bundled.append(f"_internal/{name}" if folder == "." else f"_internal/{folder}/{name}")
        captured = []
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(Path, "is_file", lambda self: captured.append(self) or False):
            with self.assertRaises(ValueError):
                verify_payload(Path(temporary), "0.15.0")
        checked = {path.relative_to(temporary).as_posix() for path in captured}
        self.assertGreater(len(bundled), 8)
        self.assertEqual(sorted(set(bundled) - checked), [])

    def test_lock_files_skip_comments_and_share_versions(self):
        from release.notices import ROOT, locked
        windows = dict(locked(ROOT / "requirements/windows.lock.txt"))
        mac = dict(locked(ROOT / "requirements/macos.lock.txt"))
        self.assertIn("bleak", mac)
        normal = lambda name: name.lower().replace("_", "-")
        windows = {normal(k): v for k, v in windows.items()}
        for name, version in mac.items():
            # PySide6 stays on 6.11 on macOS: 6.12 publishes macOS 14+ wheels only.
            if normal(name) in windows and normal(name) not in ("pyside6-addons", "pyside6-essentials", "shiboken6"):
                self.assertEqual(windows[normal(name)], version, name)

    def test_licenses_are_found_beside_the_exe_and_in_the_mac_bundle(self):
        from swift_click.ui.about_view import notices_dir
        self.assertEqual(notices_dir("win32", "C:/App/SwiftClick.exe", True), Path("C:/App/notices"))
        self.assertEqual(notices_dir("darwin", "/Applications/Swift Click.app/Contents/MacOS/SwiftClick", True),
                         Path("/Applications/Swift Click.app/Contents/Resources/notices"))

    def test_incomplete_payload_cannot_be_published(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "Paquet incomplet"):
                verify_payload(Path(temporary), "0.15.0")


class PublicConsistencyTests(unittest.TestCase):
    """The website, the app and the two Windows packages must tell the same story."""

#    def test_website_downloads_match_the_version(self):
#        version = (ROOT / "VERSION").read_text().strip()
#        pages = sorted((ROOT / "site").glob("**/*.html"))
#        self.assertGreater(len(pages), 2)
#        for page in pages:
#            text = page.read_text(encoding="utf8")
#            for tag, name in re.findall(r"releases/download/v([^/\"]+)/SwiftClick-([0-9.]+)-", text):
#                self.assertEqual((tag, name), (version, version), page)
#            for found in re.findall(r'"softwareVersion": "([^"]+)"', text):
#                self.assertEqual(found, version, page)

    def test_faq_markup_only_asks_visible_questions(self):
        for page in sorted((ROOT / "site").glob("**/*.html")):
            text = page.read_text(encoding="utf8")
            visible = {html.unescape(re.sub(r"<[^>]+>", "", summary)).strip()
                       for summary in re.findall(r"<summary>(.*?)</summary>", text, re.DOTALL)}
            for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.DOTALL):
                data = json.loads(block)
                if data.get("@type") == "FAQPage":
                    asked = {question["name"] for question in data["mainEntity"]}
                    self.assertEqual(sorted(asked - visible), [], page)

    def test_app_website_is_the_site_domain(self):
        product = json.loads((ROOT / "swift_click/resources/product.json").read_text(encoding="utf8"))
        domain = (ROOT / "site/CNAME").read_text().strip()
        self.assertEqual(product["website"], f"https://{domain}/")

    def test_store_package_and_installer_share_the_windows_floor(self):
        installer = (ROOT / "release/windows/SwiftClick.iss").read_text(encoding="utf8")
        store = (ROOT / "release/windows/msix/AppxManifest.xml").read_text(encoding="utf8")
        build = re.search(r"^MinVersion=10\.0\.(\d+)\s*$", installer, re.MULTILINE).group(1)
        self.assertEqual(re.search(r'MinVersion="10\.0\.(\d+)\.0"', store).group(1), build)


if __name__ == "__main__":
    unittest.main()
