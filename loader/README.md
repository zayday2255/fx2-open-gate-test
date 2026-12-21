# Sony FX2 Open Gate Loader v4 Quiet

[Camera controls and limitations](kit/README.md) · [macOS](kit/macos/README.md)

The [kit](kit/) contains the standalone loader. Internal plan and library names stay unchanged so the kit can verify the same files used in the camera trial. The rest of the repository preserves the earlier research kit.

## Offline checks

Use a fresh checkout on macOS. Run these commands from this directory. They do not need an attached camera.

```sh
bash kit/macos/setup.command
source kit/macos/.venv/bin/activate
bash kit/macos/verify_playkeys.command
python3 package.py
unzip -oq Sony-FX2-Open-Gate-Loader-v4-Quiet.zip -d archive-verify
python3 verify_controls.py
python3 check_titles.py
python3 check_combined.py
python3 recovery_checks.py
```

The package script checks the pinned binaries and writes a SHA-256 sidecar. Generated headers, private device reports and virtual environments are excluded. The combined and recovery tests simulate camera events. They do not decode movies or establish hardware readiness.

## Rebuilding

The build uses Python 3.12 and ziglang 0.17.1. Run it in a clean checkout as it regenerates tracked files. The build reuses the pinned baseline libraries in the [source directory](kit/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot/). Re-run the offline checks after rebuilding.

```sh
source kit/macos/.venv/bin/activate
python3 -m pip install ziglang==0.17.1
bash build.sh
```
