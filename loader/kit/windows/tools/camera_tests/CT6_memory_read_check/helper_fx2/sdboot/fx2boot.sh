#!/bin/sh
# FX2 1.01 start-up loader: the helper (2026-11-28). Run by the camera's own shell (busybox), as a process of its own:
#   busybox sh fx2boot.sh <folder> <power-on number | usb> <build> [now]
# started by the start-up hook once per power-on (folder /etc/fx2boot), or by the kit's "run now" step (folder /tmp_wbshd/fx2boot, "now").
#
# It runs the kit's own step libraries, the same files the kit sends over USB, in the kit's order, each in a small process of its own:
# the camera's loader loads the step library into `busybox true`, the library does its step as it does inside the camera application,
# and writes the kit's result file. After each step the result is read as the kit's runner reads it; the first step that is not DONE
# (or NOTHING TO DO) ends the run. Coprocessor transfers go through fx2cp.so, which stands in for the camera's libsencore.so there.
# The encoder steps are the kit's levels 19 and 20 built for a process outside the camera application (X19, X20): they reach the
# application's libmpr.so through /proc/<pid>/maps and /proc/<pid>/mem.
#
# When a plan cannot be finished, the encoder side is put back to stock (X20). The encoder side is the one part that outlives a
# switch-off with the battery in; with it in place and the rest stock the camera must not record (the kit's own warning).
#
# The kit leaves the result file of a session's last step on the RAM disk until its next session. The step libraries write that same
# file and do nothing while it exists, so the helper sets the kit's file aside for the length of its run and puts it back unchanged.
#
# It writes RAM only (/tmp_wbshd): its log, the step results, its busy mark; and the Rule A/B counters in /etc/fx2boot.
# With the SD card out it applies nothing but still puts the encoder side back to stock (off_putback, 2026-12-04), and the colour
# (R17 C17, colour_back, 2026-12-08: the AWG4 matrices outlive a power-off).
D=$1; N=$2; BUILD=$3; HOW=$4
R=/tmp_wbshd
LOG=$R/fx2boot.log
RES=$R/readcheck_result.txt
BUSY=$R/fx2boot.busy
KEPT=$R/fx2boot.kitresult                # the kit's own result file, set aside while the helper's steps run
FIRMWARE=45002_02.2025101101          # /version.txt of ILME-FX2 1.01
SETTLE=3                              # seconds between the camera application being found and the first step, at a power-on
                                      # (2026-12-04: was 10, a guess; "run now" has always used 3. The log's t= times show the real cost.)
PATH=/sbin:/bin:/usr/sbin:/usr/bin
export PATH
BACK=                                 # the step that puts the encoder side back, once the plan is known to have one

# ---- Rules compliance (CLAUDE.md §§ 3, Rules A + B) ----
# Two counter files on the loader's own flash partition (nflasha10, mounted rw):
#   coldboot_nosd : consecutive cold boots with no SD card. Rule A trip at 2.
#   attempt       : consecutive FAILED plan attempts. A successful apply clears it
#                   synchronously; a power-switch cycle does not. Rule B trip at 3.
# Absence = 0. Each file holds one decimal line. Writes are atomic through a
# rename so a reader never sees a half-written line.
CTR_DIR=/etc/fx2boot
# The USB start step stages this exact helper in RAM. Keep the counters in
# that same folder, including failed attempts. No RAM plan can self-remove
# an installed loader. Do not infer a USB trial from the dial or clip.
RAM_TRIAL=
if [ "$N" = usb ]; then
    [ "$HOW" = now ] && [ "$D" = "$R/fx2boot" ] || exit 1
    CTR_DIR=$D
    RAM_TRIAL=1
fi
COLD_NOSD_CTR=$CTR_DIR/coldboot_nosd
ATTEMPT_CTR=$CTR_DIR/attempt

# Each log line carries t=<seconds since the kernel started> from /proc/uptime (2026-12-04), so a status read shows where a power-on's
# time goes. `read` is a shell builtin: no process is started for it.
say() { UP=?; [ -r /proc/uptime ] && read UP REST < /proc/uptime; echo "fx2boot[$N] t=$UP: $*" >> $LOG; }
restore() { [ -e $KEPT ] && [ ! -e $RES ] && mv $KEPT $RES; }
# 2026-12-08: an end that says "do not record" also puts DO NOT RECORD on the screen (X27; cosmetic, before the kit's result goes back)
finish() { case "$*" in *"do not record"*) show_msg "DO NOT RECORD" ;; esac; restore; say "END: $*"; rm -f $BUSY $R/fx2boot_X31.arm; exit 1; }
stop() { say "$*"; finish "nothing more is done"; }

ctr_read() {
    # $1 = path. Prints the stored non-negative integer, or 0 if absent / unreadable / corrupt.
    [ -f "$1" ] || { echo 0; return; }
    V=`cat "$1" 2>/dev/null`
    case "$V" in ''|*[!0-9]*) echo 0 ;; *) echo "$V" ;; esac
}
ctr_write() {
    # $1 = path, $2 = new value. Atomic rename so no reader sees a half-written line.
    # 2026-12-04: sync after the rename. Without it the new value can sit in the page cache and be lost if the power goes, which is
    # exactly the case Rule B counts.
    echo "$2" > "$1.new" && mv -f "$1.new" "$1" && sync 2>/dev/null
}
ctr_clear() { rm -f "$1"; sync 2>/dev/null; }

# Rule A removal and Rule B removal both end here.
# Deleting /etc/ld.so.preload (a single unlink) alone makes the next start stock;
# the fx2boot/ sweep afterward is housekeeping and can be interrupted safely.
self_remove() {
    [ -z "$RAM_TRIAL" ] || { say "RAM run stopped at attempt limit; no flash changes"; return 1; }
    say "SELF-REMOVE: unlinking /etc/ld.so.preload"
    rm -f /etc/ld.so.preload
    sync 2>/dev/null
    say "SELF-REMOVE: emptying /etc/fx2boot/"
    for f in /etc/fx2boot/*; do
        case "$f" in /etc/fx2boot/\*) ;; *) rm -f "$f" ;; esac
    done
    rmdir /etc/fx2boot 2>/dev/null
    sync 2>/dev/null
    say "SELF-REMOVE: done; next cold boot is stock"
}

# Rule B counter is cleared synchronously when a plan apply completes with every
# step DONE (see the success path at the bottom of this script). An async watchdog
# subshell does not survive the camera's power-switch (it kills user processes),
# so the clear has to happen in this same shell, before the helper exits.

# 2026-12-11 (LOCAL): every readcheck-built step lists /proc/driver/pcie first and logs "!! read failed -21" (EISDIR, harmless) for
# each directory there. That line came first, so the log hid the real reason a step refused (L13 and U37 on camera logged only
# "not done: !! read failed -21"). why1 gives the step's own NOT DONE line, else its first other "!!" line.
why1() { grep -m1 '^NOT DONE' $1 || grep '^!!' $1 | grep -v -m1 '^!! read failed -21$'; }

# One step: load the library into a small process, keep its result, set OUT to DONE, NOTHING, READ or a word for "not done".
step() {
    S=$1
    L=$D/libJit_fx2_$S.so
    F=$R/fx2boot_$S.txt
    OUT=absent
    [ -f $L ] || { say "$S: $L is absent"; return 1; }
    # 2026-12-11 (LOCAL, stability): a helper frozen by the power switch resumes after a newer power-on's helper has started (and removed
    # this one's run mark). It must not run another step against the camera the newer helper now owns: it ends here, touching nothing.
    case $N in *[!0-9]*|'') ;; *) [ -e $R/fx2boot.g$N ] || { say "END: $S not run: a newer power-on's helper has started; this helper ends here and touches nothing"; exit 0; } ;; esac
    OUT=busy
    [ -e $RES ] && { say "$S: a result file appeared (a kit session over USB?): it is left alone"; return 1; }
    case $S in
        X21) LD_PRELOAD="$D/fx2cp.so $L" /bin/busybox true ;;     # the kit's check, outside the application: it reads the coprocessor
        X*) LD_PRELOAD="$L" /bin/busybox true ;;                  # encoder side: no coprocessor transfer
        *) LD_PRELOAD="$D/fx2cp.so $L" /bin/busybox true ;;
    esac
    RC=$?
    OUT=none
    [ -f $RES ] || { say "$S: the step left no result (exit $RC)"; return 1; }
    mv $RES $F
    OUT=cut
    grep -q "^== done" $F || { say "$S: the result is not complete (kept in $F)"; return 1; }
    if [ "$2" = read ]; then
        # a read step reports its verdict; the two lines before it say whether the camera application was found and what its
        # identity lines gave, so a NOT READY can be read without the result file
        OUT=READ; say "$S: read; `grep -i -m1 'verdict' $F`"
        grep '^!! ' $F | grep -v -m1 '^!! read failed -21$' | sed 's/^/    /' >> $LOG
        grep -m1 '^file ' $F | sed 's/^/    /' >> $LOG
        return 0
    elif grep -q "UNDO INCOMPLETE" $F; then
        OUT=undo; say "$S: UNDO INCOMPLETE: take the battery out for 10 s before anything else (kept in $F)"; return 1
    elif grep -q "^DONE: " $F; then
        OUT=DONE; say "$S: `grep -m1 '^DONE: ' $F`"; return 0
    elif grep -q "^NOTHING TO DO" $F; then
        OUT=NOTHING; say "$S: `grep -m1 '^NOTHING TO DO' $F`"; return 0
    fi
    OUT=refused
    say "$S: not done: `why1 $F` (kept in $F)"
    return 1
}

# 2026-12-08 (LOCAL, FX2_Report/emu/og69/putback): the colour goes back to stock too. C16's AWG4 matrices (table A of backup block
# 0x02a4000d) outlive a power-off: the camera saves that block, and every power-on since 2026-12-07 found them in place (C16 NOTHING TO DO).
# So a camera that ends "stock" (SD card out, a plan that stopped, a selector with no answer) gets the S-Gamut3.Cine matrices back (C17).
# R17 puts back the S-Log3 records: R16 itself is gone at each power-on, but a plan that stops after R16 leaves LogC4 in place.
# On a stock camera both say NOTHING TO DO. A refusal means the colour is in a state this build does not know: do not record.
# Sets C to the step that failed and returns 1; a library this install lacks (one installed before this build) is skipped with a note.
# 2026-12-10 (LOCAL, FX2_Report/emu/red): C3's RED look sits in the same records (O16, Log3G10) and table A (O18, REDWideGamutRGB) and
# outlives a power-off the same way (table A). R17 / C17 refuse the RED bytes and O17 / O19 refuse the ARRI ones, writing nothing; so a
# refusal of R17 (C17) is followed by O17 (O19). Only both refusing (a state neither knows) or an UNDO ends with C = the step that failed.
colour_back() {
    COL="stock (R17 C17)"
    for C in R17 C17; do
        [ -f $D/libJit_fx2_$C.so ] || { say "$C: not in this install; the colour was not checked"; COL="not checked ($C is not in this install)"; continue; }
        step $C && continue
        [ "$OUT" = refused ] || return 1
        case $C in R17) C=O17 ;; *) C=O19 ;; esac
        [ -f $D/libJit_fx2_$C.so ] || return 1
        say "$C: the RED look's put-back, as the ARRI one refused"
        step $C || return 1
        COL="stock (RED put back: $C)"
    done
    return 0
}
# The RED look left from an earlier power-on (table A keeps REDWideGamutRGB) goes before a power-on plan's own colour steps: O17 / O19 on
# stock or on the ARRI look refuse or say NOTHING TO DO, writing nothing; on the RED look they put it back. Returns 1 only on an UNDO or
# on a failure that is not a refusal (C = the step).
red_clear() {
    for C in O17 O19; do
        [ -f $D/libJit_fx2_$C.so ] || continue
        step $C && continue
        [ "$OUT" = refused ] || return 1
        say "$C: refused = the RED look is not there; nothing written"
    done
    return 0
}

# The plan did not finish: the encoder side goes back to stock, unless that cannot be judged safe (a result in the way, an undo that failed).
give_up() {
    if [ "$PLAN" = play57 ] || [ "$PLAN" = playkeys ]; then
        case $OUT in undo|busy) finish "playback apply failed ($S: $OUT): remove the battery for 10 s; do not record" ;; esac
        # Reverse only the stages that may have run. The PR37 put-backs guard every site.
        case $S:$PLAY_STAGE in
            X33:*|*:3) step X34 || finish "PL30 put-back failed ($OUT): remove the battery for 10 s; do not record" ;;
        esac
        case $S:$PLAY_STAGE in
            X32:*|X33:*|*:2|*:3) step X35 || finish "PL20 put-back failed ($OUT): remove the battery for 10 s; do not record" ;;
        esac
        case $S:$PLAY_STAGE in
            X22:*|X37:*|X32:*|X33:*|*:1|*:2|*:3)
                if [ "$PLAN" = playkeys ]; then UNDO_PLAY=X38; else UNDO_PLAY=X23; fi
                step "$UNDO_PLAY" || finish "$UNDO_PLAY put-back failed ($OUT): remove the battery for 10 s; do not record" ;;
        esac
        finish "playback apply stopped; completed stages were put back; remain in STILL until a 10 s battery removal; do not record"
    fi
    case "$BACK:$OUT" in
        *:undo) finish "the plan was not finished (UNDO INCOMPLETE): do not record; take the battery out for 10 s" ;;
        :*|*:busy) finish "the plan was not finished" ;;
    esac
    say "the plan was not finished: the encoder side is put back to stock ($BACK)"
    # 2026-12-08: a banner may already have said OPEN GATE (stage banners), so the screen is told the plan did not hold
    if step $BACK; then
        say "the encoder side is stock; the colour is put back to stock (R17 C17)"
        if colour_back; then show_msg "LOADER FAILED: STOCK"; finish "the plan was not finished; the encoder side is stock; the colour is $COL"; fi
        finish "the plan was not finished; the encoder side is stock, but the colour could not be put back ($C: $OUT): do not record; run awg4_undo_usb and logc4_undo_usb over USB"
    fi
    finish "the plan was not finished, and the encoder side could not be put back: do not record; take the battery out for 10 s"
}

# 2026-12-08 (LOCAL, FX2_Report/emu/og69/osd): the on-screen messages. X27 draws a banner on the screen overlay for 1.5 s and puts the
# overlay rows back (rows 208..271 of the two 640x480 buffers; nothing else is written). Cosmetic: whatever X27 reports, the plan's outcome
# does not change. The banners come in stages (user, 2026-12-08): one when the open-gate steps are done, one when the colour steps are
# done; LOADER FAILED: STOCK when a plan stops and its encoder side is put back; DO NOT RECORD when an end says so. A banner says the steps
# finished, not what is being recorded (a power-switch resume can still record S-Log3: check the clip).
SHOWN=
show_msg() {
    [ -f $D/libJit_fx2_X27.so ] || return 0
    FX2MSG="$1"
    export FX2MSG
    step X27 || say "X27: no message \"$1\" ($OUT); nothing else changes"
    unset FX2MSG
    SHOWN=yes
}
# The banner due after step $2 of plan $1 (a menu plan passes the branch it took), or nothing.
stage_text() {
    case "$1:$2" in
        og57evf:E16|og57palevf:E16|og57evflogc4:E16|og57evflc4awg4:E16|og57:S16|og57pal:S16|og57dsq:U37|og57paldsq:U37) echo "5.7K OPEN GATE" ;;
        play57:X33|playkeys:X33) echo "5.7K PLAYBACK READY" ;;
        og69:B16|og69lc4awg4:B16) echo "6.9K OPEN GATE" ;;
        og2560:S16|og2560pal:S16|og2560dsq:U37|og2560paldsq:U37) echo "OPEN GATE 3840X2560" ;;
        squeeze:S16) echo "SQUEEZED OPEN GATE" ;;
        og57evflogc4:R16) echo "ARRI LOGC4" ;;
        og57evflc4awg4:C16|og69lc4awg4:C16) echo "ARRI LOGC4 + AWG4" ;;
        # 2026-12-08 (LOCAL): the plan cardsel (MSGPLAN cs_<log>_<gamut>): the gate after E16, the look after the last colour step
        cs_*:E16) echo "5.7K OPEN GATE" ;;
        cs_logc4_awg4:C16) echo "ARRI LOGC4 + AWG4" ;;
        cs_logc4_sgamut3cine:C17) echo "LOGC4 + S-GAMUT3.CINE" ;;
        cs_slog3_awg4:C16) echo "S-LOG3 + AWG4" ;;
        cs_slog3_sgamut3cine:C17) echo "S-LOG3 + S-GAMUT3.CINE" ;;
        # 2026-12-08 (LOCAL, og69/keytrigger): trigger=keys (MSGPLAN ks_<log>_<gamut>): C1's gate after E16, C2's look after its last step
        ks_*:E16) echo "5.7K OPEN GATE" ;;
        ks_logc4_awg4:C16) echo "ARRI LOGC4 + AWG4" ;;
        ks_logc4_sgamut3cine:R16) echo "ARRI LOGC4" ;;
        ks_slog3_awg4:C16) echo "AWG4" ;;
        # 2026-12-08 (LOCAL, og69/keytrigger): toggle off (MSGPLAN kx_<log>_<gamut>): after the gate's last put-back L14, after the colour's last
        kx_*:L14) echo "OPEN GATE OFF" ;;
        kx_*:C17) echo "ARRI LOOK OFF" ;;
        kx_logc4_sgamut3cine:R17) echo "ARRI LOOK OFF" ;;
        # 2026-12-10 (LOCAL, FX2_Report/emu/red): C3 (MSGPLAN kr_on / kr_off): after the gamut step O18 / its put-back O19
        kr_on:O18) echo "RED LOG3G10 + RWG" ;;
        kr_off:O19) echo "RED LOOK OFF" ;;
    esac
}

# The camera application: exactly one process named im.elf. Sets PID, or APP_WHY and returns 1.
find_app() {
    i=0
    while :; do
        PID=`pidof im.elf`
        case "$PID" in
            '') ;;
            *' '*) APP_WHY="more than one process is named im.elf ($PID)"; [ "$PLAN" = playkeys ] || return 1 ;;
            *) return 0 ;;
        esac
        i=$((i + 1))
        [ $i -ge 30 ] && { APP_WHY="the camera application (im.elf) was not found in 30 s"; return 1; }
        sleep 1
    done
}
# The kit's last result file goes aside for the run (restore puts it back). Sets APP_WHY and returns 1 when it cannot.
set_aside() {
    restore
    [ -e $RES ] || return 0
    [ -e $KEPT ] && { APP_WHY="two result files of the kit are there ($RES and $KEPT): they are left alone"; return 1; }
    mv $RES $KEPT || { APP_WHY="the kit's result file could not be set aside"; return 1; }
    say "the kit's result file is set aside for this run"
}

# ---- SD card out = off, and off means the camera ends STOCK (2026-12-04). The encoder side is the one part a switch-off with the
# battery in keeps, so a power-on after an applied one left it applied with everything else stock: the kit's "do not record" state
# (seen on this camera 2026-12-04, check at 20:29Z and 20:49Z). So with the switch off the helper still runs the plan's put-back step.
# It reads and writes no counter. On a stock encoder the put-back step says NOTHING TO DO and changes nothing.
off_putback() {
    say "$1"
    [ -f $D/plan ] || finish "no plan file, so no put-back step is known; nothing is done"
    case "`cat $D/plan`" in
        # 2026-12-07 (LOCAL): this build holds two large-file encoder designs, 5.7K (X22/X23) and 6.9K (X24/X25), and the encoder side
        # outlives a switch-off, so either may be in place whatever the plan file says now: switch off puts back both (stock_both).
        play57|playkeys) finish "playback switch off: remove the battery for 10 s to clear its RAM patches; do not record" ;;
        og57|og57pal|og57dsq|og57paldsq|og57evf|og57palevf|og57evflogc4|og57evflc4awg4|og57lc4probe|cardsel|keysdsq|og69|og69lc4awg4|menu|menulc4awg4|menuall) BACK=both ;;   # keysdsq: 2026-12-11 (was missing: card out did nothing)
        og2560|og2560pal|og2560dsq|og2560paldsq|squeeze) BACK=X20 ;;
        *) finish "the plan writes no encoder side; nothing is done" ;;
    esac
    find_app || finish "$APP_WHY; the encoder side was not checked"
    say "camera application: process $PID; waiting $SETTLE s, then the put-back step $BACK"
    sleep $SETTLE
    set_aside || finish "$APP_WHY; the encoder side was not checked"
    if [ $BACK = both ]; then
        stock_both || finish "switch off, but the encoder side could not be shown stock ($S: $OUT): do not record; take the battery out for 10 s"
        ENC="X23 and X25"
    else
        step $BACK || finish "switch off, but the encoder side could not be put back ($BACK: $OUT): do not record; take the battery out for 10 s"
        ENC="$BACK: $OUT"
    fi
    # 2026-12-08 (LOCAL, og69/putback): the colour too (colour_back: the AWG4 matrices outlive a power-off)
    colour_back || finish "switch off: the encoder side is stock ($ENC), but the colour could not be put back ($C: $OUT): do not record; run awg4_undo_usb and logc4_undo_usb over USB"
    finish "switch off: nothing applied; the encoder side is stock ($ENC); the colour is $COL"
}

# 2026-12-08 (LOCAL, FX2_Report/emu/og69/sdsettings): the power-on card check X29 (plan og57lc4probe only). READ-ONLY research: can the
# helper read the SD card itself at power-on, before any step? (The kit's USB probe "cardprobe", the same source, read it inside the camera
# application on 2026-12-08 19:25Z.) X29 opens /dev/mmcb and /dev/mmcb1 read-only (whole 4 KiB reads, at most 8 MiB), and writes only its
# report /tmp_wbshd/fx2boot_X29.txt: the MBR, the exFAT fields, the root folder, FX2BOOT/SETTINGS.TXT (first 4 KiB). It is not a step: it
# runs in a process of its own, at most CARD_WAIT s (a card read that never returns is stopped and left), and whatever it reports, the plan
# goes on unchanged. Its summary goes into the log, so loader_status shows it.
CARD_WAIT=10
alive() {
    kill -0 $1 2>/dev/null || return 1
    [ -r /proc/$1/stat ] || return 0
    read A B ST REST < /proc/$1/stat 2>/dev/null || return 1
    [ "$ST" != Z ]
}
card_check() {
    L=$D/libJit_fx2_X29.so
    F=$R/fx2boot_X29.txt
    [ -f $L ] || { say "X29: $L is absent (an install before the card check)"; return 0; }
    say "X29: the card check reads the SD card (read-only), at most $CARD_WAIT s"
    LD_PRELOAD="$L" /bin/busybox true &
    P=$!
    i=0
    while alive $P; do
        [ -f $F ] && grep -q "^== done" $F && break
        i=$((i + 1))
        if [ $i -gt $((CARD_WAIT * 5)) ]; then
            kill -9 $P 2>/dev/null
            say "X29: no answer in $CARD_WAIT s: stopped (a card read did not return); the plan goes on"
            return 0
        fi
        usleep 200000
    done
    wait $P 2>/dev/null
    [ -f $F ] || { say "X29: the card check left no report; the plan goes on"; return 0; }
    if grep -q "^== done" $F; then say "X29: done (report in $F)"; else say "X29: the report is not complete (kept in $F)"; fi
    grep -m1 -e '^found ' -e '^no ' $F | sed 's/^/    /' >> $LOG
    grep -m1 '^fs ' $F | sed -e 's/^\(.\{160\}\).*/\1/' -e 's/^/    /' >> $LOG
    grep -m4 '^txt ' $F | sed -e 's/^\(.\{160\}\).*/\1/' -e 's/^/    /' >> $LOG
    grep -m1 '^== reads ' $F | sed 's/^/    /' >> $LOG
    grep -m6 '^key' $F | sed 's/^/    /' >> $LOG       # 2026-12-08: the plan cardsel's checked key lines (key / keyerr / keys end)
    grep -m3 '^!! ' $F | sed -e 's/^\(.\{160\}\).*/\1/' -e 's/^/    /' >> $LOG
    return 0
}

# 2026-12-07 (LOCAL): both large-file encoder designs back to stock: X23 (5.7K) then X25 (6.9K). The two designs write the same 310
# encoder sites with different values at 156 of them, so the put-back step of the design that is NOT in place refuses (its sites hold
# neither its stock nor its new bytes) and writes nothing. A refused X23 is therefore run again after X25: it must then say NOTHING TO DO.
# 0 when the encoder side is shown stock; 1 otherwise ($S and $OUT say which step and why).
stock_both() {
    step X23; FIRST=$OUT
    case $FIRST in DONE|NOTHING|refused) ;; *) return 1 ;; esac
    step X25 || return 1
    [ $FIRST = refused ] || return 0
    step X23
}

[ -d $R ] || exit 1
# the log is kept small: it is RAM
# The update's minimal BusyBox has neither wc nor tail. Bound history by lines.
if [ -f $LOG ]; then
    LOG_LINES=`sed -n '$=' $LOG`
    [ "${LOG_LINES:-0}" -gt 400 ] && sed -n '201,$p' $LOG > $LOG.new && mv $LOG.new $LOG
fi
if [ -n "$RAM_TRIAL" ]; then
    RAM_PLAN=`cat "$D/plan" 2>/dev/null` || exit 1
    if [ "$RAM_PLAN" = playkeys ]; then
        # W30 must have won its exclusive claim. A trial never displaces a
        # watcher from an earlier session, even when its busy mark is old.
        if [ ! -f "$R/fx2boot.g0" ] || [ -e /etc/ld.so.preload ] || [ -e /etc/fx2boot ] ||
           [ -e "$BUSY" ] || [ -e "$R/fx2boot_X31.arm" ] || [ -e "$ATTEMPT_CTR" ]; then
            say "END: no fresh playkeys RAM claim or an existing loader was found"
            exit 1
        fi
        for f in "$R"/fx2boot.g*; do
            [ "$f" = "$R/fx2boot.g0" ] || { say "END: existing watch mark; no RAM run"; exit 1; }
        done
        N=0
    fi
fi
say "START build $BUILD, files in $D"
# one helper at a time: the busy mark holds the time it was made; one older than five minutes is a leftover
# 2026-12-11 (LOCAL, stability): it also holds the power-on number of the helper that made it. A mark of an EARLIER power-on is a helper
# the power switch froze (or killed) mid-step: it no longer owns the camera. Its run mark is removed below, so if it resumes it stops at
# its next step (step()); this helper waits 2 s for a step it may be finishing, then goes on. (Before: "another helper is at work",
# nothing done, a half-applied camera left as it was.)
NOW=`date +%s`
if [ -f $BUSY ]; then
    T=; BN=; read T BN REST < $BUSY
    case "$T" in ''|*[!0-9]*) T=0 ;; esac
    case "$BN:$N" in
        *[!0-9:]*|:*|*:) OLD= ;;
        *) [ "$BN" -lt "$N" ] && OLD=$BN || OLD= ;;
    esac
    if [ -n "$OLD" ]; then say "the busy mark is power-on $OLD's (frozen by the switch): that helper no longer owns the camera"
    elif [ $((NOW - T)) -lt 300 ] && [ $((NOW - T)) -ge 0 ]; then say "another helper is at work ($BUSY is there)"; say "END: nothing is done"; exit 1
    else say "a busy mark older than five minutes is ignored"; fi
fi
echo "$NOW $N" > $BUSY
# marks of earlier power-ons, and their step results
for f in $R/fx2boot.g*; do [ "$f" = "$R/fx2boot.g$N" ] || rm -f "$f"; done
[ -n "$OLD" ] && sleep 2
rm -f $R/fx2boot_*.txt $R/fx2boot_X31.arm      # X31.arm: 2026-12-08 (LOCAL, og69/keytrigger)

[ -f /version.txt ] || stop "/version.txt is not there"
[ "`cat /version.txt`" = "$FIRMWARE" ] || stop "the camera's firmware is not the one this build was made for (/version.txt)"

# ---- the SD card as the on/off switch (2026-11-27). Measured on an FX2, card in then out: /dev/mmcb1 (a formatted card: whole device plus
# first partition) is there exactly when a card is in, and /dev/mmcb (any card) likewise; /dev/mmcb-char is there either way because it is
# the slot's controller, so it must NOT be the test. Nothing else in /dev or /sys/block changes with the card. The usual names
# (/sys/block/mmcblk0, /sys/bus/mmc) do not exist on this camera, which is why the block nodes are tested directly.
# Only a power-on run is gated: "run now" over USB is an explicit command from an operator, who can see the camera.
# 2026-12-04: the card is looked for once a second for up to SD_WAIT seconds, not once. At a power-on the helper can start before the
# camera has found the card again (about half of the power-ons on 2026-12-02 logged "no SD card" with a card in the slot). Waiting
# changes nothing else: no counter is read or written before the card is found, and a slot that stays empty still stops here.
# 2026-12-04 (later): 30 -> 5. On the camera the card was always found within 2 s of power-on; with 30 s a card put in after
# power-on still switched the plan on mid-session (4K, then 5.7K a few seconds after the card went in). The switch is decided at power-on.
SD_WAIT=5
if [ "$HOW" != now ]; then
    i=0
    while [ ! -e /dev/mmcb1 ] && [ ! -e /dev/mmcb ]; do
        i=$((i + 1))
        [ $i -ge $SD_WAIT ] && off_putback "no SD card (/dev/mmcb1 and /dev/mmcb absent for $SD_WAIT s): the switch is off, nothing is applied"
        sleep 1
    done
    if [ -e /dev/mmcb1 ]; then
        say "SD card present (/dev/mmcb1, after $i s): the switch is on"
    else
        say "SD card present (/dev/mmcb, no partition yet, after $i s): the switch is on"
    fi
fi

[ -f $D/plan ] || stop "no plan is chosen ($D/plan is absent)"
PLAN=`cat $D/plan`
if [ -n "$RAM_TRIAL" ] && [ "$PLAN" != "$RAM_PLAN" ]; then stop "RAM plan changed during startup"; fi
case "$PLAN" in
    check) STEPS="X21" ;;                            # read-only: the kit's check built for a process outside the application (X21)
    og2560) STEPS="L13 H5 L16 X19 S16" ;;            # 3840x2560 open gate, 23.98p/24p (the kit's og2560)
    og2560pal) STEPS="L13 P5 L16 X19 S16" ;;         # the same on a PAL-set camera, 25p (the kit's og2560 --pal)
    squeeze) STEPS="X20 L13 L5 S16" ;;               # the squeezed open gate (the kit's squeeze): its encoder side is the stock one
    og57) STEPS="L13 K5 K16 X22 S16" ;;              # 5.7K, 5760x3840 at 300 Mbps, 23.98p/24p (the kit's og57)
    og57pal) STEPS="L13 J5 K16 X22 S16" ;;           # 5.7K on a PAL-set camera, 25p (the kit's og57 --pal)
    # 2026-12-02: the De-Squeeze Display menu (kit 1.0, U37: fx2_apply.py --dsq-menu) added as the last step of each open-gate plan.
    # U37 goes LAST (after S16): it drives the preview lines S16 sets up. Sony's own De-Squeeze Display setting will be forced to Off
    # the first time the new menu is used, through Sony's own code, and that one setting persists after a battery pull.
    og2560dsq) STEPS="L13 H5 L16 X19 S16 U37" ;;
    og2560paldsq) STEPS="L13 P5 L16 X19 S16 U37" ;;
    og57dsq) STEPS="L13 K5 K16 X22 S16 U37" ;;
    og57paldsq) STEPS="L13 J5 K16 X22 S16 U37" ;;
    # 2026-12-04: 5.7K + the viewfinder at 3:2 (E16 after S16: De-Squeeze Display 1.3x shows the whole frame unsqueezed). Display only.
    og57evf) STEPS="L13 K5 K16 X22 S16 E16" ;;
    og57palevf) STEPS="L13 J5 K16 X22 S16 E16" ;;
    # 2026-12-06 (LOCAL draft): og57evf + ARRI LogC4 in place of S-Log3 (R16, logc4_fx2_v1). Coprocessor RAM only; R16 goes last.
    og57evflogc4) STEPS="L13 K5 K16 X22 S16 E16 R16" ;;
    # 2026-12-07 (LOCAL): og57evflogc4 + ARRI Wide Gamut 4 in place of S-Gamut3.Cine (C16, awg4_fx2_v1: table A of backup block 0x02a4000d).
    # Coprocessor RAM; C16 goes last. If the camera keeps table A across a power-off, C16 says NOTHING TO DO, which counts as done.
    og57evflc4awg4) STEPS="L13 K5 K16 X22 S16 E16 R16 C16" ;;
    # 2026-12-08 (LOCAL, FX2_Report/emu/og69/osd/mode): og57evflc4awg4 with the mode probe X28 after it (at the end, below): 30 s of the
    # STILL/MOVIE words and a mode badge on the screen. The plan's steps, banners and outcome are og57evflc4awg4's.
    og57lc4probe) STEPS="L13 K5 K16 X22 S16 E16 R16 C16" ;;
    # 2026-12-08 (LOCAL, FX2_Report/emu/og69/sdsettings/DESIGN_CARDSEL.md): FX2BOOT/SETTINGS.TXT on the card picks the steps (card_select).
    cardsel) STEPS="X29" ;;
    # 2026-12-10 (LOCAL, FX2_Report/emu/loader_dsq): keysdsq = cardsel's trigger=keys baked in (no card, no SETTINGS.TXT). The block below
    # sets gate=57k log=logc4 gamut=awg4 trigger=keys and goes straight to key_mode; STEPS="X31" is never run (key_mode exits first).
    keysdsq) STEPS="X31" ;;
    # Isolated PR37 playback state, guarded in STILL before applying any patch.
    play57) STEPS="X36 X22 X32 X33" ;;
    playkeys) STEPS="X36 X23" ;;
    # 2026-12-07 (LOCAL, FX2_Report/emu/og69): 6.9K, 6912x2880 (2.4:1, the whole 3:2 sensor with rows reduced 1.6 times: for 1.6x
    # anamorphic lenses). The public kit's og69 (L13 C5 C16 C19 S16) with its steps renamed: M5/M16 = public C5/C16 (this kit's C16 is
    # AWG4), X24 = public C19 built for a process outside the camera application (as X22 is K19). NOT YET RUN ON AN FX2.
    # A step written "-X23" is the OTHER encoder design's put-back, run first and allowed to refuse (step_pre): the encoder side outlives a
    # switch-off, and X24 refuses sites that hold the 5.7K design.
    og69) STEPS="-X23 L13 M5 M16 X24 S16 B16" ;;
    og69lc4awg4) STEPS="-X23 L13 M5 M16 X24 S16 B16 R16 C16" ;;
    # The menu plans: the selector X26 (read-only) reads Sony's De-Squeeze Display setting at power-on and picks the steps below
    # (select_plan): 2.0x = 6.9K, Off or 1.3x = 5.7K (1.3x = the 3:2 viewfinder of E16). Any other answer applies nothing.
    menu) STEPS="X26" ;;
    menulc4awg4) STEPS="X26" ;;
    menuall) STEPS="X26" ;;
    *) stop "the plan file does not hold a plan of this build" ;;
esac
say "plan $PLAN: $STEPS"
# 2026-12-08 (LOCAL, FX2_Report/emu/og69/keyprobe): the button probe X30, only for the plan cardsel when SETTINGS.TXT says probe=keys.
# READ-ONLY research for a button-triggered loader: for 74 s it reads an 8 MiB window of the camera application every 250 ms and logs
# each word that changes, while a badge at the top left prompts: 1 WAIT, 2 HOLD C1, 3 WAIT, 4 HOLD C2, 5 WAIT, 6 HOLD C3, 7 WAIT,
# 8 MOVIE, 9 STILL, 10 PLAY, 11 PLAY, 12 DONE. Runs after everything else (stock path: after the put-backs; plan path: after the plan,
# the counter cleared), before the kit's result goes back. The busy mark goes first: a camera switched off during the 74 s must not
# leave a mark that stops the next power-on's helper. Whatever it reports, the outcome of the plan stands.
# Its report stays in /tmp_wbshd/fx2boot_X30.txt; loader_status prints its "kp", "mode", "badge" and "!!" lines.
key_probe() {
    rm -f $BUSY
    say "X30: the button probe runs for 74 s; follow the prompts at the top left of the screen"
    step X30 || say "X30: $OUT; the plan stands all the same"
}

# 2026-12-08 (LOCAL, FX2_Report/emu/og69/keytrigger/DESIGN_KEYTRIGGER.md): trigger=keys (plan cardsel). Nothing at power-on: the camera
# is put back to stock exactly as for gate=off, then the key watcher X31 waits. Hold C1 for 2 s = the open gate (the 5.7K steps), hold
# C2 for 2 s = the colour (R16 if log=logc4, C16 if gamut=awg4). X31 fires only in STILL. v5 (2026-12-11): in MOVIE or playback the keys
# are ignored outright (no ring, nothing armed for later) so they stay free for the camera's own settings while filming.
# Toggle (2026-12-08, user: "both keys"): a hold of a key whose feature is on puts it back: C1 = E17 S17 X23 K17 K6 L14 (the reverse
# of the gate steps; the kit's put-backs, NOT YET RUN ON AN FX2), C2 = R17 / C17. Same STILL rule. The arm file says which are on.
# Each fire runs its steps with the power-on plan's own rules: the busy mark, the kit's result set aside, the Rule B counter, the stage
# banners. 2026-12-11: a failed "on" puts back exactly what it applied (key_fire) and the watch goes on; a failed put-back ends it with DO NOT RECORD.
# The watch goes on (on, off, on, ...) until X31 stops or the camera is switched off. A newer power-on's helper removes this one's run mark: X31 stops and this helper ends at once,
# touching nothing (the busy mark and the kit's file are the newer helper's by then). X31 never writes the kit's result file: its own
# report is /tmp_wbshd/fx2boot_X31.txt (kept per fire as fx2boot_X31_c1.txt / _c2.txt); loader_status prints its kw/FIRE/STOP lines.
# 2026-12-10 (LOCAL, FX2_Report/emu/red): C3 for 2 s = RED Log3G10 + REDWideGamutRGB (O16 O18), again = back (O17 O19); armed when the
# four steps are installed. C2 and C3 exclude each other: a hold of one while the other is on runs the other's put-back, then its own steps.
KW=$R/fx2boot_X31.txt
# 2026-12-11 (LOCAL, stability): the put-back of each "on" step of a key action. A failed "on" now undoes exactly the steps it applied,
# newest first (before: give_up put back only the encoder side and the colour, left L13 K5 K16 S16 E16 applied, said STOCK, and ended the
# key watch; seen on camera 2026-12-11 23:43Z when U37 refused).
undo_of() { case $1 in L13) echo L14 ;; K5) echo K6 ;; K16) echo K17 ;; X22) echo X23 ;; S16) echo S17 ;; E16) echo E17 ;; V16) echo V17 ;;
                       R16) echo R17 ;; C16) echo C17 ;; O16) echo O17 ;; O18) echo O19 ;; esac; }
key_fire() {
    # $1 = c1|c2|c3, $2 = on|off. Returns 0 when every step is done; 2 when an "on" failed and everything it applied is put back (the
    # watch goes on; the Rule B counter is put back as it was). Ends the helper (finish, DO NOT RECORD) when that cannot be shown: an
    # undo step fails, a step reports UNDO INCOMPLETE, or an "off" stops part-way.
    echo "`date +%s` $N" > $BUSY
    set_aside || { say "X31: $APP_WHY; C${1#c} is not changed (hold it again later)"; rm -f $BUSY; return 1; }
    ATTEMPTS=`ctr_read $ATTEMPT_CTR`
    ctr_write $ATTEMPT_CTR $((ATTEMPTS + 1))
    if [ $1 = c3 ]; then MSGPLAN=kr_$2; elif [ $2 = on ]; then MSGPLAN=ks_${SL}_${SC}; else MSGPLAN=kx_${SL}_${SC}; fi
    say "X31: $1 $2 -> $STEPS (Rule B: attempt counter -> $((ATTEMPTS + 1)))"
    SHOWN=; DID=
    for S in $STEPS; do
        if ! step $S; then
            BAD=$S; BADOUT=$OUT
            [ $OUT = undo ] && finish "C${1#c} stopped at $S (UNDO INCOMPLETE): do not record; take the battery out for 10 s"
            if [ $2 = off ]; then
                case $1 in
                    c1) finish "C1's put-back stopped at $S ($OUT): the camera is between open gate and stock: do not record; take the battery out for 10 s" ;;
                    c3) finish "C3's put-back stopped at $S ($OUT): do not record; switch off and on with the card in (the loader puts the colour back at power-on)" ;;
                    *) finish "C2's put-back stopped at $S ($OUT): do not record; run awg4_undo_usb and logc4_undo_usb over USB" ;;
                esac
            fi
            # the step may have written part of its sites when its result is missing or cut: its own put-back goes first
            case $OUT in cut|none) U=`undo_of $S`; [ -z "$U" ] || DID="$U $DID" ;; esac
            say "X31: C${1#c} on stopped at $S ($OUT); putting back what it applied:${DID:- nothing}"
            for U in $DID; do
                step $U || finish "C${1#c} on stopped at $BAD ($BADOUT), and its put-back stopped at $U ($OUT): do not record; take the battery out for 10 s"
            done
            if [ $1 != c1 ]; then
                colour_back || finish "C${1#c} on stopped at $BAD ($BADOUT); the colour could not be put back ($C: $OUT): do not record; switch off and on with the card in"
            fi
            if [ $ATTEMPTS -gt 0 ]; then ctr_write $ATTEMPT_CTR $ATTEMPTS; else ctr_clear $ATTEMPT_CTR; fi
            case $1 in c1) show_msg "C1 FAILED: GATE OFF" ;; c2) show_msg "C2 FAILED: LOOK OFF" ;; *) show_msg "C3 FAILED: LOOK OFF" ;; esac
            say "X31: $1 on: stopped at $BAD ($BADOUT); everything it applied is put back; Rule B counter back to $ATTEMPTS; the key watch goes on"
            restore
            rm -f $BUSY
            return 2
        fi
        U=`undo_of $S`; [ -z "$U" ] || DID="$U $DID"
        if [ "$PLAN" != playkeys ]; then
            T=`stage_text $MSGPLAN $S`; [ -z "$T" ] || show_msg "$T"
        fi
    done
    # Confirm only the final mode, after every step (including look removal).
    if [ "$PLAN" = playkeys ]; then
        case "$1:$2" in
            c1:on) show_msg "GATE ON" ;;
            c1:off) show_msg "GATE OFF" ;;
            c2:on) show_msg "ARRI ON" ;;
            c3:on) show_msg "RED ON" ;;
            c2:off|c3:off) show_msg "LOOK OFF" ;;
        esac
    else
        [ -n "$SHOWN" ] || show_msg "FX2 LOADER DONE"
    fi
    ctr_clear $ATTEMPT_CTR
    say "X31: $1 $2: every step done; Rule B counter cleared"
    restore
    rm -f $BUSY
    return 0
}
# PLAY runs only while browsing from STILL. G_ON/L_ON/R_ON are the user's
# requested capture state. They survive the round trip, never a power cycle.
transition_steps() {
    for NEXT_STEP in "$@"; do
        [ -e $R/fx2boot.g$N ] || exit 1
        step "$NEXT_STEP" || finish "v4 $W stopped at $NEXT_STEP ($OUT): do not record; remove battery for 10 s"
    done
}
transition() {
    echo "`date +%s` $N" > $BUSY
    set_aside || finish "v4 cannot reserve result ($APP_WHY): do not record"
    ATTEMPTS=`ctr_read $ATTEMPT_CTR`
    ctr_write $ATTEMPT_CTR $((ATTEMPTS + 1))
    say "v4 $W switching, capture keys ${ONS:--}"
    # Never block a transition with a progress banner.
    case "$W:$ROUTE" in
        play:" S")
            transition_steps X39
            [ -z "$R_ON" ] || transition_steps $RED_OFF
            [ -z "$L_ON" ] || transition_steps $LOOK_OFF
            [ -z "$G_ON" ] || transition_steps $GATE_OFF
            PLAY_STAGE=0
            # Only the reader profile and clip class are shared. X22 stays
            # on the capture path. Recheck after any long capture put-back.
            [ -z "$G_ON" ] || transition_steps X39
            for S in X37 X32 X33; do
                [ -e $R/fx2boot.g$N ] || exit 1
                step $S || give_up
                case $S in X37) PLAY_STAGE=1 ;; X32) PLAY_STAGE=2 ;; X33) PLAY_STAGE=3 ;; esac
            done
            transition_steps X39
            ROUTE=" P"
            show_msg "PLAYBACK READY" ;;
        back:" P")
            transition_steps X36 X34 X35 X38 X36
            PLAY_STAGE=0
            [ -z "$G_ON" ] || transition_steps $GATE
            [ -z "$L_ON" ] || transition_steps $LOOK
            [ -z "$R_ON" ] || transition_steps $RED
            [ -z "$G_ON" ] || transition_steps X36
            ROUTE=" S"
            if [ -n "$G_ON" ]; then show_msg "5.7K READY"; else show_msg "STOCK READY"; fi ;;
        *) finish "v4 unexpected mode change: do not record" ;;
    esac
    ctr_clear $ATTEMPT_CTR
    restore
    rm -f $BUSY
    say "v4 $W ready, capture keys ${ONS:--}"
}
key_mode() {
    case "$ARM" in
        123) M="HOLD C1, C2 OR C3"; K="C1 (open gate), C2 (colour) or C3 (RED look)" ;;
        12) M="HOLD C1 OR C2"; K="C1 (open gate) or C2 (colour)" ;;
        13) M="HOLD C1 OR C3"; K="C1 (open gate) or C3 (RED look)" ;;
        23) M="HOLD C2 OR C3"; K="C2 (colour) or C3 (RED look)" ;;
        1) M="HOLD C1: OPEN GATE"; K="C1 (open gate)" ;;
        3) M="HOLD C3: RED LOOK"; K="C3 (RED look)" ;;
        *) M="HOLD C2: ARRI LOOK"; K="C2 (colour)" ;;
    esac
    if [ "$PLAN" = playkeys ]; then
        ROUTE=" S"
        say "settings ($SRC): automatic playback from STILL, C1 gate, C2 ARRI, C3 RED"
        M="START READY"
    else
        say "settings ($SRC): trigger=keys gate=$SG log=$SL gamut=$SC: nothing at power-on; the key watcher X31 waits for $K, 2 s in STILL; hold again = back to stock"
        stock_both || finish "trigger=keys, but the encoder side could not be shown stock ($S: $OUT): do not record; take the battery out for 10 s"
        colour_back || finish "trigger=keys: the encoder side is stock, but the colour could not be put back ($C: $OUT): do not record; run awg4_undo_usb and logc4_undo_usb over USB"
    fi
    show_msg "$M"
    restore
    rm -f $BUSY
    [ -f $D/libJit_fx2_X31.so ] || { say "X31: $D/libJit_fx2_X31.so is absent"; say "END: plan $PLAN, trigger=keys, no key watcher: nothing applied, the camera is stock"; exit 0; }
    GATE="L13 K5 K16 X22 S16 E16"; GATE_OFF="E17 S17 X23 K17 K6 L14"   # 2026-12-11 (LOCAL): U37 dropped from C1 (user: "just 5.7 open gate"). On camera the cave U37 refused from the loader ("appFw.so is not in this process's list of mappings": readcheck's pb path reads /proc/self/maps, the loader runs it outside the camera app) and its refusal sent the whole gate back to stock.
    if [ "$PLAN" = playkeys ]; then
        GATE="$GATE V16"
        GATE_OFF="V17 $GATE_OFF"
    fi
    LOOK=; LOOK_OFF=
    [ "$SL" = logc4 ] && { LOOK="R16"; LOOK_OFF="R17"; }
    [ "$SC" = awg4 ] && { LOOK="$LOOK C16"; LOOK_OFF="$LOOK_OFF C17"; }
    # 2026-12-10 (LOCAL, FX2_Report/emu/red): C3 = RED Log3G10 + REDWideGamutRGB. C2 and C3 share the records and table A, so a hold of
    # one while the other is on runs the other's put-back first (in one fire: a failure anywhere ends as an "on" failure, give_up).
    RED="O16 O18"; RED_OFF="O17 O19"
    BACK=X23
    [ "$PLAN" = playkeys ] || ROUTE=
    G_ON=; L_ON=; R_ON=; DONE_KEYS=; KWBAD=0
    while :; do
        if [ "$PLAN" = playkeys ]; then
            if [ "$G_ON" = 1 ]; then ARM=123; else ARM=1; fi
        fi
        rm -f $KW
        ONS=$G_ON$L_ON$R_ON
        echo "arm $ARM on ${ONS:--} run $N$ROUTE" > $R/fx2boot_X31.arm
        LD_PRELOAD="$D/libJit_fx2_X31.so" /bin/busybox true
        [ -e $R/fx2boot.g$N ] || { say "END: plan $PLAN, trigger=keys: a newer power-on's helper has started; this helper ends here and touches nothing"; exit 0; }
        # 2026-12-11 (LOCAL, stability): a report cut short once is retried (up to 3 in a row) before the watch ends
        if [ ! -f $KW ] || ! grep -q '^== done' $KW; then
            KWBAD=$((KWBAD + 1)); [ $KWBAD -ge 3 ] && { say "X31: no complete report, 3 times in a row; the key watch ends"; break; }
            say "X31: no complete report ($KWBAD of 3); the watch starts again"; sleep 1; continue
        fi
        KWBAD=0
        sed -n '/^kw /s/^/    /p' $KW >> $LOG
        W=`grep -m1 '^FIRE ' $KW | sed 's/^FIRE //'`
        if [ "$PLAN" = playkeys ]; then
            case $W in play|back) transition; continue ;; esac
            [ "$ROUTE" = " S" ] || finish "playback watcher ended: do not record; remove battery for 10 s"
        fi
        case "$W:$G_ON:$L_ON:$R_ON" in
            c1::*) STEPS=$GATE; H=on ;;
            c1:1:*) STEPS=$GATE_OFF; H=off ;;
            c2:*::) STEPS=$LOOK; H=on ;;
            c2:*::3) STEPS="$RED_OFF $LOOK"; H=on ;;
            c2:*:2:*) STEPS=$LOOK_OFF; H=off ;;
            c3:*::) STEPS=$RED; H=on ;;
            c3:*:2:) STEPS="$LOOK_OFF $RED"; H=on ;;
            c3:*:*:3) STEPS=$RED_OFF; H=off ;;
            *) say "X31: `grep -m1 '^STOP' $KW`"; break ;;
        esac
        case "$W$ARM" in c11|c112|c113|c1123|c212|c22|c223|c2123|c33|c313|c323|c3123) ;; *) say "X31: FIRE $W for a key that is not armed: the key watch ends"; break ;; esac
        mv $KW $R/fx2boot_X31_$W.txt
        if [ "$PLAN" = playkeys ] && [ "$W" != c1 ] && [ -z "$G_ON" ]; then
            say "X31: $W ignored with gate off; switch to recording with C1 first"
            continue
        fi
        if [ "$PLAN:$W:$H" = playkeys:c1:off ]; then
            [ -z "$R_ON" ] || STEPS="$RED_OFF $STEPS"
            [ -z "$L_ON" ] || STEPS="$LOOK_OFF $STEPS"
        fi
        key_fire $W $H; KR=$?
        if [ $KR = 0 ]; then
            DONE_KEYS="$DONE_KEYS $W:$H"
            case "$W:$H" in c1:on) G_ON=1 ;; c1:off) G_ON=; [ "$PLAN" = playkeys ] && { L_ON=; R_ON=; } ;; c2:on) L_ON=2; R_ON= ;; c2:off) L_ON= ;; c3:on) R_ON=3; L_ON= ;; c3:off) R_ON= ;; esac
        elif [ $KR = 2 ]; then
            DONE_KEYS="$DONE_KEYS $W:failed"
            case $W in c2|c3) L_ON=; R_ON= ;; esac        # colour_back put the whole colour back to stock
        fi
    done
    rm -f $R/fx2boot_X31.arm
    restore
    ONNOW="${G_ON:+open gate}${G_ON:+${L_ON:+ + }}${L_ON:+colour}${R_ON:+${G_ON:+ + }}${R_ON:+RED look}"
    [ "$ROUTE" != " P" ] || finish "watch lost during playback: do not record; remove battery for 10 s"
    say "END: plan $PLAN, trigger=keys: key actions:${DONE_KEYS:- none}; on now: ${ONNOW:-nothing (stock)}; the key watch has ended"
    exit 0
}

case $PLAN in og57lc4probe|cardsel) card_check ;; esac     # 2026-12-08 (LOCAL): the power-on card check X29, read-only, before anything else

# ---- Rule B trip check (CLAUDE.md § 3). Done BEFORE the im.elf wait so a bricked boot does not burn 30 s before self-remove.
# Only on plans that write (the check plan is read-only). The counter is incremented later, once the helper is committed to running steps.
if [ "$PLAN" != check ]; then
    [ -d $CTR_DIR ] || mkdir -p $CTR_DIR 2>/dev/null
    ATTEMPTS=`ctr_read $ATTEMPT_CTR`
    if [ $ATTEMPTS -ge 3 ]; then
        say "Rule B: three uncleared helper attempts in a row — removing the loader"
        self_remove
        rm -f $BUSY
        exit 0
    fi
fi

find_app || stop "$APP_WHY"
if [ "$HOW" = now ]; then say "camera application: process $PID"; sleep 3; else say "camera application: process $PID; waiting $SETTLE s"; sleep $SETTLE; fi
# the kit's last result (of an earlier session, or of the "run now" step that started this): aside for now, back at the end
set_aside || stop "$APP_WHY"

if [ "$PLAN" = check ]; then
    for S in $STEPS; do step $S read || stop "the read-only plan stopped at $S"; done
    restore
    say "END: plan check, every step done"
    rm -f $BUSY
    exit 0
fi
# The step that puts the encoder side back, once the plan is known to have one. It must match the plan's own encoder step: X20 puts back
# the 4K design (og2560, og2560pal) and X23 the 5.7K one (og57, og57pal); the squeeze plan's encoder side is the stock one, so it is X20.
case $PLAN in
    og57|og57pal|og57dsq|og57paldsq|og57evf|og57palevf|og57evflogc4|og57evflc4awg4|og57lc4probe|cardsel|play57|playkeys) BACK=X23 ;;
    og69|og69lc4awg4) BACK=X25 ;;                    # 2026-12-07 (LOCAL): X25 puts back the 6.9K encoder design (public C20)
    menu|menulc4awg4|menuall) BACK= ;;                       # chosen with the steps, below
    *) BACK=X20 ;;
esac

MSGPLAN=$PLAN                         # 2026-12-08: the plan the power-on message names (a menu plan sets the branch it took)
[ "$PLAN" = og57lc4probe ] && MSGPLAN=og57evflc4awg4      # the probe plan shows og57evflc4awg4's banners
# ---- 2026-12-07 (LOCAL): the menu plans. The selector X26 reads Sony's De-Squeeze Display setting in the camera application (one word,
# read-only, after checking Sony's getter code is the 1.01 one) and its result picks the steps. This runs BEFORE the Rule B increment: a
# selector that gives no answer applies nothing, so it is not an attempt. It does put both encoder designs back (the encoder side
# outlives a switch-off), so "nothing applied" still ends stock, as the SD-card switch does.
if [ "$PLAN" = menu ] || [ "$PLAN" = menulc4awg4 ] || [ "$PLAN" = menuall ]; then
    SEL=none
    # 2026-12-07 (camera): the FX2's busybox has no `head`; `grep -m1` and `sed` are applets (fx2boot.sh uses both elsewhere).
    if step X26 read; then SEL=`grep -m1 '^SELECT ' $R/fx2boot_X26.txt | sed 's/^SELECT //'`
    elif [ $OUT = busy ]; then stop "the selector could not run (a result file is in the way); nothing is applied"; fi
    case "$PLAN:$SEL" in
        menu:2) STEPS="-X23 L13 M5 M16 X24 S16 B16"; BACK=X25; MSGPLAN=og69 ;;
        menu:0|menu:1) STEPS="-X25 L13 K5 K16 X22 S16 E16"; BACK=X23; MSGPLAN=og57evf ;;
        menulc4awg4:2) STEPS="-X23 L13 M5 M16 X24 S16 B16 R16 C16"; BACK=X25; MSGPLAN=og69lc4awg4 ;;
        menulc4awg4:0|menulc4awg4:1) STEPS="-X25 L13 K5 K16 X22 S16 E16 R16 C16"; BACK=X23; MSGPLAN=og57evflc4awg4 ;;
        menuall:2) STEPS="-X23 L13 M5 M16 X24 S16 B16 I16 G16"; BACK=X25; MSGPLAN=og69 ;;
        menuall:0|menuall:1) STEPS="-X25 L13 K5 K16 X22 S16 E16 I16 G16"; BACK=X23; MSGPLAN=og57evf ;;
        *)  say "selector: De-Squeeze Display gave no usable answer (SELECT $SEL): nothing is applied; both encoder designs go back to stock"
            if stock_both; then
                colour_back || finish "nothing applied; the encoder side is stock, but the colour could not be put back ($C: $OUT): do not record; run awg4_undo_usb and logc4_undo_usb over USB"
                restore; say "END: plan $PLAN, nothing applied, the encoder side is stock, the colour is $COL (the attempt counter is untouched)"; rm -f $BUSY; exit 1
            fi
            finish "nothing applied, but the encoder side could not be shown stock ($S: $OUT): do not record; take the battery out for 10 s" ;;
    esac
    case $SEL in 2) SIZE="6.9K (2.0x)" ;; *) SIZE="5.7K (Off / 1.3x)" ;; esac
    say "selector: De-Squeeze Display $SEL -> $SIZE: $STEPS"
fi

# ---- 2026-12-08 (LOCAL, FX2_Report/emu/og69/sdsettings/DESIGN_CARDSEL.md): the plan cardsel. X29 (card_check, above) read
# FX2BOOT/SETTINGS.TXT and wrote only checked lines: "key <gate|log|gamut> <value>", "keyerr ...", "keys end <n>" (fx2boot_keys.h).
# The shell never reads the file's own text. Defaults = og57evflc4awg4 (no file, or no complete card report). Anything not understood
# (a keyerr, an unreadable file, a value not in the lists below) applies nothing and puts everything back: never a guess. Like the menu
# selector it runs BEFORE the Rule B increment: a stock end is not an attempt.
if [ "$PLAN" = cardsel ] || [ "$PLAN" = keysdsq ]; then
  if [ "$PLAN" = keysdsq ]; then
    # 2026-12-10 (LOCAL): keysdsq bakes cardsel's trigger=keys with gate=57k — no card, no X29, no SETTINGS.TXT. The shared validation
    # and the trigger=keys dispatch below then arm the keys and run key_mode (C1 = double-tap then hold, open gate + de-squeeze).
    SG=57k; SL=logc4; SC=awg4; SP=off; ST=keys; SERR=; SRC="baked in (no card)"
  else
    F=$R/fx2boot_X29.txt
    SG=57k; SL=logc4; SC=awg4; SP=off; ST=power; SERR=
    if [ -f $F ] && grep -q '^== done' $F; then
        if grep -q '^found FX2BOOT/SETTINGS.TXT' $F; then
            SRC="FX2BOOT/SETTINGS.TXT"
            grep -q '^keys end ' $F || SERR="the settings file could not be read"
            grep -q '^keyerr ' $F && SERR="SETTINGS.TXT `grep -m1 '^keyerr ' $F | sed 's/^keyerr //'`"
            V=`grep -m1 '^key gate ' $F | sed 's/^key gate //'`; [ -z "$V" ] || SG=$V
            V=`grep -m1 '^key log ' $F | sed 's/^key log //'`; [ -z "$V" ] || SL=$V
            V=`grep -m1 '^key gamut ' $F | sed 's/^key gamut //'`; [ -z "$V" ] || SC=$V
            V=`grep -m1 '^key probe ' $F | sed 's/^key probe //'`; [ -z "$V" ] || SP=$V
            V=`grep -m1 '^key trigger ' $F | sed 's/^key trigger //'`; [ -z "$V" ] || ST=$V      # 2026-12-08 (LOCAL, og69/keytrigger)
        else SRC="defaults: no FX2BOOT/SETTINGS.TXT"; fi
    else SRC="defaults: the card check gave no complete report"; fi
  fi
    case "$SG" in 57k|off) ;; *) [ -n "$SERR" ] || SERR="gate=$SG is not 57k or off" ;; esac
    case "$SL" in logc4|slog3) ;; *) [ -n "$SERR" ] || SERR="log=$SL is not logc4 or slog3" ;; esac
    case "$SC" in awg4|sgamut3cine) ;; *) [ -n "$SERR" ] || SERR="gamut=$SC is not awg4 or sgamut3cine" ;; esac
    case "$SP" in keys|off) ;; *) [ -n "$SERR" ] || SERR="probe=$SP is not keys or off" ;; esac      # 2026-12-08 (LOCAL, og69/keyprobe)
    case "$ST" in power|keys) ;; *) [ -n "$SERR" ] || SERR="trigger=$ST is not power or keys" ;; esac  # 2026-12-08 (LOCAL, og69/keytrigger)
    [ "$ST" = keys ] && [ "$SP" = keys ] && { [ -n "$SERR" ] || SERR="trigger=keys and probe=keys cannot be used together"; }
    # trigger=keys: C1 is armed when gate=57k, C2 when log=logc4 or gamut=awg4; with nothing to arm it is gate=off's stock path
    if [ -z "$SERR" ] && [ "$ST" = keys ]; then
        ARM=
        [ "$SG" = 57k ] && ARM=1
        if [ "$SL" = logc4 ] || [ "$SC" = awg4 ]; then ARM=${ARM}2; fi
        # 2026-12-10 (LOCAL, FX2_Report/emu/red): C3 (RED look) is armed whenever this install has its four steps
        [ -f $D/libJit_fx2_O16.so ] && [ -f $D/libJit_fx2_O17.so ] && [ -f $D/libJit_fx2_O18.so ] && [ -f $D/libJit_fx2_O19.so ] && ARM=${ARM}3
        [ -n "$ARM" ] && key_mode
        say "settings: trigger=keys with gate=off log=slog3 gamut=sgamut3cine: no key has anything to do"
    fi
    if [ -n "$SERR" ] || [ "$SG" = off ]; then
        if [ -n "$SERR" ]; then M="SETTINGS ERROR: STOCK"; say "settings: $SERR: nothing is applied; everything goes back to stock"
        else M="SETTINGS: STOCK"; say "settings ($SRC): gate=off probe=$SP: nothing is applied; everything goes back to stock (trigger=$ST)"; fi
        if stock_both; then
            colour_back || finish "nothing applied; the encoder side is stock, but the colour could not be put back ($C: $OUT): do not record; run awg4_undo_usb and logc4_undo_usb over USB"
            show_msg "$M"
            [ -z "$SERR" ] && [ "$SP" = keys ] && key_probe      # 2026-12-08 (LOCAL): the button probe on a stock camera
            restore; say "END: plan cardsel, nothing applied, the encoder side is stock, the colour is $COL (the attempt counter is untouched)"; rm -f $BUSY
            [ -n "$SERR" ] && exit 1
            exit 0
        fi
        finish "nothing applied, but the encoder side could not be shown stock ($S: $OUT): do not record; take the battery out for 10 s"
    fi
    STEPS="L13 K5 K16 X22 S16 E16"
    case $SL in logc4) STEPS="$STEPS R16" ;; *) STEPS="$STEPS R17" ;; esac      # R17: LogC4 is gone after a power-off; a check only
    case $SC in awg4) STEPS="$STEPS C16" ;; *) STEPS="$STEPS C17" ;; esac       # C17: AWG4 outlives a power-off, so it is put back
    BACK=X23; MSGPLAN=cs_${SL}_${SC}
    say "settings ($SRC): gate=$SG log=$SL gamut=$SC probe=$SP -> $STEPS (trigger=$ST)"
    red_clear || finish "the RED look left from an earlier power-on could not be put back ($C: $OUT): do not record; switch off and on with the card in"
fi

# ---- Rule B: attempt counter increment (CLAUDE.md § 3). The trip check ran earlier, before the im.elf wait. Here the helper is
# committed to running steps: write-once increment, then the step loop. A FAILED plan leaves the counter set (give_up exits without
# clearing it); three failures in a row and the next helper's trip check self-removes the loader.
ATTEMPTS=`ctr_read $ATTEMPT_CTR`
ctr_write $ATTEMPT_CTR $((ATTEMPTS + 1))
say "Rule B: attempt counter -> $((ATTEMPTS + 1)) (cleared on successful apply)"

PLAY_STAGE=0
for S in $STEPS; do
    if [ "$PLAN:$S" = playkeys:X23 ]; then
        # X36 has now verified stable STILL. Cleanup calls also use global S.
        step V17 || finish "HDMI restore failed at startup: do not record"
        red_clear || finish "playback boot could not put back the RED look ($C: $OUT): do not record"
        colour_back || finish "playback boot could not put back the ARRI look ($C: $OUT): do not record"
        S=X23
    fi
    case $S in
        -*) # 2026-12-07 (LOCAL): the other encoder design's put-back, before this plan's own encoder step. DONE, NOTHING TO DO and a
            # refusal (that design is not in place, so its sites hold neither its stock nor its new bytes) all let the plan go on.
            S=${S#-}
            if step $S; then continue; fi
            if [ $OUT = refused ]; then say "$S: refused, so that design is not in place; the plan goes on"; continue; fi
            give_up ;;
        *) step $S || give_up
           if [ "$PLAN" = play57 ] || [ "$PLAN" = playkeys ]; then case $S in X22) PLAY_STAGE=1 ;; X32) PLAY_STAGE=2 ;; X33) PLAY_STAGE=3 ;; esac; fi
           T=`stage_text $MSGPLAN $S`; [ -z "$T" ] || show_msg "$T" ;;    # 2026-12-08: the stage banners
    esac
done
# The combined watcher confirms startup once inside key_mode.
[ "$PLAN" = playkeys ] || [ -n "$SHOWN" ] || show_msg "FX2 LOADER DONE"
# Plan finished with every step DONE. Clear the attempt counter synchronously: we've proved the apply works, this isn't a boot loop.
# (A post-apply crash from the applied plan is not what Rule B is for; the SD-card-out manual switch is the escape hatch for that.)
ctr_clear $ATTEMPT_CTR
say "Rule B: plan ok, attempt counter cleared"
if [ "$PLAN" = playkeys ]; then
    SG=57k; SL=logc4; SC=awg4; SP=off; ST=keys; SRC="baked in (automatic playback)"; ARM=123
    key_mode
fi
# 2026-12-08 (LOCAL, FX2_Report/emu/og69/osd/mode): the probe plan's mode probe X28, after the plan is done and the counter cleared, before
# the kit's result goes back (X28 needs the result file free; a camera switched off during it leaves the kit's file aside, and the next
# helper's set_aside puts it back first). 30 s: it reads five words of the camera application (STILL/MOVIE/S&Q) every 100 ms and keeps a 100x26 mode
# badge at the screen's top left (rewritten when the camera paints over it). Research only: whatever it reports, the plan stays done.
# Its report stays in /tmp_wbshd/fx2boot_X28.txt; loader_status prints its "mode", "badge" and "!!" lines.
# The busy mark goes first: a camera switched off during the 30 s must not leave a mark that stops the next power-on's helper.
if [ "$PLAN" = og57lc4probe ]; then
    rm -f $BUSY
    say "X28: the mode probe runs for 30 s; flip the STILL/MOVIE/S&Q switch now"
    step X28 || say "X28: $OUT; the plan is done all the same"
fi
[ "$PLAN" = cardsel ] && [ "$SP" = keys ] && key_probe      # 2026-12-08 (LOCAL, og69/keyprobe): after the plan, like X28
restore
say "END: plan $PLAN, every step done"
rm -f $BUSY
exit 0
