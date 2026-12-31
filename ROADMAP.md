# Roadmap

Assessed on 31 December 2026 at version 0.15.0 (`cada042`). Numbers marked *measured* come from one run each on a 4-core Linux x86-64 cloud machine, and are for comparing with each other, not promises.

## Where the project stands

The first plan is complete: grading, repairs, denoising and speed correction, and the server. Splitting into tracks, declipping, dropouts, mono, volume, MP3 and M4A input, and the terminal program came on top.

| Check | Result |
|---|---|
| `blood check --all-errors`, `blood lint` | clean |
| `blood test` | 160 passed, 0 failed, 81 s |
| Builds: command, server, terminal program, wasm32 | all succeed |
| CI and release of 0.15.0 | green, Linux x86-64 archive attached |
| Open issues and pull requests | none |

The browser, terminal, codec and ffmpeg checks were not repeated for this assessment. They passed in CI on the same commit.

### What holds

- **The repairs work on known damage.** Measured against the clean original of each fixture, as signal-to-noise ratio of the left channel:

  | Fixture | Damaged | Restored |
  |---|---|---|
  | `damaged.wav`, `vinyl` | 16.0 dB | 27.2 dB |
  | the same with `--denoise 12` | 16.0 dB | 31.0 dB |
  | `worn.wav`, `shellac`, denoise, noise sample, reference | 0.1 dB | 26.8 dB |

  In both, all or nearly all clicks go. Fixtures generated at 96 kHz give the same picture (26.8 and 27.0 dB).
- **Clean music stays.** Neither `vinyl` nor `shellac` repairs a single impulse in `clean.wav`.
- **The structure is sound.** The library has no capabilities, each job has a process of its own, uploads continue after a restart, and limits are checked before work starts.

### What does not hold yet

1. **Long recordings are slow and need a lot of memory.** All of it runs on one core. Measured with `moroi restore`:

   | Recording | Time | Peak memory |
   |---|---|---|
   | 20 min, 44.1 kHz, 16 bit, `vinyl` | 158 s | 2.5 GB |
   | 4 min, 44.1 kHz, 16 bit, `shellac --denoise 12` | 105 s | 0.5 GB |
   | 22 min, 96 kHz, 24 bit, `vinyl` | 506 s | 6.0 GB |

   `analyze` alone takes 50 s for the 20 minutes, and `restore` grades twice. So about two thirds of a `vinyl` run is grading, not repair. There are no benchmarks in the repository to catch a change.
2. **The server refuses a normal archive transfer.** One 22-minute side at 96 kHz and 24 bit is 760 MB, and the default limit is 500 MB. IASA recommends at least 24 bit and gives 96 kHz as its higher guide value [1].
3. **All evidence is synthetic.** Fixtures and most tests use generated music and damage. Nothing shows how often real grooves, voices or drums are misjudged. The code itself says that about a third of the drum hits it once took for clicks still are.
4. **Upsampled recordings confuse click detection.** When `damaged.wav` is resampled to 96 kHz, 60 clicks per minute are still reported after the repair, against 0 at 44.1 kHz. With faint noise added above the old band it is 48 to 78, and only 87 to 103 of 120 clicks are repaired. Damage made at 96 kHz is repaired completely, so this concerns files with an empty top band, not the sample rate. The cause is not known yet.
5. **Archive work has gaps.** Tags in the original are lost. The command takes one file at a time. The noise sample can only be chosen in the command, not on the page or in the terminal program.
6. **It reaches few machines.** Releases are for Linux x86-64 only. CI builds the wasm module but never runs it.
7. **`moroi-jobs` has no tests of its own.** Its 967 lines are covered only through the server and terminal tests.

## What comes next

One milestone at a time, each ending with test results and numbers before and after. The order puts first what blocks ordinary use and what later work is measured by.

### M5: Full sides, fast and within memory

- Add `blood bench` cases for grading, click repair, denoising and one whole restoration, at 44.1 and 96 kHz.
- Avoid grading what is already known: share the click search between the first grade and the repair where the thresholds allow.
- Work on both channels at once. The library must stay pure and build for wasm32, where tasks run in turn, so first decide whether the parallelism belongs in `moroi` or in its callers.
- Remove copies of whole recordings, such as the clone before each call into the library, then process long stages in blocks.
- Set the server's default limits so that a 96 kHz, 24 bit side fits, once memory allows it.

**Done when** the 22-minute side takes under 3 minutes and 2 GB on the same machine, every output is unchanged or its difference explained, and the server accepts that side by default. The two targets are goals, not estimates: the profile may show that they need revising.

### M6: Evidence from real noise

- Mix real surface noise into clean music, so that the truth is known and the damage is real. A candidate is the noise that Moliner and Välimäki took from 78 rpm recordings: 139 minutes from 1386 discs [2]. **Check its licence first.** It must not go into the repository unless that allows it.
- Report found, missed and false clicks for each preset and kind of music, not only signal-to-noise ratio. Published comparisons of click detectors use hit and false alarm rates against what listeners marked [3].
- Find the cause of the trouble with upsampled files and fix it, with a test.
- Then tune thresholds and the rule for drum hits, each change with its numbers.
- Before claiming that something *sounds* better, run a small blind listening test. MUSHRA (ITU-R BS.1534) is the usual method.

**Done when** one command prints that table, CI fails if it gets worse, and the README states the rates.

### M7: Archive work

- Keep tags and cover art, and number the tracks when splitting.
- Restore a folder in one command, with one report, going on after a broken file.
- Try settings on 30 seconds before the whole side.
- Choose the noise sample on the outline, on the page and in the terminal program.
- Write the settings and the version next to the result, so that a restoration can be repeated.

**Done when** a folder of tagged sides comes out restored, split and tagged without another tool.

### M8: More machines

- Release for Linux arm64 and macOS arm64, built on machines of those kinds. Blood supports both targets, but linking them on Linux x86-64 failed here for lack of their system libraries.
- Run the wasm module in CI: grade and restore a fixture, and compare with the native result.
- Then decide whether a page that restores in the browser is worth it. Recordings would never leave the computer, but memory, and one thread, make M5 a condition.

**Done when** each archive has passed the fixture check on its own system.

### M9: 1.0

- Settle the command's options, the JSON interface and the library's public names, and say what will stay stable.
- Give `moroi-jobs` tests of its own, above all for a full disk, a killed worker and a restart.
- Review the server's security. Until then, keep the advice to run it behind a proxy.

**Done when** the documented interfaces have gone one release without a breaking change.

## Not planned

- **Neural denoising.** In a blind listening test, a two-stage U-Net did significantly better than its baselines on real gramophone recordings [2], so this is the strongest objection to the present approach. But it needs a trained model and a runtime for it, which fits badly with a small pure library, and its changes are harder to explain. Look at it again when M6 can show how large the gap is.
- **TLS in the server.** Blood's is young and unaudited, and a proxy does this well.
- **More decoders.** ffmpeg covers the rest.

## References

1. IASA TC-04, [Key digital principles](https://iasa-web.org/node/441).
2. E. Moliner, V. Välimäki, [A two-stage U-Net for high-fidelity denoising of historical recordings](https://arxiv.org/abs/2202.08702), 2022.
3. [Performance evaluation of perceptible impulsive noise detection methods based on auditory models](https://doaj.org/article/7c4bf26d030c4513b134538c9b1a2035), EURASIP Journal on Audio, Speech, and Music Processing, 2025. Read as an abstract only.

The algorithms in use follow Godsill & Rayner, *Digital Audio Restoration* (Springer, 1998).
