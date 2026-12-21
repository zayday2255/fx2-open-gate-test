# Sony FX2 Open Gate Loader v4 Quiet

This branch adds the [standalone kit](loader/kit/README.md) to the stable FX2 research tree. Its internal ID remains `fx2boot_playkeys_v4q`. Use the [build guide](loader/README.md) for offline tests. The top-level legacy launchers do not target Quiet.

A clean export rebuilt byte-identically to the local package. All 87 pinned steps, six offline plans, 40 combined scenarios, 40 recovery cases, title checks and modified-file rejection tests passed. Private camera data is excluded.

The installer reported the startup loader installed and enabled on one FX2. The owner reported 4K and 5.7K playback on the earlier v4 RAM trial. Quiet cold boot, repeat playback across C1 states, and HDMI on physical hardware remain unverified.

The isolated HDMI layout model produced a centered 3240 × 2160 picture within UHD and 1620 × 1080 within HD. Those were simulated outputs from decoded pictures. Quiet contains no transmitter changes. The next hardware validation would compare the left, right, top and bottom of a recorded 3:2 frame with the same framing captured from the external HDMI output.
