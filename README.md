# ASUS Zephyrus G14 (GA403) — woofer volume fix for Linux

On the ASUS ROG Zephyrus G14 2024/2025 (**GA403**, e.g. GA403UM) the bottom
woofers play at a **fixed loud level** on Linux: turning the volume down only
quietens the top tweeters, so audio gets **boomy / "from a barrel" as you turn
down**, and bass is weak at full volume. This is a small daemon that makes the
woofers track the volume slider, the way they do on Windows.

It is a **userspace workaround** for a missing kernel quirk — see
[*The proper fix*](#the-proper-fix) below.

## Symptoms

- Lowering the volume makes the sound muffled/boomy instead of just quieter.
- Only the **top** speakers respond to the slider; the **bottom** ones don't.
- Bass feels weak at 100% volume.
- Bluetooth / wired headphones are unaffected (they bypass the internal amps).

## Affected hardware

| | |
|---|---|
| Laptop | ASUS ROG Zephyrus G14 2024/2025, **GA403\*** |
| PCI subsystem ID | `0x10431044` (others likely similar) |
| HDA codec | Realtek **ALC285** |
| Smart amps | 2× Cirrus Logic **CS35L56** (the woofers) |

Check yours: `cat /proc/asound/card*/codec#0 | grep Subsystem` and
`dmesg | grep -i cs35l56`.

## Root cause

The volume slider (PipeWire → ALSA **`Master`**) only attenuates the ALC285
**analog** output, which feeds the top **tweeters**. The bottom **woofers** are
driven by the two CS35L56 amps over a digital I²S link, and their level is the
CS35L56 firmware **`user_volume`** register — exposed by the kernel as the
`AMP1/AMP2 Speaker Playback Volume` mixer controls. Nothing links that control
to `Master`, so the woofers stay at their fixed level no matter where the slider
is.

The tweeters' real attenuation, read straight from the hardware `Master`
control, looks like this:

| Slider | `Master` dB (tweeters) |
|---:|---:|
| 100% | 0.00 |
| 75% | −7.50 |
| 50% | −18.00 |
| 30% | −30.75 |
| 20% | −41.25 |
| 6% | −65.25 |

## How the fix works

A user systemd service watches for volume changes and **mirrors the `Master`
dB onto the woofers**:

```
woofer_dB = OFFSET_DB + master_dB * SLOPE
```

Because both the tweeter path (`Master`, analog) and the woofer path
(`user_volume`, digital) are linear-in-dB gains, mirroring keeps the
tweeter/woofer balance **constant at every volume** — which is exactly what the
proper kernel fix (making the CS35L56 `Speaker` control a `vmaster` follower)
would do. No EQ, no guesswork, self-correcting if PipeWire's mapping changes.

## Install

```bash
git clone https://github.com/Dipet/asus-ga403-audio-fix.git
cd asus-ga403-audio-fix
./install.sh
```

The installer copies the daemon to `~/.local/bin`, installs and enables the
user service, and starts it. No root needed.

## Tuning

Edit the two knobs at the top of `~/.local/bin/asus-woofer-contour.sh`, then
`systemctl --user restart asus-woofer-contour`:

- **`OFFSET_DB`** (default `4`) — bass level at full volume. More bass overall →
  raise it; less → lower it. Range is roughly `−10`…`+12`.
- **`SLOPE`** (default `1.0`) — `1.0` keeps the tweeter/woofer balance constant
  at every volume. Use `1.1`–`1.3` if you want bass to drop *faster* than treble
  as you turn down (a loudness contour, less bass when quiet).

> **Note:** the daemon may need adjusting for other GA403 variants — the CS35L56
> amp control range and the card index (`CARD=2`) are read at the top of the
> script. Confirm with `amixer -c <n> scontrols`.

## Uninstall

```bash
./uninstall.sh
```

## `calibrate-woofer.py` (optional)

A measurement/verification tool. It plays pink noise and records the laptop mic
to check the tweeter/woofer balance. **It is not needed for the fix** — the
daemon uses the exact electrical `Master` dB instead, because the laptop mic's
AGC corrupts measurements at low volume. Kept here for anyone who wants to
verify acoustically or adapt the approach.

## The proper fix

The real fix belongs in the kernel: the CS35L56 `Speaker`/`user_volume` control
for SSID `0x10431044` should be added as a **`vmaster` follower** in
`sound/pci/hda/patch_realtek.c` (or the equivalent in the CS35L56 HDA side-codec
driver), so one slider moves both paths natively. The firmware already exposes
`user_volume` (range −400…+48 in 0.25 dB units = −100…+12 dB) for exactly this.

This daemon approximates that from userspace. The loudness-contour preference
(`SLOPE > 1`) is a separate, software-stack concern that even Windows handles
outside the kernel.

Upstream tracking / related: ASUS GA403 CS35L56 speaker support has been moving
through linux-sound; this repo documents the volume-tracking gap that remained.

## Credits

Diagnosed and built on a GA403UM running Ubuntu (kernel 7.0, PipeWire 1.6,
WirePlumber 0.5). PRs for other GA403 variants welcome.

## License

MIT — see [LICENSE](LICENSE).
