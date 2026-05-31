#!/usr/bin/env python3
"""Acoustic calibration for the CS35L56 woofer contour on ASUS GA403UM.

The volume slider only attenuates the ALC285 analog tweeters; the CS35L56
woofers (AMP1/AMP2 = firmware user_volume) are not touched by it. To keep the
tweeter/woofer balance constant at every volume we must drive the woofers along
the *same acoustic taper* the tweeters follow as the slider moves.

That taper is not 20*log10(v): it's GNOME's cubic mapping times the analog
amp's real curve. So we measure it. For each slider position we mute the
woofers, play pink noise, record the laptop mic, and read the treble-band
(2-6 kHz, tweeter-dominated) level. The woofer curve is simply that measured
taper, anchored so the woofer sits at WOOFER_TOP_DB at full volume.

Mic coloration cancels: we only ever compare the treble band against itself
across volume levels, so the mic's fixed frequency response drops out. The
absolute bass amount is one knob (WOOFER_TOP_DB / the daemon's OFFSET_DB).

Output: ~/.config/asus-woofer-contour.lut  (sink_volume  woofer_dB), which the
daemon interpolates. Run in a quiet room; it plays ~1 min of test noise.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

CARD = "2"
SINK = "@DEFAULT_AUDIO_SINK@"
SRC = "@DEFAULT_AUDIO_SOURCE@"
LUT_PATH = Path.home() / ".config" / "asus-woofer-contour.lut"

SR = 48000
NOISE_DBFS = -10.0          # pink-noise digital level (peak), keeps 100% sane
PLAY_SECS = 3.5
MEAS_WINDOW = 2.2           # analysed seconds, taken from the steady middle
BASS_BAND = (80.0, 250.0)   # woofer-dominated (logged, not used for shape)
TREB_BAND = (2000.0, 6000.0)  # tweeter-dominated (drives the taper)

# Slider levels to sample (sink volume). Top capped <1.0 so we never blast
# full-scale noise at 100%; the daemon clamps above the top sample.
LEVELS = [0.90, 0.78, 0.66, 0.54, 0.43, 0.33, 0.24, 0.16, 0.10, 0.06]
WOOFER_TOP_DB = 6.0         # woofer dB at the top sampled level
MIN_SNR_DB = 6.0            # treble must clear the noise floor by this much


def sh(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, text=True, capture_output=True)


def amix(ctrl: str, val: str) -> None:
    sh("amixer", "-c", CARD, "sset", ctrl, val, check=False)


def set_woofer_step(step: int) -> None:
    amix("AMP1 Speaker", str(step))
    amix("AMP2 Speaker", str(step))


def gen_pink(seconds: float) -> np.ndarray:
    """Pink noise, normalised to NOISE_DBFS peak, shape (N, 2)."""
    n = int(seconds * SR)
    rng = np.random.default_rng(1234)
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = f[1]
    spec /= np.sqrt(f)                      # -3 dB/oct -> pink
    pink = np.fft.irfft(spec, n)
    pink /= np.max(np.abs(pink)) + 1e-12
    pink *= 10 ** (NOISE_DBFS / 20)
    stereo = np.column_stack([pink, pink])
    return (stereo * 32767).astype("<i2")


def write_wav(path: str, data: np.ndarray) -> None:
    ch = 1 if data.ndim == 1 else data.shape[1]
    with wave.open(path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


def read_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        n = w.getnframes()
        raw = w.readframes(n)
        ch = w.getnchannels()
    a = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a


def band_db(sig: np.ndarray, lo: float, hi: float) -> float:
    win = np.hanning(len(sig))
    spec = np.abs(np.fft.rfft(sig * win)) ** 2
    freqs = np.fft.rfftfreq(len(sig), 1 / SR)
    sel = (freqs >= lo) & (freqs < hi)
    power = spec[sel].sum() + 1e-20
    return 10 * np.log10(power)


def play_and_record(noise_wav: str, dur: float) -> np.ndarray:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        rec = tf.name
    rec_secs = int(np.ceil(0.4 + dur + 0.4))
    rp = subprocess.Popen(
        ["arecord", "-D", "default", "-q", "-f", "S16_LE", "-r", str(SR),
         "-c", "1", "-d", str(rec_secs), rec],
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.4)
    pp = subprocess.Popen(["aplay", "-D", "default", "-q", noise_wav],
                          stderr=subprocess.DEVNULL)
    pp.wait()
    rp.wait()
    a = read_wav(rec)
    os.unlink(rec)
    start = int(0.9 * SR)
    return a[start:start + int(MEAS_WINDOW * SR)]


def main() -> int:
    print("== CS35L56 woofer calibration (GA403UM) ==")
    print("Stopping daemon, preparing mixer...")
    sh("systemctl", "--user", "stop", "asus-woofer-contour.service", check=False)
    amix("PCM", "100%")
    amix("Master", "100%")
    sh("wpctl", "set-mute", SRC, "0", check=False)
    sh("wpctl", "set-volume", SRC, "1.0", check=False)

    # Confirm the slider drives hardware Master (tweeter-only); if it doesn't,
    # PipeWire is doing software volume and this whole model is wrong.
    sh("wpctl", "set-volume", SINK, "0.5", check=False)
    time.sleep(0.3)
    m = sh("amixer", "-c", CARD, "sget", "Master", check=False).stdout
    pct = next((p for p in m.split() if p.startswith("[") and p.endswith("%]")), "?")
    print(f"  slider 50% -> hardware Master {pct}  (should be ~50%, not 100%)")

    noise = gen_pink(PLAY_SECS)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        noise_wav = tf.name
    write_wav(noise_wav, noise)

    print("Measuring noise floor (speakers muted)...")
    sh("wpctl", "set-mute", SINK, "1", check=False)
    floor = play_and_record(noise_wav, PLAY_SECS)
    floor_treb = band_db(floor, *TREB_BAND)
    sh("wpctl", "set-mute", SINK, "0", check=False)
    print(f"  treble floor: {floor_treb:6.1f} dB")

    set_woofer_step(0)  # woofers muted for the whole tweeter sweep
    print("\nSweeping slider levels (woofers muted, measuring tweeters):")
    print(f"  {'slider':>7} {'treble dB':>10} {'bass dB':>9} {'SNR':>7}")
    taper: list[tuple[float, float, bool]] = []
    for v in LEVELS:
        sh("wpctl", "set-volume", SINK, f"{v:.3f}", check=False)
        time.sleep(0.25)
        dur = PLAY_SECS + (2.0 if v < 0.2 else 0.0)  # longer dwell when quiet
        if dur != PLAY_SECS:
            write_wav(noise_wav, gen_pink(dur))
        seg = play_and_record(noise_wav, dur)
        if dur != PLAY_SECS:
            write_wav(noise_wav, gen_pink(PLAY_SECS))
        t = band_db(seg, *TREB_BAND)
        b = band_db(seg, *BASS_BAND)
        snr = t - floor_treb
        ok = snr >= MIN_SNR_DB
        flag = "" if ok else "  LOW"
        print(f"  {v*100:6.0f}% {t:10.1f} {b:9.1f} {snr:6.1f}{flag}")
        taper.append((v, t, ok))

    os.unlink(noise_wav)

    # Build woofer curve = measured tweeter taper, anchored at the top sample.
    # Drop unreliable (low-SNR) points; if the very low end is unreliable,
    # extrapolate it from the slope of the reliable region so the daemon still
    # has a sane value down there.
    good = [(v, t) for (v, t, ok) in taper if ok]
    if len(good) < 2:
        print("\nERROR: too few reliable points (room too noisy / mic too quiet).")
        return 1
    top_v, top_t = max(good, key=lambda p: p[0])
    curve = {}
    for v, t, ok in taper:
        if ok:
            curve[v] = WOOFER_TOP_DB + (t - top_t)
    # extrapolate any low-SNR points using the two lowest reliable points
    gv = sorted(curve)
    lo1, lo2 = gv[0], gv[1]
    slope = (curve[lo2] - curve[lo1]) / (np.log10(lo2) - np.log10(lo1))
    for v, t, ok in taper:
        if not ok:
            curve[v] = curve[lo1] + slope * (np.log10(v) - np.log10(lo1))
    # enforce monotonic: woofer must not rise as volume falls
    out = []
    prev = None
    for v in sorted(curve, reverse=True):     # high -> low volume
        db = curve[v]
        if prev is not None:
            db = min(db, prev)
        db = float(np.clip(db, -60.0, 12.0))
        out.append((v, db))
        prev = db
    out.sort()                                # ascending v for the daemon

    LUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LUT_PATH.open("w") as f:
        f.write("# sink_volume  woofer_dB  (measured tweeter taper; GA403UM)\n")
        for v, db in out:
            f.write(f"{v:.3f} {db:.2f}\n")

    print(f"\nWrote {LUT_PATH}")
    print(f"  {'slider':>7} {'woofer dB':>10}")
    for v, db in sorted(out, reverse=True):
        print(f"  {v*100:6.0f}% {db:10.1f}")

    set_woofer_step(400)
    sh("wpctl", "set-volume", SINK, "0.5", check=False)
    sh("systemctl", "--user", "start", "asus-woofer-contour.service", check=False)
    print("\nDaemon restarted with measured curve. Tune overall bass with"
          " OFFSET_DB in the daemon if needed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
