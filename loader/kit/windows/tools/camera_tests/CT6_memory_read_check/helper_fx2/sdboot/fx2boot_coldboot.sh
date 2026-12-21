#!/bin/sh
# FX2 1.01 start-up loader: the cold-boot helper (2026-12-01). Run by the camera's own shell (busybox), as a process of its own:
#   busybox sh fx2boot_coldboot.sh <folder>
# started by the start-up hook on a COLD boot only (power_on_number() == 0). The main helper (fx2boot.sh) is never called with
# that count; it runs on the suspend-resumed boots that follow.
#
# This helper's one job is Rule A (CLAUDE.md § 3): two cold boots in a row with no SD card in the slot => self-remove the loader.
# It runs no step libraries, touches no flash outside the loader's own /etc/fx2boot/ counter file, and never changes the encoder.
#
# RAM: writes its one log line to /tmp_wbshd/fx2boot.log. Flash: writes /etc/fx2boot/coldboot_nosd (one decimal digit, atomic
# rename), and on the trip condition unlinks /etc/ld.so.preload and empties /etc/fx2boot/.
D=$1
R=/tmp_wbshd
LOG=$R/fx2boot.log
CTR_DIR=/etc/fx2boot
COLD_NOSD_CTR=$CTR_DIR/coldboot_nosd
PATH=/sbin:/bin:/usr/sbin:/usr/bin
export PATH

say() { echo "fx2boot[cold]: $*" >> $LOG; }

ctr_read() {
    [ -f "$1" ] || { echo 0; return; }
    V=`cat "$1" 2>/dev/null`
    case "$V" in ''|*[!0-9]*) echo 0 ;; *) echo "$V" ;; esac
}
ctr_write() {
    echo "$2" > "$1.new" && mv -f "$1.new" "$1" && sync 2>/dev/null     # 2026-12-04: flushed, as in fx2boot.sh
}
ctr_clear() { rm -f "$1"; sync 2>/dev/null; }

# Rule A removal: same order as the main helper. The single unlink of /etc/ld.so.preload makes the next cold boot stock;
# the fx2boot/ sweep afterward is housekeeping.
self_remove() {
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

[ -d $R ] || exit 1
# the log shares the main helper's file; small rotation is the main helper's job, not this one's
[ -d $CTR_DIR ] || mkdir -p $CTR_DIR 2>/dev/null
say "COLD-BOOT: start (folder $D)"

# SD card test: same two block nodes the main helper uses (/dev/mmcb1 for a formatted card, /dev/mmcb bare).
if [ -e /dev/mmcb1 ] || [ -e /dev/mmcb ]; then
    if [ -f $COLD_NOSD_CTR ]; then
        say "COLD-BOOT: SD present; clearing cold_nosd counter"
        ctr_clear $COLD_NOSD_CTR
    else
        say "COLD-BOOT: SD present; nothing to clear"
    fi
    exit 0
fi

# No SD card. Read the counter and decide.
C=`ctr_read $COLD_NOSD_CTR`
if [ "$C" -ge 2 ] 2>/dev/null; then
    # a corrupt-high value: treat as a trip
    say "COLD-BOOT: cold_nosd counter is $C (>= 2); Rule A trips, self-removing"
    self_remove
    exit 0
elif [ "$C" -ge 1 ] 2>/dev/null; then
    say "COLD-BOOT: second cold boot in a row with no SD card; Rule A trips, self-removing"
    self_remove
    exit 0
fi
say "COLD-BOOT: first cold boot with no SD card; counter -> 1"
ctr_write $COLD_NOSD_CTR 1
exit 0
