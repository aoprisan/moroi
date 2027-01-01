# moroi

Audio restoration for vinyl, shellac and tape transfers, written in [Blood](https://blood-lang.org).

| Package | What it is |
|---|---|
| `moroi` | The library: pure functions over samples. No I/O; also builds for `wasm32-unknown-unknown`. |
| `moroi-codecs` | Decodes MP3, AAC and ALAC, reads M4A files, and reads and writes tags. Pure as well, and knows nothing of `moroi`. |
| `moroi-cli` | What the `moroi` command does. Reads mono or stereo WAV, FLAC, MP3 and M4A, and writes WAV and FLAC, and MP3 with the help of ffmpeg. |
| `moroi-program` | The `moroi` command itself: `main`, around `moroi-cli`. |
| `moroi-server` | A web page that takes a recording, restores it and offers the result. |
| `moroi-tui` | The same as the page, in a terminal. |
| `moroi-jobs` | What the page and the terminal version share: jobs, choices and words. |

`moroi` can grade a recording and repair clicks, crackle, hum, DC offset, rumble, hiss, and wow and flutter. It can also correct a speed that is wrong throughout.

```console
$ blood build moroi_program.main -o build/moroi
$ python3 tools/make_fixture.py build/fixture    # clean and damaged WAV files and the expected values
$ build/moroi analyze build/fixture/damaged.wav
$ build/moroi analyze --json build/fixture/damaged.wav
$ build/moroi restore build/fixture/damaged.wav build/restored.flac --preset vinyl
$ build/moroi restore build/fixture/worn.wav build/worn.flac --preset shellac \
    --denoise 12 --noise-sample 0.1-0.9 --reference 15000
$ build/moroi curves                             # playback curves for --curve
```

`tools/make_voices.py OUTDIR` writes synthetic singing and brass, clean and with crackle. Both have a natural impulse in every period, which click detection must leave alone.

The command, the server and the terminal program share their work among the processors; the library itself runs one job after the other, and they call its jobs side by side. The result is the same on any number. One run of `moroi restore --preset vinyl` on a 22-minute side at 96 kHz and 24 bit, WAV to WAV, took 109 seconds and 1.9 GB of memory on four cores. That is about three and a half times the sound as it is worked on, 46 MB a minute at 96 kHz in stereo: reading and writing a file take that much, and the repairs less. A change of speed, a merge to mono, more volume and dense crackle throughout a side need more.

The [releases](https://github.com/aoprisan/moroi/releases) have the programs ready to run. From 0.16.0 on, there is an archive each for Linux x86-64, Linux arm64 and macOS arm64. The one for macOS can come later than the others, or be missing when GitHub has no Mac free to build it. The programs for macOS are not signed by a registered developer. If macOS refuses to open one that a browser downloaded, and you trust it, run `xattr -d com.apple.quarantine moroi moroi-server moroi-tui` in its folder.

## A folder of record sides

```console
$ moroi restore "To do/Side A.flac" try.flac --part auto --denoise 12      # 30 seconds, to try the settings
$ moroi restore "To do" Done --denoise 12 --tracks auto                    # all of it
```

- **A try first.** `--part auto` restores 30 seconds from the middle, or from the noise sample on if you gave one. `--part 60-90` takes other seconds. Times always count from the start of the recording, also those of the noise sample, which must lie in the part. On the page and in `moroi-tui`, choose “Try 30 seconds first”; then one button, or the key A, restores all of it.
- **Only the music.** `--trim` leaves out what comes before the first note and after the last: the needle that lands, the groove that runs out, a recorder left running. 0.3 seconds before the music and a second after it stay. It is cut after the repair, because the groove before the music shows the noise best. Marks, the time at which a broadcast recording begins, and the times before titles move along. A fade is cut a second after it has sunk into the noise, and a single short note before a long pause is taken for the needle, so listen to both ends. On the page and in `moroi-tui`, choose “Only the music”; a script sends `trim`.
- **A folder.** Each recording in it becomes a file of the same name in the other folder: FLAC, unless `--format` says `wav` or `mp3`. Each is restored by a process of its own, so a broken file fails alone. `moroi-report.json` has the measurements before and after, the tracks and what went wrong for each. The command ends with an error if any file failed. With `--subfolders`, the folders within it are restored too, each into one of the same name, but not links to folders and hidden ones. The other folder can lie in the first, and is then left out.
- **Run it again** to go on where it stopped. What is there with the same settings, from the same recording and by the same version is kept, and nothing else is ever replaced.
- **Tracks.** `--tracks auto` saves the tracks as well, as `Side A 01.flac` and so on. They are numbered from 1. In a folder, sides with the same album, artist and disc number in their tags count on in the order of their names; if one of them fails, the tracks after it get no numbers. `--first-track` sets the first number for a single side, also in `split`.
- **Titles of the tracks.** Write them into a text file, one on each line in their order. `--titles FILE` gives them to the tracks, in `restore` and `split`, and looks for as many tracks as there are titles. `--titles auto` takes the file next to the recording that has its name, such as `Side A.txt` for `Side A.flac`. That also works for a folder, where sides without such a file are only split if `--tracks` is given. If there are more or fewer tracks than titles, the tracks keep their numbers and the command says so, because nobody knows which title is whose. The names of the files don't change. On the page, type the titles into the field below “Tracks”; a script sends them as `titles`. In `moroi-tui`, the last choice for “Tracks” takes them from the file next to the recording.
- **Where tracks begin.** Live records and medleys have no silences to find. Write before each title when it begins in the recording, such as `3:21 Blue in Green` or `1:02:07.5 Flamenco Sketches`, and the tracks are cut there instead. Labels that Audacity has exported work too, with the end of a track where a label has one. The times count for all of the recording as it was, also with `--part` or `--speed`. They must be there for every title, and grow.
- **Correcting a split.** `moroi tracks "Side A.flac" > "Side A.txt"` writes down where the tracks are between the silences, as lines like `0:02.1-3:20.4`, from begin to end. Correct them, put the titles behind them, and give the file to `--titles`. On the page, “Correct where they begin” under the tracks does the same. In `moroi-tui`, “Other settings” reads the text file again.
- **Tags and cover.** Results have the tags and pictures of the original, from WAV, FLAC, MP3, AAC and M4A files, and from the other kinds that ffmpeg reads. Tracks have them too, with their number, and with it after the title of the side unless they got titles. Loudness tags (ReplayGain, R128) are left out, because they no longer hold.
- **Broadcast WAV files.** The description, origin, date, time and coding history in their `bext` chunk are kept, for archives. A WAV result has the chunk again. FLAC and MP3 results have the same as tags with the names that ffmpeg takes for its `-write_bext`, such as `ORIGINATOR_REFERENCE`, and a WAV file made from them by `moroi` gets the chunk back. `moroi` adds a line of its own to the coding history. Parts and tracks get the time at which they begin. A FLAC result has the chunk itself as well, where programs such as TagLib look for it. The unique identifier (UMID) and the loudness are left out, because they belong to the old samples.
- **Marks and XML in WAV files.** Marks and regions (`cue`) with their names, and the `iXML` and `axml` chunks, are kept in WAV and FLAC results; an MP3 has no place for them. Marks move along with parts, tracks and a change of speed, and a track has those that lie in it. In `iXML`, the start time, the bit depth and the coding history are brought up to date, the identity of the old file (`FILE_UID`) goes, and so do sync points when a part is cut or the speed changes. An `axml` chunk with an Audio Definition Model is left out, because it describes channels with the help of another chunk. FLAC files that `flac --keep-foreign-metadata` made are read too. Other chunks are not taken over.
- **How it was made.** Next to each result is `RESULT.moroi.json` with the version of `moroi`, a SHA-256 of the recording, all settings and the measurements. `moroi restore IN OUT --like RESULT.moroi.json` restores with the same settings; only `--tracks`, `--first-track`, `--titles` and `--part` can be given with it. The part of a try and the titles are not taken over. `moroi-tui` saves this file with the result, and the page has “Save the settings”.

## In the terminal

```console
$ blood build moroi_tui.main -o build/moroi-tui
$ build/moroi-tui                                # or with a recording or a folder: build/moroi-tui "Side A.wav"
```

`moroi-tui` does what the page does, without a server: choose a recording and how strongly to repair it, see the outline before and after and what was measured, listen to “Before”, “After” and “Removed”, try other settings, split a side into tracks, and save. The last lines always show the keys, and nearly everything can be clicked. A recording can also be dropped on the window.

- It plays through a program that is already there: `afplay` on a Mac, otherwise PipeWire, PulseAudio, ALSA, FFmpeg, mpv or SoX. The first time, a version of a long side takes a few seconds to start. Over SSH, the sound comes out of the other computer.
- To learn the hiss from a place that has nothing else, move the marker there on the outline and press L. That restores the recording again. On the page, “Learn the hiss from a place” does the same. Each takes the quietest half second around there.
- It never writes over a file. The name it suggests is next to the recording, such as `Side A restored.flac`, with the tracks as `Side A restored 01.flac` and so on.
- Results that are not saved go when it ends, so it asks first. Until then they are in a private folder under `TMPDIR` or `/tmp`, which needs room for about twelve times the recording, or sixty times for an MP3 or M4A.
- It takes files up to 2147 MB.

## MP3 and M4A

`moroi` has decoders of its own for these:

- MP3: MPEG 1, 2 and 2.5, layer III.
- M4A and MP4: AAC-LC, which phones record, and ALAC, Apple's lossless format. In a video, it takes the first track of sound.
- AAC files without a container.

A lossless recording (WAV, FLAC or ALAC) is better if you have the choice: compression smears clicks, so at 128 kbit/s some are missed, and the click count can come out far too high.

- Silence that the encoder says it added at both ends is left out, so the length is that of the original.
- Damaged pieces become silence, and the rest stays in time.
- Bought music with copy protection is refused with a reason.

## Other files

If `ffmpeg` is installed, `moroi` and `moroi-tui` use it for the kinds of files they cannot read themselves: AIFF, CAF, Opus, Ogg, WMA, AC-3, HE-AAC, sound in most videos and others. `moroi` says so when it does. `moroi` does not include or need ffmpeg.

- It reads the first track of sound, and mixes more than two channels down to stereo. A WAV or FLAC with more than two channels is refused.
- Results can be saved as MP3 with 320 kbit/s (160 for mono): name the output `.mp3`, or choose it in `moroi-tui`. This needs an ffmpeg with LAME, as nearly all have. MP3 always loses a little, so keep a FLAC as the master copy.
- Files that `moroi` knows but finds broken, too long or protected do not go to ffmpeg.
- ffmpeg runs as a program of its own, may only open files of a fixed list of kinds (no playlists, which name other files) and no network addresses, and is stopped if it sends nothing for a minute or has used ten minutes of processor time. On Linux it gets at most 2 GB of memory.

The server only does this, and only offers MP3, when started with `--ffmpeg`. It then hands files from strangers to a large program with a history of security holes, so keep ffmpeg up to date, and give the server a container or an account that can reach nothing else.

## Server

```console
$ blood build moroi_server.main -o build/moroi-server
$ build/moroi-server serve build/data            # then open http://127.0.0.1:8080/
```

The page is a [dreyri](https://github.com/aoprisan/dreyri) app: it runs on the server, which sends each change to the browser. You choose the kind of recording and how strongly to repair clicks, crackle and hiss. It uploads a recording in parts of 256 KB, shows progress, then the outline of the recording with the peaks that were removed and the measurements before and after, lets you change between both and what was removed while they play, and offers the result for download. A click in the outline plays from there, the row below it shows how much was removed where, and “Play the next big repair” goes through the places that stand out. “Repeat from here” marks where a stretch begins, and pressed again where it ends. It then plays over and over while you change between the versions, and goes along when you click elsewhere. If you hear music in what was removed, the repair was too strong. Correcting the speed leaves nothing to compare, so there is no such player then. “Try other settings” restores the same recording again without another upload, as a job of its own. If the connection drops or the server restarts, the upload continues where it stopped. `serve --help` lists the limits: upload size, total disk space, number of jobs, time per job, and how long results are kept (24 hours).

- Jobs run one at a time, each in a process of its own, so a file that breaks the restoration cannot take the server down. Jobs are folders in the data folder. After a restart, the queue goes on where it was.
- Each job has an address of its own, `/jobs/…`. The page goes there after the upload, so a reload or a bookmark finds it again.
- Uploads on their way take room on top of `--max-stored`: up to a quarter of it.
- The page plays an MP3 or M4A from its decoded sound, which is kept with the job, so that it is in step with the result. Such a file counts eight times as much against `--max-stored` as other recordings, because its results are so much bigger.
- The size limit, 800 MB unless `--max-upload` says otherwise, also applies to the uncompressed audio in a compressed file. It lets through a 22-minute side at 96 kHz and 24 bit, which is 760 MB. A job on that side needed 3.2 GB of memory here for a FLAC file, and 4.3 GB with `full` volume. Sound of 16 bits grows more when it is decoded: 799 MB of it, 75 minutes at 44.1 kHz, needed 5.2 GB, and 6.9 GB with `full` volume. So give the server nine times its limit in memory, or lower the limit. Jobs that change the speed or merge to mono were not measured.
- A job is only protected by its random 128-bit address, and anyone may upload. Add a password in the proxy if the server is reachable from the internet.

The server speaks plain HTTP and listens on 127.0.0.1 only. Blood's TLS and its HTTP package are young and unaudited, so put a proxy in front that handles HTTPS. For Caddy:

```
moroi.example.org {
    basic_auth {
        listener <output of: caddy hash-password>
    }
    request_body {
        max_size 5MB
    }
    reverse_proxy 127.0.0.1:8080
}
```

Start the server with `--address-header X-Forwarded-For` then, so that one client cannot take all places. Do that only behind a proxy that writes this header itself, as both of these do.

For nginx, inside a `server` block with your certificate:

```
location / {
    auth_basic "moroi";
    auth_basic_user_file /etc/nginx/moroi.htpasswd;
    client_max_body_size 5m;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_buffering off;
    proxy_pass http://127.0.0.1:8080;
}
```

Use HTTP/2 (`listen 443 ssl http2`), because each open page keeps a connection. The query of `/_dreyri/stream` holds the id of an open page, and whoever has it can act as that page. So don't write queries to the access log: [dreyri's guide](https://github.com/aoprisan/dreyri/blob/main/docs/DEPLOY.md) shows how, for both proxies.

Scripts can use the JSON interface described at the top of `moroi-server/web.blood`. It takes uploads in parts of up to 4 MiB. [STABLE.md](STABLE.md) says what will not change in it, in the commands and in the library.

### When something breaks

- **A restoration that crashes** or runs out of memory fails alone, with a note on its page. Its recording is deleted, so that it takes no more room.
- **The server is killed or the machine goes down.** After the start, the job goes on from its beginning. One that was interrupted three times is given up, because it may be what brings the machine down. If a restoration outlived the server, the new one ends it first.
- **The disk is full.** The upload or the job fails with that reason, and what it wrote is deleted. If there is no room even for that note, the queue waits and tries again every five seconds.

### What strangers can do

The parts of the server that take something from outside were read through and attacked for 1.0; `tools/check_server.py` repeats the attacks. The author of the code did this, so it is no independent audit, and Blood's HTTP package and TLS have had none either. So keep the proxy.

- The address of a job is the key to it. It is not shown to other accounts on the machine, neither in the list of processes nor in the data folder, which only the server's account can open. **The access log of the proxy has it, though**, so keep that log private or leave out what comes after `/jobs/` and `/api/jobs/`.
- If you made the data folder yourself and others can list it, the server says so at the start. `chmod 700` closes it.
- Whoever can upload can also fill all places in the queue. Only a password in the proxy keeps strangers from that.
- A recording is only checked for what it is after the upload, in the process that restores it. That process can do whatever the server's account can, so give the server an account that can't do much.

With systemd, `/etc/systemd/system/moroi.service` could be:

```ini
[Service]
ExecStart=/usr/local/bin/moroi-server serve /var/lib/moroi/data --address-header X-Forwarded-For
DynamicUser=yes
StateDirectory=moroi
StateDirectoryMode=0700
Restart=on-failure
# A restoration that takes too much memory ends alone. By default systemd would stop the server with it.
MemoryMax=8G
OOMPolicy=continue
NoNewPrivileges=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
```

## What `restore` does

In this order:

1. `--declip` rebuilds peaks that an overloaded recorder cut off: runs of three or more samples stuck at the
   highest level get the values that fit the music around them, and never less than was recorded. The result
   gets quieter, to make room. It helps most with light overload. Peaks that were cut and then saved as MP3
   or filtered are no longer flat, and stay as they are.
2. `--undo-riaa` takes off an RIAA curve that a phono preamplifier should not have applied.
3. **Declick** replaces each detected impulse by least-squares autoregressive interpolation. The
   damaged samples keep a say in proportion to how weak the click is. On the test signals this beats
   `audio.declick`, so `moroi` uses its own; the comparison is in `moroi/restore_tests.blood`.
   The stick on a drum looks like a click. `moroi` leaves an impulse alone when the music gets louder right there, but
   some hits still get repaired, and sound a little softer. If “Removed” has ticks in time with the music, use
   `--clicks gentle` or `off`.
4. **Decrackle** (`shellac` preset) does the same for dense, weak impulses, in two rounds.
5. **Dropouts** (`tape` preset, stereo only): moments of up to 0.4 seconds where one channel sinks, because dirt or a
   crease lifted the tape off the head. The other channel shows what is missing. The weak one is turned up by as much
   as that explains, more in the treble than in the bass, so it keeps its own music, and its hiss comes up with it.
   A dip in both channels looks like a short pause in the music, so it stays. `--keep-dropouts` leaves them all alone.
6. `--channels mono` makes one channel of two, for 78s, early LPs and mono tapes that were recorded in stereo. Each
   channel has the same music with noise of its own, so the mean loses up to 3 dB of that noise. First the right
   channel is put in step with the left (up to 1 ms, as a tilted tape head needs), made equally loud, and turned over
   if it is upside down. A channel that is more than 12 dB weaker is left out. `--channels left` or `right` takes
   that one alone, which is better when one side of the groove is much more worn. The result has the same in both
   channels. “Removed” then shows what each channel had apart: noise, or music if the recording was stereo after all.
7. **Dehum** measures the hum's real frequency and notches each harmonic it finds, 1 Hz wide.
8. **Rumble and DC** go through a zero-phase high-pass at 20 Hz.
9. `--denoise DB` turns steady hiss down by up to that much, with a Wiener gain. It learns
   the hiss from a moment where the music pauses, a third of a second is enough, and from the quietest tenth of
   each frequency. What is fainter before the needle is down or the tape runs doesn't count; without a pause, the
   groove next to the music does. If the music never pauses, `moroi` says that it guesses. A guess runs high and can take more
   from cymbals and guitars than from the hiss, so listen to what was removed. `--noise-sample FROM-TO` points
   at a stretch without music by hand, and so does the marker on the outline of the page and of `moroi-tui`.
10. `--reference HZ` evens out wow and flutter by following a tone that was steady when the recording was
   made, such as a pilot tone or hum picked up by the original recorder. Hum from the playback machine
   does not work. If the tone is missing, too weak or buried in music, the speed is left alone. A high
   pilot tone works far better than 50 Hz hum, which can only follow slow wow.
11. `--speed` makes all of it faster or slower, and the pitch higher or lower with it, for a machine that ran at the wrong
    speed. It takes a percentage (`--speed -1.5`), or what something is and what it should be: `33:45` for a 45 that was
    recorded at 33, `446:440` for an A that sounds at 446 Hz. It goes from −60 to +150 percent. Hum is looked for before that,
    where the mains put it. In the players, “Before” has the new speed too.
12. `--curve NAME` applies a playback curve. Leave it out if the transfer already has one.
13. `--volume full` raises everything equally until the highest peak is just below the maximum (−1 dBTP).
    `--volume 14` aims for −14 LUFS, about what streaming services play at, and holds back peaks that
    would not fit, by 6 dB at most; it may stay below the target then. Neither makes a recording quieter.
    Hiss and leftover clicks get louder too, so repair those first. Tracks of a side are raised by the same
    amount. The players on the page and in the terminal play all versions equally loud, because louder
    seems better than it is.

| Preset | Repairs impulses from |
|---|---|
| `vinyl` | 6 deviations |
| `shellac` | 6 deviations, then crackle from 3.5 |
| `tape` | 20 deviations, and fills dropouts |

With `--clicks`, on the page, and with `clicks` in a server order, the repair of clicks and crackle can also be gentle (1.5 times these
levels), strong (0.75 times) or off. Strong finds more, but also takes more of the music, mostly from brass.

After a restoration, `moroi` suggests what else would help: turning down hiss that is less than 45 dB below the
loudness, making a recording mono when both channels hold the same music with different noise, splitting a side with several tracks and, on the page and in the terminal program, rebuilding peaks. The
page has a button for each and the terminal program a key. Both restore the recording again, with everything else as
it was, and keep the first result.

Rebuilding peaks, making it mono, denoising, speed correction and more volume are off in every preset. The level is lowered only when a repair would raise the
true peak by more than 0.1 dB. Output is 24 bit with dither, readable only by you, and `restore` refuses
to write over its input.

RIAA is within 0.2 dB of the published table from 20 Hz to 20 kHz at 44.1, 48 and 96 kHz. The 78 rpm
table follows IASA TC-04, section 5.2.6; treat its curves as starting points, because labels were not
consistent.

## What `split` does

`moroi split SIDE.flac FOLDER` saves each track of a record side as `SIDE 01.flac` and so on. Restore the side first.
On the page, and with `tracks` in a server order, the split follows the restoration. The page offers each track, and all of them in one ZIP file.

A gap is where the level stays near the quietest there is for a second or more, at least 20 dB below the music.
The time before the needle is down and after it is lifted is quieter still and doesn’t count.
Clicks don't matter. Tracks last at least 20 seconds. Each file starts 0.3 seconds before the music and ends up to a second after it.

`--tracks NUMBER` helps when that goes wrong: it takes the longest gaps, and accepts shorter ones, from 0.4 seconds.
Live records and medleys have no gaps, and a long pause within a piece looks like one. For those, write down [where the tracks begin](#a-folder-of-record-sides).

## How many clicks it finds

Measured with `tools/check_clicks.py` on noise from 78 rpm records mixed into clean music, so that the truth is known. The music was 30 and 15 dB above the hiss, and no setting was tuned on these discs. Clicks count if they stand out of the music enough to be heard.

| Preset | Found, recorded piano, strings and winds | False a minute | Found, synthetic drums | False a minute |
|---|---|---|---|---|
| `tape` | 1 to 2% | 6 to 10 | 1 to 2% | 7 to 9 |
| `vinyl` | 48 to 56% | 7 to 10 | 49 to 50% | 14 to 19 |
| `shellac` | 88 to 90% | 135 to 626 | 81 to 83% | 619 to 971 |

- Use `shellac` for 78s. `vinyl` leaves half of their clicks, the weaker ones.
- The false ones of `shellac` are weak, and repairing them did no harm to piano, strings, winds and voice: the treble came out closer to the clean music than with `vinyl`. **With drums and little noise it did harm**, more than the clicks had done. There, use `vinyl`.
- Some false ones are not. `tape` reports about as many whatever the music, so they are probably thumps in the noise that the plain rule for the truth misses.
- There are no recorded drums or voices in this, and no noise from vinyl. Nobody has compared the results by ear.

The noise is the [Gramophone Record Noise Dataset](https://research.spa.aalto.fi/publications/papers/icassp22-denoising/) by Moliner and Välimäki. It states no licence, so it is not in this repository. The recorded music is from [MusicNet](https://zenodo.org/records/5120004) (CC BY 4.0), without transfers from old records, which have clicks of their own.

## Does it sound better?

Measurements don't say so; people have to. `tools/listening.py` makes a blind listening test from your own recordings. It needs `build/moroi`, ffmpeg and numpy.

```console
$ python3 tools/listening.py make build/test side1.flac@61 side2.flac@240 side3.wav --preset shellac
$ python3 tools/listening.py report build/test answers-*.json
```

The first command writes `build/test/test.html`, one page with all the sound in it that works without a server, and `build/test/key.json`, which says what is what. Send the page to the listeners and keep the key to yourself. They hear the original, the repaired version and one with less hiss as well (`--denoise 9`) in pairs, in an order of their own, and say how much better or worse B sounds than A. At the end each saves a small file without a name and sends it back. The second command says what the answers add up to.

- Take at least 8 recordings and 8 listeners, and only recordings that you may hand on. Choose the places (`@61` is the second where the 12 seconds begin) before you hear any result. In a simulation with made-up but plausible listeners, 8 by 8 showed a difference of one step (“slightly better”) nine times out of ten, and half a step one time in three. 12 by 12 showed half a step more than every second time.
- The music in all versions is equally loud, because louder alone would sound better.
- The test asks one question: whether the first version sounds better than the original. Decide on the number of listeners beforehand, and don't add some until the answer pleases.
- The interval counts both listeners and recordings as samples. Counting each answer by itself finds differences that aren't there.
- `--version NAME=OPTIONS` compares other settings, and can be given several times.

MUSHRA (ITU-R BS.1534), the usual method, needs a clean original, which an old record does not have. So the test uses pairs and the scale of seven steps from ITU-R BS.1284. It was not checked against the full text of either.

## What the report means

| Field | Meaning |
|---|---|
| `clicks_per_minute` | Impulses at least 8 robust deviations above what an autoregressive model predicts from both sides. One that hits both channels counts once. Some drum hits count too. |
| `crackle_density` | Weaker impulses (4.5 to 8 deviations) per second. |
| `noise_floor_db` | Steady broadband noise from 200 Hz up, in dBFS RMS. An upper bound when the music never pauses. Digital silence and the fainter noise before the needle is down don’t count. |
| `hiss_db` | Hiss between 3 and 12 kHz, where the music pauses and shows it, or else in the groove next to it. None if it never does, below -80 dBFS, or below a sample rate of 16 kHz. |
| `hum_hz`, `hum_level_db` | Mains hum at 50 or 60 Hz, and the RMS level of its harmonics. Needs 2 seconds of audio. |
| `lufs`, `true_peak_db` | BS.1770-4 integrated loudness and 4x oversampled peak. Mono counts as one channel. |
| `dc_offset` | Mean sample value of the worse channel. |
| `clipped_samples` | Samples at 16-bit full scale or beyond. |
| `channel_balance_db` | Left level minus right level. |

Levels bottom out at -120. `moroi.analyze` also returns the position and length of every impulse.

## Development

Blood 0.0.30 is pinned in `workspace.blood`.

```sh
blood check --all-errors && blood test && blood lint
blood build moroi_program.main -o build/moroi
blood build moroi_tui.main -o build/moroi-tui
blood build decode.main -o build/decode
blood build moroi --target wasm32-unknown-unknown --emit cdylib -o build/moroi.wasm
```

`blood bench moroi` times grading, the search for clicks, denoising and whole restorations at 44.1 and 96 kHz. Save a run with `--save FILE` before a change and pass `--compare FILE` after it. `moroi/reference_tests.blood` holds the plain versions of what was made faster, and the tests that the fast ones give the very same samples.

`tools/check_folder.py build/fixture` restores a folder of tagged sides and has ffmpeg read the results. `tools/check_page.py build/fixture` tries the server's page in a browser, and `tools/check_tui.py build/fixture` the terminal version in a terminal. `tools/check_codecs.py build/fixture` compares the decoders with FFmpeg, mpg123 and faad, on files made by common encoders and on random ones with features that encoders hardly use, and feeds them broken files. `tools/check_ffmpeg.py build/fixture` checks what is left to ffmpeg, and that it is stopped when it should be. `tools/check_clicks.py --baseline tools/clicks_made.json` counts the clicks that are found, missed and imagined for each preset and kind of music, and fails if there are more of the last two than before. By default both the music and the noise are synthetic, so its rates say what a change did, not how well real records fare; `--noise DIR` and `--music DIR` take recordings. `node tools/check_wasm.mjs build/fixture` runs the wasm module in Node: its reports must be those of the command, and its samples the same but for the rounding to 24 bits. `tools/check_listening.py build/fixture` takes the listening test in a browser. `tools/check_archive.sh build/fixture` unpacks what `tools/pack.sh` packed and tries it. CI runs all of this for every push, on Linux x86-64, Linux arm64 and macOS arm64. Homebrew has no `fdkaac` any more, so the Mac leaves out the files that it would make.

To release, set the new version in every `package.blood`, in the three programs and in `VERSION` in `moroi-cli/main.blood`, run `blood pkg lock`, and merge that. `tools/version.sh` tells whether one was missed. Then publish a release on GitHub whose tag is `v` and that version. Then `.github/workflows/release.yml` tests the tag, builds the programs on a machine of each of the three kinds, and attaches an archive for each with their checksums. If a check fails on one of the Linux machines, the release gets no files for Linux, and the failed run says why. macOS goes by itself. If a run couldn't finish, `.github/workflows/attach.yml` attaches what it built: start it on GitHub under Actions, with the tag and the number of the run, within 7 days.

The algorithms follow Godsill & Rayner, *Digital Audio Restoration* (Springer, 1998). Denoising also uses
Ephraim & Malah (1984) and Plapous et al. (2006).

moroi is [MIT licensed](LICENSE).
