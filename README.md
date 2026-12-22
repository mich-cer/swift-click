# Swift Click

Ride **MyWhoosh, TrainingPeaks Virtual or Incyclist on Windows or Mac with a Zwift Click or Shimano Di2 levers**: the right-hand Zwift Click V2, the Zwift Click V1, or the paddles and hood buttons of a Bluetooth Di2. Swift Click turns their buttons into gear changes, lateral moves, junction choices, media controls, keyboard shortcuts, mouse clicks, screenshots and screen recordings, and complete routines, so you never have to leave the saddle to reach the keyboard or the mouse.

[Download for Windows and Mac](https://github.com/benoitzelsmann/swift-click/releases/latest) · [Microsoft Store](https://apps.microsoft.com/detail/9P98HKQ8D164) · [Website](https://swiftclick.org/) · [Community](https://www.facebook.com/groups/1113287361465366/) · [Report an issue](https://github.com/benoitzelsmann/swift-click/issues) · [Installation](docs/INSTALLATION.md) · [Compatibility](docs/COMPATIBILITY.md) · [Privacy](docs/PRIVACY.md) · [Open source (GPL-3.0)](#open-source)

<a href="https://ko-fi.com/E0R52AQP7G"><img height="36" style="border:0px;height:36px;" src="https://storage.ko-fi.com/cdn/kofi6.png?v=6" border="0" alt="Buy Me a Coffee at ko-fi.com" /></a>

> **Swift Click 4.3 is out**, for Windows and for Macs with Apple Silicon: Shimano Di2 levers as a controller, TrainingPeaks Virtual and Incyclist next to MyWhoosh, a button configuration for each riding app and a redesigned window. Using 4.1, 4.0 or 3.5? Close Swift Click and run the 4.3 installer over it: your settings are kept. See [what's new](https://github.com/benoitzelsmann/swift-click/releases/tag/v4.3.0) and [how to upgrade](docs/INSTALLATION.md#upgrading-from-35-or-a-beta).

![Controller buttons: every gesture of Y, A, B, Z and + assigned to MyWhoosh, media and routine actions](docs/images/controller-buttons.png)

## Why Swift Click

Many smart trainers ship with Zwift Cog and Click hardware. [MyWhoosh is free to ride](https://www.mywhoosh.com/docs/is-there-a-membership-fee-to-use-mywhoosh/), but the Click does not pair with it for shifting. Swift Click bridges the two: it reads the controller over Bluetooth and talks to MyWhoosh, TrainingPeaks Virtual or Incyclist on your local network through the OpenBikeControl protocol. A Shimano Di2 can do the same: its levers become buttons for your riding app. Free and open source, with no account, subscription or telemetry.

**Supported controllers:** the right-hand Zwift Click V2 (buttons **Y, A, B, Z, +**) and the Zwift Click V1 (buttons **+** and **−**). Zwift Play and Zwift Ride are not supported.

**Shimano Di2:** a 12-speed Di2 with built-in Bluetooth, or a wired 11-speed system with its wireless unit, works alone or beside a Click: its paddles and hood buttons trigger the same actions. By default with MyWhoosh the right paddles change gear, the left ones set the ERG intensity (the small inner paddle makes it harder) and the hood buttons choose junctions. Checked on a bike with an Ultegra Di2 rear derailleur (RD-R8150) and Dura-Ace levers: every paddle and hood button arrives in button mode, and the D-Fly channels work. Other groupsets are not checked yet. In button mode the derailleur does not shift while Swift Click is connected, so use it on a trainer; shifting comes back as soon as Swift Click disconnects. Swift Click never writes a setting to the Di2. See [Shimano Di2](docs/DI2.md).

![Di2 buttons: the six lever switches with their default MyWhoosh actions, gears on the right paddles, ERG intensity on the left ones, junctions on the hood buttons](docs/images/di2-buttons.png)

**Why not the left-hand Click V2?** It stays locked until the Zwift app gets it unlocked by Zwift's servers with your Zwift account, about once a day. The unlock is signed by Zwift and can't be reproduced offline, so Swift Click leaves the left side alone and tells you so if it's the only controller it finds. The right-hand Click V2 is never locked.

## How it works

1. **Connect** your controller on the **Controller** page: choose *Zwift Click*, *Shimano Di2* or *Both*, then **Connect**. Each controller card has a **?** button that opens its guide beside the page, and a **⚙** button that opens its rarer settings inside the card: for the Click, *Auto-detect*, *Zwift Click V1* or *Zwift Click V2 · right side* and **Forget this controller**; for the Di2, its passkey and **Forget this Di2**.
2. **Connect** your riding app on the **Riding app** page: choose the app you ride with, *MyWhoosh*, *Incyclist* or *TrainingPeaks Virtual*, then **Connect**. *MyWhoosh* also works for the other OpenBikeControl apps. A new installation asks this once at first launch.
3. **Assign** an action to each gesture of each button, on the **Buttons** page.
4. **Ride.** Swift Click runs in the background and sends each action the moment you press.

The side rail lists the pages in that order. At its bottom it shows what is connected, turning light green when a controller or the riding app is, with one button to **Start session** (it connects everything in use) or **Stop session**, and the last command sent. Under 900 px wide the rail folds to icons.

![Controller page: choose Zwift Click, Shimano Di2 or both, then connect; the connected controller's card turns green](docs/images/connections.png)

![Riding app page: choose MyWhoosh, Incyclist or TrainingPeaks Virtual, then connect or open the app](docs/images/riding-app.png)

## Buttons and gestures

Each button recognises four gestures — five buttons on the Click V2, two on the Click V1 — so up to twenty actions fit on one small controller:

| Gesture | When it fires | Typical use |
|---|---|---|
| **Simple** | On release of a short press | Gear up / down |
| **Double** | Two presses within 300 ms | Junction choice, skip an ad, save the last 30 seconds |
| **Long** | Press held past 650 ms | Next / previous track |
| **Hold** (*Continuous hold* in the app) | Held past 1.5 s, repeats while held | Volume, lateral move, video seek |

Only **Simple** is active by default, so each press reacts instantly. Choose **Manage presses** on the Buttons page: a check box appears next to every gesture, tick the ones you want, then choose **Done**. Timings are adjustable under **Gesture timings**, below the button editor.

To assign an action, click the gesture's slot on the diagram and pick a category (the riding app's, named **MyWhoosh** or **TPV**; **Media**, **Mouse**, **Routines**, **Keyboard** or **Capture**), then the action. With a Click V1 the diagram shows its photo with **+** above and **−** below. Switching between Click V1 and Click V2 keeps every assignment; **+** is shared by both.

**Configurations.** The **Configuration** bar at the top of the Buttons page keeps several named sets of assignments, each tied to MyWhoosh, Incyclist or TrainingPeaks Virtual: **New** starts one from the current assignments, **Rename** and **Delete** change the selected one. Choosing a configuration of the other app switches the riding app too, and choosing another app on the **Riding app** page brings back the last configuration used with it. Junction and ERG intensity actions are cleared in a TPV or Incyclist configuration.

## MyWhoosh

| Action | What it does |
|---|---|
| **Gear up / Gear down** | Shifts through MyWhoosh's virtual gears, sent over the network, so MyWhoosh doesn't need to be in front. |
| **Move left / Move right** | Moves your rider across the road for as long as you hold, using OpenBikeControl *Steer* commands. A keyboard fallback (A / D) is available on the **MyWhoosh** card of **Settings** (*Directions sent by*). |
| **Junction left / straight / right** | Chooses your road when MyWhoosh shows its direction tiles. |
| **ERG intensity − / +** | Clicks the − or + button of MyWhoosh's *Intensity* bar during an ERG workout, 1 % to 10 % per press (*ERG intensity step* on the **MyWhoosh** card of **Settings**). |

The category also offers the other buttons the connected app announces (Brake, Pause, Next interval and more). With TrainingPeaks Virtual it is named **TPV** and has no junction or ERG intensity actions, which read MyWhoosh's screen.

![All MyWhoosh actions: gear up and down, move left and right, junction turns and ERG intensity, with coloured badges for the buttons already using them](docs/images/mywhoosh-actions.png)

**Junctions in detail.** MyWhoosh offers no keyboard shortcut or network command for choosing a direction: you normally have to click one of the two or three tiles it shows, and their position changes with their number. When you press a junction gesture, Swift Click looks at a small band of the MyWhoosh window, finds the tile whose arrow points the way you asked, clicks it and puts the pointer back. If that direction isn't offered, nothing is clicked. The image is analysed in memory on your PC and never saved or sent. *ERG intensity − / +* work the same way: Swift Click finds the *Intensity* bar wherever it sits in the MyWhoosh window and clicks its − or + button; if the bar isn't shown, nothing is clicked.

**A link that holds for the whole ride.** Both sides exchange keep-alive messages; after sleep, a Wi-Fi drop or an IP change, Swift Click reconnects on its own. Commands that couldn't be delivered during a reconnection are dropped rather than replayed late, so you never get a surprise shift.

## Media

Control what plays next to MyWhoosh without touching the keyboard:

- **Volume up / down** (repeats while held) and **Mute / unmute**.
- **Play / pause**, **Previous track**, **Next track** — work with Spotify, Deezer, YouTube, Netflix and any player that responds to the system media keys.
- **Seek backward / forward** — jumps in the video of the window you set as your media target, a few seconds per press or continuously while held.

## Mouse clicks

- **Left click** clicks wherever the pointer currently is.
- **Click saved position** clicks a point you captured earlier (for example a *Skip ad* button), then returns the pointer where it was.

To save a point, open **My actions → Mouse positions**, name it and choose **Capture position**: Swift Click hides for three seconds while you place the pointer. It records the window under the point, and refuses to click if that window isn't in front or the point is covered, so a click never lands in the wrong place.

## Keyboard shortcuts

Choose **Keyboard** in the action picker and press the shortcut you want, for example *Ctrl + Shift + S* or *Alt + Tab*: Swift Click replays it when you press the button, in whichever window is in front. Modifier buttons (Ctrl, Alt, Shift, Win) let you add **Win** when Windows keeps a Win shortcut for itself. Shortcuts are stored as physical keys, so they work the same on AZERTY and QWERTY keyboards. On a Mac, **Win** is Command and **Alt** is Option.

## Screenshots and recordings

Choose **Capture** in the action picker to keep a picture or a video of your ride with a press. Swift Click captures by itself, without the Xbox Game Bar or any other program to install.

![MyWhoosh ride being recorded by Swift Click, with the red REC badge in the corner](docs/images/recording.jpg)

| Action | What it does |
| --- | --- |
| **Screenshot** | Saves a PNG of the MyWhoosh window, or of the entire screen. |
| **Start / stop recording** | First press starts an MP4 video (H.264, hardware-encoded when the PC allows it, up to 30 frames per second at full resolution), second press saves it. While it records, a red **● REC** badge with the duration pulses in the top-right corner of MyWhoosh, a red **Stop recording** button shows in Swift Click's header and the tray icon gets a red dot. The badge never appears in the video or in screenshots. |
| **Save last 30 seconds** | Saves what just happened, after a sprint or a finish line. While this action is assigned to an enabled press and the controller session runs, Swift Click keeps the last 30 seconds in memory at 720p (about 120 MB); nothing is written to disk until you press. |

Capture actions work on Simple, Double and Long presses, not on Hold. Files are named *Swift Click Screenshot*, *Recording* or *Replay* with the date and time, and never replace an earlier file. Closing Swift Click during a recording finishes the file first.

The first time you assign a Capture action, Swift Click asks where to save the files, then tells you that the folder can be changed at any time under **Settings → Screenshots and recordings**, with a **Choose another folder** button.

![Capture actions in the action picker: Screenshot, Start / stop recording and Save last 30 seconds](docs/images/capture-actions.png)

The **Screenshots and recordings** card in **Settings** holds the folder (*Videos\Swift Click* by default, *Movies/Swift Click* on a Mac; **Change folder**, **Open folder**, and **Default folder** to return to it) and what to capture: the **riding app's window** (named after it, such as *MyWhoosh window*), recorded even behind other windows, or the **Entire screen** that shows MyWhoosh. A minimized MyWhoosh, or one on another virtual desktop, can't be captured. A status line says whether the last 30 seconds are being kept, and **Take a screenshot** and **Start recording** let you try without a controller.

![Screenshots and recordings settings: save folder, riding app window or entire screen, and buttons to take a screenshot or start recording](docs/images/capture-settings.png)

Recordings have no sound. Captures stay on your computer, in the folder you chose; the last 30 seconds live in memory only and are dropped when the session stops. On a Mac, captures use the **Screen Recording** permission, like junction detection.

## Applications and media targets

Save the programs and websites you want to reach under **My actions → Applications and media**: MyWhoosh, any application, or a website (YouTube, Netflix, Deezer or your own address). Websites are matched by address, so a new video title doesn't break them, and the right tab is selected in Edge, Chrome, Brave, Vivaldi or Opera (Safari, Chrome, Edge or Brave on a Mac). **Detect** finds MyWhoosh and the media players already open. Swift Click never minimizes or moves MyWhoosh.

![Applications and media](docs/images/windows.png)

## Routines

A routine chains several steps behind a single gesture. Build it visually under **My actions → Routines**: drag steps into the sequence, pick their target, reorder them with the mouse, then **Test** before saving.

| Step | What it does |
|---|---|
| **Open** | Starts a saved application or website, or brings it forward if it's already open |
| **Activate** | Brings an open window or tab to the front |
| **Switch** | Alternates between two windows or two tabs on each press |
| **Click position** | Clicks a saved point inside its window, after checking it's visible |
| **Seek backward / forward** | Jumps in a video |
| **Minimize / Close window** | Tidies a window away (never MyWhoosh) |
| **Wait** | Pauses 0.1 to 10 seconds between steps |

Example, *Skip ad and return*: show YouTube, click the saved *Skip* position, return to MyWhoosh. Assign it on the **Buttons** page, under **Routines**: the routine list opens directly. If you switch windows yourself while a routine runs, it stops instead of pulling focus back.

![Visual routine editor: open YouTube, click Skip, return to MyWhoosh](docs/images/routine-editor.png)

![Routine catalogue](docs/images/routines.png)

More detail in the [windows, clicks and routines guide](docs/ACTIONS.md).

## Settings and help

**Settings** holds:

- **Appearance**: light, dark or follow the system.
- **Language**: English or French, asked at first launch.
- **Riding app** card, titled with the app you ride with. For MyWhoosh: *Directions sent by* (the network, the default, or the A / D keys), the *Direction key duration* and the *ERG intensity step*. For every app: the **Local network** Swift Click uses for the riding app link.
- **Screenshots and recordings**: the folder captures are saved to, what they show (the riding app's window or the entire screen), and buttons to try a screenshot or a recording without a controller.
- **Settings backup**: export everything to one local file and restore it later; a recovery copy is kept before every restore.
- **Updates**: checked when you ask, or once a day if you accept when Swift Click asks. A new version shows a notice at the top of the Controller page with its release notes; download it, skip that version or be reminded at the next start. Nothing is downloaded or installed for you. Copies from the Microsoft Store are updated by the Store and don't show this card.

**Gesture timings** (double-press window, long-press and hold thresholds, repeat speed for volume and video) open from **Timings**, beside **Manage presses** on **Buttons**.

**Help** holds links to the guides (controller, Di2, and the one for your riding app), **Connection trouble?** with one line per symptom, the **Activity log** (**Show all**, **Copy**), **About Swift Click**, and:

- **Feedback and support**: report a problem or suggest an improvement; *Copy technical details* adds versions and connection states without any personal data. The same page links to the community and to Ko-fi if you'd like to support the project.

## Install

1. Download from [Releases](https://github.com/benoitzelsmann/swift-click/releases/latest):
   - **Windows**: the file ending in **Setup.exe**, then run it. Python is included. Or install it from the [Microsoft Store](https://apps.microsoft.com/detail/9P98HKQ8D164), which keeps it up to date without the unsigned-installer warning (a separate installation: move your settings with *Export settings* / *Restore settings*).
   - **Mac** (Apple Silicon): the file ending in **macOS-arm64.dmg**, then drag Swift Click to Applications. The first time, open it from System Settings → Privacy & Security → **Open Anyway**, then allow Bluetooth, Local Network, Accessibility, Screen Recording and browser Automation when asked.
2. On **Controller**, choose your controller, wake it and choose **Connect**.
3. On **Riding app**, choose your app and **Connect**. In MyWhoosh, click the **OpenBikeControl** handlebar icon and accept with **YES**; in TrainingPeaks Virtual, open the pairing screen and choose **Swift Click**.
4. Assign your buttons on **Buttons**.

Requires Windows 10 22H2 or Windows 11 (x64), or a Mac with Apple Silicon (M1 and later, macOS 13 or newer), with Bluetooth, and MyWhoosh, Incyclist or TrainingPeaks Virtual on the same computer or local network. The Windows installer is unsigned and the Mac app is not notarized: the system may warn before opening them. Check the SHA-256 checksums attached to the release.

**Upgrading from 4.1, 4.0 or 3.5:** close Swift Click and run the new installer over it. Every assignment, position, application and routine is kept, and the previous settings are saved beside the new ones (`controller.pre-v7.json` from 4.1 or 4.0, `controller.pre-v6.json` from 3.5). Microsoft Store copies are updated by the Store. The [installation guide](docs/INSTALLATION.md) explains how to go back if needed.

## Good to know

- **Keep awake** is an optional, experimental mode for the right Click V2 with firmware 1.2.0. It uses the firmware-update mechanism and asks for your consent first.
- **Recordings have no sound.** Screenshots and videos show the picture only. On a Mac they need the Screen Recording permission, as junction and ERG intensity detection already do.
- **Everything stays local.** Settings, positions and logs live in your user account on your computer, and screenshots and recordings in the folder you chose; nothing is uploaded.

## Community

Join the [Swift Click Community on Facebook](https://www.facebook.com/groups/1113287361465366/) to get help with setup, share your button layouts and routines, suggest features, and test new versions before they're released. Bugs can also be reported on [GitHub Issues](https://github.com/benoitzelsmann/swift-click/issues). For a quick overview to share with friends, see the [Swift Click website](https://swiftclick.org/).

## Support Swift Click

<table>
  <tr>
    <td width="72" valign="top"><img src="docs/images/coffee.svg" width="56" height="56" alt="Coffee cup with a heart"></td>
    <td>
      <strong>Swift Click is free.</strong> It is built in my spare time, with no account, subscription or telemetry. If it makes your rides better, you can buy me a coffee.<br><br>
      <a href="https://ko-fi.com/E0R52AQP7G"><img height="36" style="border:0px;height:36px;" src="https://storage.ko-fi.com/cdn/kofi6.png?v=6" border="0" alt="Buy Me a Coffee at ko-fi.com" /></a>
    </td>
  </tr>
</table>

The same card is in the app under **Help**:

![Contact page in Swift Click: feedback, community and the Support Swift Click card with its Buy me a coffee button](docs/images/contact.png)

## Open source

Swift Click is free and open-source software, released under the [GNU General Public License v3.0](LICENSE). This repository holds all of it: the Bluetooth engine, the riding app link, the interface, the tests and the build scripts. To run it from source or build the installers, see the [development guide](docs/DEVELOPMENT.md); the [codebase map](#codebase) below shows where everything lives. Bug reports, ideas and pull requests are welcome.

Swift Click talks to riding apps through [OpenBikeControl](https://github.com/OpenBikeControl/openbikecontrol-protocol), an open protocol published under the MIT licence.

## Codebase

Python 3.12 with PySide6 for the interface, [Bleak](https://github.com/hbldh/bleak) for Bluetooth and
python-zeroconf for the riding app link. Qt and Bluetooth share one asyncio loop through qasync.

```text
swift_click/                    the application · run it with  python -m swift_click
├── __main__.py                 entry point (also of the installed app)
├── app.py                      main window, startup and shutdown, the shared Qt/asyncio loop
├── core/                       shared logic, no interface
│   ├── settings.py             configuration (schema 9): defaults, validation, migrations, actions
│   ├── profiles.py             saved button configurations, each tied to one riding app
│   ├── riding_app.py           the riding app in use (MyWhoosh, Incyclist or TPV), its window and its own actions
│   ├── destinations.py         saved applications and websites, matched by identity or address
│   ├── i18n.py                 English source text, French applied at run time
│   └── paths.py                bundled resources, VERSION, per-user settings and log folders
├── ble/                        the Bluetooth engine
│   ├── controller.py           Zwift Click V1 / right V2: scan, connect, decode buttons,
│   │                           gestures (simple, double, long, hold), reconnection
│   ├── di2.py                  Shimano Di2 link: finds the derailleur, button mode or D-Fly, routes presses
│   ├── etube.py                Di2 protocol: E-TUBE login, button and D-Fly frames, write guard (no Bleak)
│   ├── pairing.py              Bluetooth pairing with the Di2 passkey (Windows)
│   └── oad.py                  optional keep-awake session for the right Click V2 1.2.0
├── obc/                        the riding app link (OpenBikeControl)
│   ├── server.py               network service announced by mDNS; sends each app the buttons it takes
│   ├── direct_connect.py       the same service over Wahoo Direct Connect (TrainingPeaks Virtual)
│   ├── apps.py                 app announcements, display names, protocol UUIDs
│   └── local_http.py           optional status page for developers (--panel)
├── mywhoosh/                   MyWhoosh screen reading
│   ├── junction_vision.py      reads the junction arrows on screen
│   └── intensity_vision.py     finds the ERG intensity − / + buttons on screen
├── system/                     actions on Windows and macOS
│   ├── window_actions.py       runs actions and routines on windows, tabs and saved clicks
│   ├── window_discovery.py     finds MyWhoosh and media windows
│   ├── browser_tabs.py         browser tab control (helper process on Windows, Apple Events on macOS)
│   ├── browser_worker.py       the Windows UI Automation helper, frozen as SwiftClickAccess.exe
│   ├── media_controls.py       media keys
│   ├── keyboard_shortcuts.py   recorded keyboard shortcuts
│   ├── screen_capture.py       screenshots, recordings and the 30-second replay (Qt Multimedia)
│   ├── mouse_controls.py       pointer moves and clicks
│   ├── app_launcher.py         opens installed applications
│   └── mac_native.py, mac_browser.py   macOS backends (Quartz, AppKit, Accessibility)
├── ui/                         the interface
│   ├── desktop.py              pages, button editor, and the Controller, Riding app and Buttons pages
│   ├── rail.py                 side rail: navigation, connection state, session button
│   ├── devices_view.py         controller choice and the Di2 card on the Controller page
│   ├── di2_diagram.py          picture of the Di2 levers with a badge on each switch
│   ├── profiles_view.py        Configuration bar of the Buttons page
│   ├── controls.py · theme.py · icons.py   shared widgets, light/dark colours, painted icons
│   ├── about_view.py · app_support.py      Settings and Help pages, update check
│   ├── updates.py              opt-in daily update check and the new-version notice
│   ├── mouse_view.py · routine_view.py · window_catalog.py · timing_view.py   My actions pages and the gesture timings
│   ├── capture_settings.py · capture_badge.py   capture settings card, on-screen REC badge
│   ├── app_link.py             riding app card, service choice, actions the app accepts
│   └── connection_help.py · language_picker.py · shortcut_dialog.py · …     guides and dialogs
└── resources/                  icons, help screenshots, locales/fr.json, product.json, panel.html

tests/                          unit tests and image fixtures (no hardware needed)
tools/                          manual checks with real hardware or windows, screenshot renderers
release/                        packaging
├── SwiftClick.spec             PyInstaller build, shared by Windows and macOS
├── windows/                    build.ps1, Inno Setup script, installer test,
│                               build-msix.ps1 and msix/ for the Microsoft Store package
├── macos/                      build.sh (app bundle, ad hoc signature, .dmg)
└── *.py                        version resource, payload check, licence notices
requirements/                   base.txt, build.txt and the pinned Windows and macOS locks
docs/                           user guides and images, DEVELOPMENT.md, release-notes/, maintainers/
site/                           the website, published on the gh-pages branch
.github/workflows/              verify (every push), release (on a version tag), promote,
                                notify (activity and download alerts to the maintainer)
```

A press travels like this: `ble/controller.py` decodes the Bluetooth notification and recognises the
gesture, then looks up its action in the settings. Gears, steering and other riding app buttons go to
the connected app through `obc/server.py`; media keys, shortcuts, clicks and routines go through `system/`. Start with
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) to run it from source, test and build it.

Swift Click is an independent project by [benoitzelsmann](https://github.com/benoitzelsmann), not affiliated with Zwift, MyWhoosh, TrainingPeaks, Incyclist or Shimano. Product names and logos belong to their owners. Website: [swiftclick.org](https://swiftclick.org/). Feedback: [Facebook community](https://www.facebook.com/groups/1113287361465366/), [GitHub Issues](https://github.com/benoitzelsmann/swift-click/issues) or **Help** in the app.
