# Sony FX2 Open Gate Loader v4 Quiet HDMI Lab

[Camera controls and limitations](kit/README.md) · [macOS](kit/macos/README.md)

The [kit](kit/) contains the standalone loader. Internal plan and library names stay unchanged so the kit can verify the same files used in the camera trial. The rest of the repository preserves the earlier research kit.

## Offline checks

Use a fresh checkout on macOS. Run these commands from this directory. They do not need an attached camera.

```sh
bash kit/macos/setup.command
source kit/macos/.venv/bin/activate
bash kit/macos/verify_playkeys.command
python3 package.py
unzip -oq Sony-FX2-Open-Gate-Loader-v4-Quiet-HDMI-Lab.zip -d archive-verify
python3 verify_controls.py
python3 check_titles.py
python3 check_combined.py
python3 recovery_checks.py
```

The package script checks the pinned binaries and writes a SHA-256 sidecar. Generated headers, private device reports and virtual environments are excluded. The combined and recovery tests simulate camera events. They do not decode movies or establish hardware readiness.

## HDMI regression

Install Unicorn and pyelftools in a test environment with Clang and qemu-system-arm available. Run the following after packaging, using a local copy of the FX2 1.01 coprocessor image. The firmware file is excluded from the repository.

```sh
python3 check_hdmi.py /path/to/cpapp-b.bin
```

The harness executes the archive’s actual S16, E16, V16 and restore libraries in Unicorn with modeled DMA, then runs the resulting fit and ratio code in Arm QEMU. It compares the rectangles against the prior display profile and stock geometry. It also tests unknown bytes and lost writes.

## Rebuilding

The build uses Python 3.12 and ziglang 0.17.1. Run it in a clean checkout as it regenerates tracked files. The build reuses the pinned baseline libraries in the [source directory](kit/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot/). Re-run the offline checks after rebuilding.

```sh
source kit/macos/.venv/bin/activate
python3 -m pip install ziglang==0.17.1
bash build.sh
```
