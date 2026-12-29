# moroi

Audio restoration for vinyl, shellac and tape transfers, written in [Blood](https://blood-lang.org).

| Package | What it is |
|---|---|
| `moroi` | The library: pure functions over samples. No I/O; also builds for `wasm32-unknown-unknown`. |
| `moroi-cli` | The `moroi` command. Reads and writes mono or stereo WAV and FLAC. |

`moroi` can grade a recording and repair clicks, crackle, hum, DC offset, rumble, hiss, and wow and flutter.

```console
$ blood build moroi_cli.main -o build/moroi
$ python3 tools/make_fixture.py build/fixture    # clean and damaged WAV files and the expected values
$ build/moroi analyze build/fixture/damaged.wav
$ build/moroi analyze --json build/fixture/damaged.wav
$ build/moroi restore build/fixture/damaged.wav build/restored.flac --preset vinyl
$ build/moroi restore build/fixture/worn.wav build/worn.flac --preset shellac \
    --denoise 12 --noise-sample 0.1-0.9 --reference 15000
$ build/moroi curves                             # playback curves for --curve
```

## What `restore` does

In this order:

1. `--undo-riaa` takes off an RIAA curve that a phono preamplifier should not have applied.
2. **Declick** replaces each detected impulse by least-squares autoregressive interpolation. The
   damaged samples keep a say in proportion to how weak the click is. On the test signals this beats
   `audio.declick`, so `moroi` uses its own; the comparison is in `moroi/restore_tests.blood`.
3. **Decrackle** (`shellac` preset) does the same for dense, weak impulses, in two rounds.
4. **Dehum** measures the hum's real frequency and notches each harmonic it finds, 1 Hz wide.
5. **Rumble and DC** go through a zero-phase high-pass at 20 Hz.
6. `--denoise DB` turns steady hiss down by up to that much, with a Wiener gain. Point `--noise-sample
   FROM-TO` at a stretch without music if there is one: an estimate from the music itself runs high, and
   on a recording with hardly any hiss it does more harm than good.
7. `--reference HZ` evens out wow and flutter by following a tone that was steady when the recording was
   made, such as a pilot tone or hum picked up by the original recorder. Hum from the playback machine
   does not work. If the tone is missing, too weak or buried in music, the speed is left alone. A high
   pilot tone works far better than 50 Hz hum, which can only follow slow wow.
8. `--curve NAME` applies a playback curve. Leave it out if the transfer already has one.

| Preset | Repairs impulses from |
|---|---|
| `vinyl` | 6 deviations |
| `shellac` | 6 deviations, then crackle from 3.5 |
| `tape` | 8 deviations |

Denoising and speed correction are off in every preset. The level is lowered only when a repair would raise the
true peak by more than 0.1 dB. Output is 24 bit with dither, readable only by you, and `restore` refuses
to write over its input.

RIAA is within 0.2 dB of the published table from 20 Hz to 20 kHz at 44.1, 48 and 96 kHz. The 78 rpm
table follows IASA TC-04, section 5.2.6; treat its curves as starting points, because labels were not
consistent.

## What the report means

| Field | Meaning |
|---|---|
| `clicks_per_minute` | Impulses at least 8 robust deviations above what an autoregressive model predicts from both sides. One that hits both channels counts once. |
| `crackle_density` | Weaker impulses (4.5 to 8 deviations) per second. |
| `noise_floor_db` | Steady broadband noise from 200 Hz up, in dBFS RMS. An upper bound when the music never pauses. |
| `hum_hz`, `hum_level_db` | Mains hum at 50 or 60 Hz, and the RMS level of its harmonics. Needs 2 seconds of audio. |
| `lufs`, `true_peak_db` | BS.1770-4 integrated loudness and 4x oversampled peak. Mono counts as one channel. |
| `dc_offset` | Mean sample value of the worse channel. |
| `clipped_samples` | Samples at 16-bit full scale or beyond. |
| `channel_balance_db` | Left level minus right level. |

Levels bottom out at -120. `moroi.analyze` also returns the position and length of every impulse.

## Development

Blood 0.0.25 is pinned in `workspace.blood`.

```sh
blood check --all-errors && blood test && blood lint
blood build moroi_cli.main -o build/moroi
blood build moroi --target wasm32-unknown-unknown --emit cdylib -o build/moroi.wasm
```

The algorithms follow Godsill & Rayner, *Digital Audio Restoration* (Springer, 1998). Denoising also uses
Ephraim & Malah (1984) and Plapous et al. (2006).
