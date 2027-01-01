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

   M5 has changed this since: see its numbers below.
2. **The server refuses a normal archive transfer.** One 22-minute side at 96 kHz and 24 bit is 760 MB, and the default limit is 500 MB. IASA recommends at least 24 bit and gives 96 kHz as its higher guide value [1]. M5 has raised the limit to 800 MB.
3. **All evidence is synthetic.** Fixtures and most tests use generated music and damage. Nothing shows how often real grooves, voices or drums are misjudged. The code itself says that about a third of the drum hits it once took for clicks still are.
4. **Upsampled recordings confuse click detection.** When `damaged.wav` is resampled to 96 kHz, 60 clicks per minute are still reported after the repair, against 0 at 44.1 kHz. With faint noise added above the old band it is 48 to 78, and only 87 to 103 of 120 clicks are repaired. Damage made at 96 kHz is repaired completely, so this concerns files with an empty top band, not the sample rate. M6 has found the cause and removed most of the trouble.
5. **Archive work has gaps.** Tags in the original are lost. The command takes one file at a time. The noise sample can only be chosen in the command, not on the page or in the terminal program. M7 has closed these.
6. **It reaches few machines.** Releases are for Linux x86-64 only. CI builds the wasm module but never runs it. M8 has changed both.
7. **`moroi-jobs` has no tests of its own.** Its 967 lines are covered only through the server and terminal tests.

## What comes next

One milestone at a time, each ending with test results and numbers before and after. The order puts first what blocks ordinary use and what later work is measured by.

### M5: Full sides, fast and within memory

Done in 0.16.0, on the same machine. The outputs did not change: 95 files from the short fixtures (reports as text and JSON, restorations with every preset and option, tracks, 96 kHz, mono) and the restorations below are the same byte for byte as before.

| Recording, with `moroi restore` | Time before | after | Peak memory before | after |
|---|---|---|---|---|
| 20 min, 44.1 kHz, 16 bit, `vinyl` | 163 s | 51 s | 2.5 GB | 0.8 GB |
| 4 min, 44.1 kHz, 16 bit, `shellac --denoise 12` | 99 s | 33 s | 0.5 GB | 0.2 GB |
| 22 min, 96 kHz, 24 bit, `vinyl` | 485 s | 109 s | 6.0 GB | 1.9 GB |
| `analyze` of the 20 minutes | 52 s | 18 s | 2.1 GB | 0.6 GB |

These are one run each on four cores, with all of them in use after and one before. On one core, `blood bench moroi` measured the library alone, on 10 seconds of a worn stereo recording, as the median of 15 runs on a machine where the same benchmark came out up to 40 percent apart between runs:

| Benchmark | Before | After |
|---|---|---|
| `clicks_44k`, `clicks_96k` | 181 ms, 840 ms | 126 ms, 464 ms |
| `grade_44k`, `grade_96k` | 590 ms, 1920 ms | 472 ms, 1044 ms |
| `denoise_44k`, `denoise_96k` | 81 ms, 176 ms | 77 ms, 168 ms |
| `restore_vinyl_44k`, `restore_vinyl_96k` | 584 ms, 2000 ms | 469 ms, 1304 ms |
| `restore_shellac_denoise_44k`, `restore_shellac_denoise_96k` | 1430 ms, 5061 ms | 991 ms, 3229 ms |

What was done:

- **Benchmarks** for grading, the search for clicks, denoising and whole restorations at 44.1 and 96 kHz, in `moroi/bench_tests.blood`.
- **The parallelism is in the callers.** The library stays pure and builds for wasm32. It offers a grading (`Grading`) and a restoration (`Chain`) as steps of jobs that only read the recording and don't depend on each other. `restore` and `analyze` run them in turn, and the command and the workers of the server and the terminal program run them on all processors. For this the search for clicks works in stretches of a channel, with margins that are checked, and the repair in groups of clicks that are far apart. Tests compare both with the plain versions, which are kept in `moroi/reference_tests.blood`.
- **Sums side by side.** The autocorrelation and the predictions of the search add four products at a time, in the order they were added before.
- **The first search is shared** between the first grade and the repair where the repair starts on the very same samples, which is not so after rebuilt peaks or an undone curve. One run each showed no clear gain: the 22-minute side took 109 s with and without it, and 2 minutes of it 10.1 s against 10.4 s. Why a search with two thresholds costs nearly what two searches cost was not looked into. The grade after the repair can't share: it looks at other samples.
- **Copies of whole recordings are gone** from grading and from a plain restoration, which now works where the recording is. Rumble, hum and hiss are removed in place and in blocks.
- **The server takes 800 MB by default**, up from 500. A worker job on the 760 MB side took 107 s and 2.9 GB for WAV, and 111 s and 3.2 GB for FLAC. Before, a job on 500 MB took 313 s and 4.6 GB, so for sound of 24 bits the new limit asks for less memory than the old one did. 799 MB of 16-bit sound takes more, since it grows more when decoded: 5.2 GB for FLAC, and 6.9 GB with `full` volume.

What is left:

- Reading and writing a file go through `pkg/audio`, which takes a file as a whole: the bytes and the samples together are three and a half times the sound as it is worked on, and that is the 1.9 GB. Less needs readers and writers that work in blocks.
- A worker keeps the original for “Removed” while it restores a copy, which is why it needs more than the command.
- Dense crackle throughout a long side can't be split into groups, and is then repaired with a whole channel at a time. Mono, a reference tone, a change of speed and more volume still copy the recording.
- Hum, rumble and hiss are removed from one channel after the other.

### M6: Evidence from real noise

Done in 0.16.0, except for the listening test.

- **One command counts found, missed and false clicks**: `tools/check_clicks.py`. The README has the rates on real noise from 78s. CI runs it on synthetic music and noise, and fails if they get worse, because the real noise states no licence and so can't be handed on [2].
- **Synthetic noise had flattered the detector.** With it, `vinyl` found 71 to 86 percent of the clicks. With real noise from 78s it was 44 to 59 percent.
- **Upsampled files are nearly fixed.** With an empty top band, the model of the music predicted almost perfectly, and a click spoiled it. The model now assumes a noise floor of -60 dB instead of -90. In a 16-bit copy of `damaged.wav` at 96 kHz, 60 of 60 clicks are found instead of 26. After the repair 12 a minute are still reported, against 51 before and none at 44.1 kHz.
- **The rule for drum hits now covers weak impulses too.** The code had assumed that repairing those hardly matters. On discs that were not used for tuning, with `shellac` and synthetic drums, the treble came out 2.9 dB (30 dB of music over hiss) and 1.7 dB (15 dB) closer to the clean music than before. Other music changed by 0.03 dB at most.
- **The thresholds stay.** `vinyl` at 5 instead of 6 gained 0.1 to 0.2 dB on most music and lost 0.5 to 4.3 dB on drums. `shellac` at 4 instead of 3.5 had between a seventh and a half of the false clicks, but came out further from the clean music everywhere but on drums.

The distances to the clean music come from a script that is not in the repository.

What is left:

- `shellac` still harms drums when there is little noise: 3.4 dB further from the clean music than without repair. A stricter rule helped, but cost 0.1 to 0.2 dB on recorded piano and strings, which is not worth it on the evidence of synthetic drums. It needs recorded ones.
- Recorded voices, and noise from vinyl.
- **Transfers without much treble.** 21 sides of a 78 rpm set from the 1940s, transferred without repair and published under CC BY 4.0 [4], hold next to nothing above 8 kHz. `analyze` finds no click and no hiss on any of them, although impulses stand out from the noise of the groove before the music. They are soft pulses that ring at about 1.5 kHz for a millisecond, not sharp clicks. A search that let the forward error come up to a millisecond before the backward one was tried on 36 clean pieces with this groove noise added: at 3 false finds a minute it found 27 % of the pulses that stand out from the music, so it was not built in. `--denoise` works on them.
- **No listening test was run.** It needs people and recordings. The tool for it is there since 1.1.0: `tools/listening.py` makes a blind test from recordings and evaluates the answers. It compares pairs, because MUSHRA (ITU-R BS.1534) needs a clean original. Until someone has run it, nothing here says that a result *sounds* better.

### M7: Archive work

Done in 0.16.0. `tools/check_folder.py` has a FLAC, an MP3, an M4A, a WAV and a broken file restored by one command, and ffmpeg finds the tags, the covers and the track numbers in the results. CI runs it.

- Tags and cover art are kept, and tracks are numbered, through all sides of a record in a folder.
- `moroi restore FOLDER FOLDER` writes one report and goes on after a broken file. Run again, it goes on where it stopped.
- Settings can be tried on 30 seconds first, in the command, on the page and in the terminal program.
- The noise sample can be chosen on the outline, on the page and in the terminal program.
- The settings, the version and a fingerprint of the recording are written next to the result, and `--like` repeats a restoration from them.

What is left:

- Tags and covers of files that only ffmpeg reads are kept since 1.1.0; only the first picture, though. The `bext` chunk of broadcast WAV files is kept since 0.17.0. `tools/check_folder.py` has ffmpeg write one, and read it from the results. Since 1.0.0, marks (`cue`), `iXML` and `axml` are kept as well, in WAV and FLAC. Chunks of other kinds are lost, such as `smpl` and the Audio Definition Model.
- Live records and medleys have no silences to split at. Since 1.1.0, times can be written before the titles, or taken from Audacity, and what was found can be corrected. Nothing finds such places by itself.
- Titles of tracks are typed in, on the page or into a text file. Looking them up in a database of records would need the network.

### M8: More machines

Done in 0.16.0, the first release with three archives.

- **Linux arm64 and macOS arm64** build, test and pack their own programs in CI, next to Linux x86-64. `tools/check_archive.sh` then unpacks each archive on its system, and restores and grades a fixture with it. A release gets its files only if all three pass. Since 1.2.0, Linux doesn't wait for macOS, because GitHub doesn't always have a Mac free.
- **CI runs the wasm module** on both kinds of Linux. For two fixtures the reports are exactly those of the command. With each preset the samples differ by 1.9e-7 at most, which is the rounding to 24 bits.
- **A page that restores in the browser: not now.** It would work, and recordings would never leave the computer. One run each of `vinyl` in Node, on one thread of a 4-core machine, without reading or writing a file:

  | Stereo recording | Time | Memory of the module |
  |---|---|---|
  | 4 min, 44.1 kHz | 13 s | 0.3 GiB |
  | 22 min, 44.1 kHz | 62 s | 1.5 GiB |
  | 22 min, 96 kHz | 178 s | 3.3 GiB |

  A wasm32 module can have 4 GiB at most, so the side that archives make barely fits, without hiss reduction, a change of speed or anything else that needs more. The page would also need its own reading, saving and settings beside those of the server. `moroi-tui` already keeps recordings on the computer. It is worth another look if people ask for it who can't install a program.

What is left:

- The programs for macOS are not signed by a registered developer, so macOS stops them at first if a browser downloaded them.
- Intel Macs and Windows: Blood has no compiler for Intel Macs, and Windows was not tried.
- On the Mac, the decoders are not compared on files from fdk-aac, because Homebrew has dropped its encoder.

### M9: 1.0

Done in 0.16.0. The interfaces then went one release, 0.17.0, without a breaking change, and 1.0.0 followed.

- **What stays stable** is in [STABLE.md](STABLE.md). No option, field or name had to change for it. `tools/check_stable.py` compares them with a list in CI, so nothing goes unnoticed.
- **`moroi-jobs` has tests of its own**: a disk that is full during the upload, the work and the report of a failure, a power cut that loses unsaved data in 40 different ways, a worker that dies, a stop, and one crash after the other.
- **The server was reviewed**, and `tools/check_server.py` attacks it in CI. The review and the tests found these, all repaired:

  | Problem | Now |
  |---|---|
  | A server that was killed left its worker running, and the next one started a second on the same job | It ends the old one first |
  | After a power cut, a job could be in the queue with a part of its recording missing | The recording is on the disk before the job is in the queue |
  | With no room left for its state, a job started again and again, or never ended | It gives its room back and fails with the reason |
  | A job that brought the machine down did so again after each start | It is given up after three times |
  | Other accounts on the machine could see the addresses of jobs, which are the only key to them | Neither the data folder nor the list of processes shows them |
  | An order could hold megabytes of text, and a misspelt setting was ignored | Both are refused |

What is left:

- 1.0.0 promises the interfaces, not the sound: the listening test of M6 is still to be done.
- The review was done by the author of the code. Neither it nor Blood's HTTP package has had an independent audit, so the advice to run the server behind a proxy stays.
- The process that restores a recording can still do whatever the server's account can. The README has a systemd unit that takes most of that away.

## Not planned

- **Neural denoising.** In a blind listening test, a two-stage U-Net did significantly better than its baselines on real gramophone recordings [2], so this is the strongest objection to the present approach. But it needs a trained model and a runtime for it, which fits badly with a small pure library, and its changes are harder to explain. Look at it again when M6 can show how large the gap is.
- **TLS in the server.** Blood's is young and unaudited, and a proxy does this well.
- **More decoders.** ffmpeg covers the rest.

## References

1. IASA TC-04, [Key digital principles](https://iasa-web.org/node/441).
2. E. Moliner, V. Välimäki, [A two-stage U-Net for high-fidelity denoising of historical recordings](https://arxiv.org/abs/2202.08702), 2022.
3. [Performance evaluation of perceptible impulsive noise detection methods based on auditory models](https://doaj.org/article/7c4bf26d030c4513b134538c9b1a2035), EURASIP Journal on Audio, Speech, and Music Processing, 2025. Read as an abstract only.
4. K. Kubota, [Documentation of the 78 rpm recording of Bruckner's Symphony No. 8](https://zenodo.org/records/18728211), 2026.

The algorithms in use follow Godsill & Rayner, *Digital Audio Restoration* (Springer, 1998).
