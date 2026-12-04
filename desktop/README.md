# Desktop window (Windows, macOS, Linux)

A window for this kit: pick what to apply, tick the options, press **Apply to camera**. It runs the kit's own apply script, unchanged,
with the same arguments as the launcher you picked plus the boxes you ticked. The window shows the command line it will run.

## Start it

1. Run the setup script of your system once, as for the launchers (`windows\setup.cmd`, `macos/setup.command`, `linux/setup.sh`).
2. Start the window:
   - Windows: `windows\open_gate_window.cmd`
   - macOS: `macos/open_gate_window.command`
   - Linux: `linux/open_gate_window.sh` (only in kits that have a `linux` folder)

The window needs tkinter in that Python:
- Windows and macOS: Python from python.org has it.
- Linux: the distribution's package (Debian/Ubuntu `python3-tk`, Fedora `python3-tkinter`, Arch `tk`).

## What it does

- **Apply to camera** asks you to confirm, then runs the apply. The script's own questions come up as dialogs:
  - the firmware version;
  - YES;
  - NTSC or PAL, where you left that on "ask".
  An empty answer makes the script stop with nothing sent.
- **Self-test** and **Dry run** run the script's own offline checks on its simulated camera. Nothing is sent to any device.
- **Stop waiting** is Ctrl+C for the script. Use it while it waits for the camera, when nothing has been sent yet. During a step, let
  it finish.
- **Sessions folder** opens the folder where the apply saves its sessions.

On macOS and Linux a live run needs admin rights, because the system's own USB driver holds the camera. The window asks for your
password and starts only the apply through `sudo`, as the `.command` and `.sh` launchers do. The window itself never runs as root.
Afterwards the sessions are given back to your user.

What the window offers is listed in `desktop/kit_options.json`, which the kit's publish script writes from the launcher list.

## A packaged app (optional)

`desktop/build_package.py` makes an app with PyInstaller. It must run on the system the app is for:

```
windows\.venv\Scripts\python.exe -m pip install -r desktop\requirements-build.txt
windows\.venv\Scripts\python.exe desktop\build_package.py
```

On macOS use `macos/.venv/bin/python`, on Linux `linux/.venv/bin/python`. The app lands in `desktop/dist`. Keep it inside the kit's
folder: it reads `kit_options.json` and the kit's scripts from there. The macOS app is unsigned, so right-click it and choose Open the
first time.
