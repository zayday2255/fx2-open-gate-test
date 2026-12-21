# Sony FX2 Open Gate Loader v4 Quiet HDMI Lab

The owner confirmed that the external signal includes the full picture stretched to 16:9. This branch adds an experimental clean movie display correction to the [standalone kit](loader/kit/README.md). The previous Quiet package is unchanged. No hardware session or deployment took place.

- The [layout profile](loader/kit/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot/hdmi_32.h) changes three bytes in three guarded words. V16 follows S16 and E16. V17 disables lookup first and runs before E17. Boot checks for leftover HDMI changes after stable STILL. The activation path is limited to the combined plan. The three layout words are shared firmware state, so live routing still requires validation.
- The [offline harness](loader/check_hdmi.py) executes the packaged display libraries with simulated DMA in Unicorn. It passes the resulting fit and aspect code to Cortex-A15 QEMU. Two cycles restored stock bytes. All 252 calculations passed, including the unchanged non-target combinations for the tested panels and aspects. The modeled cinematic flag was zero. Foreign bytes and lost writes were tested in both directions.
- An external one-second preview rendered from the original 5760 × 3840 excerpt used the QEMU rectangle. All 24 UHD frames measured 3240 × 2160 at x=300. The host rendered the picture and copied the audio. No physical monitor output or complete camera guest boot is claimed.
- All 40 combined scenarios, 46 recovery cases, six simulated plans and modified-file rejection tests passed. The original recording and playback libraries were byte-identical in both archives.
- Before a hardware trial, review the shared layout path and retained state across power transitions. Check the receiver at native scaling with no additional aspect correction. Confirm both C1 states, LCD, EVF, playback and the recorded file separately.

## Earlier Quiet baseline

The previous branch added the [standalone kit](loader/kit/README.md) to the stable FX2 research tree. Its internal ID remains `fx2boot_playkeys_v4q`. Use the [build guide](loader/README.md) for offline tests. The top-level legacy launchers do not target Quiet.

A clean export rebuilt byte-identically to the local package. All 87 pinned steps, six offline plans, 40 combined scenarios, 40 recovery cases, title checks and modified-file rejection tests passed. Private camera data is excluded.

The installer reported the startup loader installed and enabled on one FX2. The owner reported 4K and 5.7K playback on the earlier v4 RAM trial. Quiet cold boot, repeat playback across C1 states, and HDMI on physical hardware remain unverified.
