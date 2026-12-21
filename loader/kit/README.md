# Sony FX2 Open Gate Loader v4 Quiet HDMI Lab

Experimental build for the Sony ILME-FX2 with firmware 1.01 at 23.98p. The internal build ID is `fx2boot_playkeys_v4h`. The plan is `playkeys`.

**Flash installation can prevent normal startup.** Removing the battery clears RAM changes only. A previous combined build stalled during playback. Keep a recovery plan available.

## What has been tested

- On one FX2, the owner reported successful playback of 4K and 5.7K clips with the earlier v4 RAM trial. The earlier Quiet installer later reported that it copied the loader to flash and enabled startup. Startup after a cold boot and repeated playback with both C1 states remain unverified on Quiet.
- A previous QEMU test used a 4K re-encode of the 5.7K recording. The emulator completed two playback cycles with an emulator-only audio workaround and reported two allocation failures. The workaround is absent from this kit.
- The Quiet interface replaces the two startup messages with **Ready** and removes the intermediate wait message on return to shooting. Routine confirmations last 650 ms and warnings retain 1.5 seconds. Ready confirms the loader step completed. It does not prove that a clip has decoded.

On macOS, [set up the environment](macos/setup.command) and run [offline verification](macos/verify_playkeys.command) without connecting a camera.

## What changes

The loader starts with stock capture selected. Playback support is automatic when moving from STILL into the playback browser. Both clip widths use the camera's own reader, which chooses the stream class on each open. There is no Mac clip classifier, extra playback button or filename rule.

1. In STILL, hold C1 for two seconds to toggle 5.7K recording. With C1 on, C2 selects the ARRI look and C3 selects the RED look. The looks replace each other. C1 off clears both.
2. The watcher ignores capture shortcuts in MOVIE and playback. Stop recording and return to STILL before entering the browser. Wait for Playback Ready. Exit to STILL and wait for Shooting Ready or 5.7K READY before changing the dial or recording.
3. If READY is missing or DO NOT RECORD appears, stop. Do not record or change modes during a transition. The watcher polls the current mode and cannot block a fast press. It cannot repair previously malformed clips.

## Playback implementation

The [helper](windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot/fx2boot.sh) suspends the chosen recording setup and checks for stable playback. X37 enables just four existing prerequisites for the player. The [profile generator](windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot/playback_profile.py) turns the other 306 recording entries into required stock checks and keeps all 72 original guards. X32 and X33 remain the existing playback and end-of-clip steps. X39 rechecks mode before READY. On return to stable STILL, X34, X35 and X38 undo the changes in order, then the helper restores the selected capture setup. Recording retains the original full X22 and X23 pair.

The target is 5760×3840 and 3840×2160 HEVC at 23.98p. True 24.00p, other codecs and other rasters are outside this test. Some synthetic 720p, 1080p and 4096-wide HEVC inputs still get a different profile response from stock. The reader's 7680-wide branch is repurposed during playback.

## Clean HDMI experiment

This experimental variant targets the full 3:2 image stretched across a 16:9 signal with HDMI Info. Display off. It changes the movie display layout while C1 is active. It restores the original layout for playback and C1 off. It keeps the existing HD or UHD signal timing. Do not add another horizontal squeeze correction at the monitor.

The [FX30 implementation](https://github.com/ArcaneLantern/fx30-open-gate-test/blob/661849e78bba7a947743e43e021578def5ed5e92/contrib/fx30_hdmi_3x2/README.md) informed the fit-table change. The FX2 also requires its movie ratio selector to use the existing 3:2 calculation. The isolated QEMU test returned 3240 × 2160 centered in UHD and 1620 × 1080 centered in HD. It did not test live sensor routing, HDMI transmission, recording, focus overlays or the status display. The layout routines are shared and may affect other display paths. This is a lab build. The persistent installer completed on one FX2 with startup enabled. Cold boot and the actual HDMI picture remain unverified.

## Staging and recovery

The [compatibility check](macos/check_readonly.command) and [status reader](macos/loader_status.command) are separate from offline verification. They require a connected, approved session. Keep their reports private. The [RAM trial](macos/loader_try_playkeys.command) is a separate one-session path for a clean boot. It refuses an installed loader or a second active claim. Its counter and run mark stay on the RAM disk. A completed transfer alone does not prove that the watcher started.

The [persistent installer](macos/loader_install_playkeys.command) is a separate operation. It requires specific owner approval, fresh firmware and loader checks, validation of the startup and recovery path and a successful physical RAM trial. Never use it on top of another startup hook. The [off switch](macos/loader_off.command) and [uninstaller](macos/loader_uninstall.command) also change flash. If a loader is installed, start without a card to prevent normal activation. When recovery is needed, verify the hook and folder are gone with the status reader after uninstall. Do not rely on automatic removal.

The [original background notes](SDBOOT.md) cover older plans. The v4 controls and limits above take precedence.
