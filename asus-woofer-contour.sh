#!/usr/bin/env bash
# Woofer volume tracking for ASUS ROG Zephyrus G14 GA403UM (SSID 0x10431044).
#
# The kernel quirk leaves the CS35L56 woofers (AMP1/AMP2 = the firmware
# user_volume register) unlinked from the volume slider: the slider only moves
# the ALC285 analog "Master" that feeds the top tweeters, so the bottom woofers
# stay loud -> boomy when you turn down, weak bass up top.
#
# This daemon reads the *actual dB* the hardware Master control reports and
# mirrors it onto the woofer user_volume, so the woofers track the tweeters
# exactly. This is the userspace equivalent of making the CS35L56 Speaker
# control a vmaster follower (the real kernel fix).
#
#   woofer_dB = OFFSET_DB + master_dB * SLOPE
#
#   OFFSET_DB : woofer level at full volume (Master 0 dB). + = more bass overall.
#   SLOPE     : 1.0 = constant tweeter/woofer balance at every volume.
#               >1.0 adds a loudness contour (bass drops faster as you turn down).
#
# After editing: systemctl --user restart asus-woofer-contour
OFFSET_DB=4
SLOPE=1.0

CARD=2
ZERO_DB_STEP=400          # AMP step == 0 dB (range 0..448 = -100..+12 dB, 0.25 dB/step)

apply() {
    local mline mdb step
    mline=$(amixer -c "$CARD" sget Master 2>/dev/null) || return
    # first dB token on the Master control, e.g. "[-18.00dB]" -> -18.00
    mdb=$(printf '%s' "$mline" | grep -oE '\-?[0-9]+\.[0-9]+dB' | head -1 | sed 's/dB//')
    case "$mdb" in ''|*[!-0-9.]*) return;; esac
    step=$(awk -v m="$mdb" -v off="$OFFSET_DB" -v sl="$SLOPE" -v z="$ZERO_DB_STEP" 'BEGIN{
        db = off + m*sl
        s  = z + db/0.25
        if (s<0)   s=0
        if (s>448) s=448
        printf "%d", s
    }')
    amixer -c "$CARD" sset 'AMP1 Speaker' "$step" >/dev/null 2>&1
    amixer -c "$CARD" sset 'AMP2 Speaker' "$step" >/dev/null 2>&1
}

apply
# Master changes emit a sink event; AMP edits emit "on card", so no feedback loop.
pactl subscribe 2>/dev/null | while read -r line; do
    case "$line" in
        *"on sink"*|*"on server"*) apply ;;
    esac
done
