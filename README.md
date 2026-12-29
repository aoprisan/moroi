# moroi

Audio restoration for vinyl, shellac and tape transfers, written in [Blood](https://blood-lang.org).

| Package | What it is |
|---|---|
| `moroi` | The library: pure functions over samples. No I/O; also builds for `wasm32-unknown-unknown`. |
| `moroi-cli` | The `moroi` command. Reads mono or stereo WAV and FLAC. |

So far `moroi` can grade a recording. Repairs come next.

```console
$ blood build moroi_cli.main -o build/moroi
$ python3 tools/make_fixture.py build/fixture    # clean.wav, damaged.wav and the expected values
$ build/moroi analyze build/fixture/damaged.wav
$ build/moroi analyze --json build/fixture/damaged.wav
```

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

The algorithms follow Godsill & Rayner, *Digital Audio Restoration* (Springer, 1998).
