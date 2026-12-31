# What stays stable

From 1.0 on, anything listed here only changes in a way that breaks its users with a new major version (2.0). Until 1.0 it is a plan that is kept to as well as possible. 0.16.0 is the first release that is measured by it: the next one must not break anything here.

`tools/stable.txt` lists every option, address, field and name, and CI fails when one of them goes or changes.

## The commands

`moroi`, `moroi-server serve` and `moroi-tui`:

- Options and arguments keep their names, meaning and defaults. The names that they take stay too: presets, curves, strengths, formats, channels.
- The exit status is 0 when it worked, 1 when it did not, and 2 when the command itself was wrong. A folder in which one file failed gives 1.
- `analyze --json` prints one JSON object on standard output. Errors and progress go to standard error.
- Results and their settings files keep their names: `RESULT.moroi.json`, `moroi-report.json`, `Side A 01.flac`.

New options can come at any time. Not promised: the wording of help, messages and the report without `--json`, `moroi-server work`, which only the server itself may start, and the keys of `moroi-tui`.

## JSON

This is the answers of the server, `analyze --json`, `.moroi.json` and `moroi-report.json`.

- Fields keep their names, kind and unit. **New ones can come at any time, so ignore fields that you don't know.** Where a field can be `null`, it can also be missing.
- `phase` is one of `Uploading`, `Queued`, `Working`, `Done` and `Failed`.
- An order that was valid stays valid. The server refuses an order with a field that it does not know, so that a misspelt setting is not left out without a word. A script that uses a new setting therefore gets an error from an older server.
- An error of the interface is `{"code": …, "message": …}` with an HTTP status from 400 up. `code` and the status stay; `message` is for people and may change. There can be new codes. A proxy, or the HTTP package for a request that is not even HTTP, may answer with something else. After a 503, try again a second later: the server has just started, or is busy.
- `moroi restore --like` reads the `.moroi.json` files of all earlier versions. With another version than the one that wrote it the sound may differ, and the command says so.

The top of `moroi-server/web.blood` lists the addresses, and `Order` in `moroi-jobs/jobs.blood` the settings. Not promised: the files in the data folder, although a new version goes on with the jobs of the one before, and everything under `/_dreyri/` and `/jobs/`, which belongs to the page.

## The library

In the package `moroi`:

| For | Names |
|---|---|
| Grading | `analyze`, `analyze_mono`, `analyze_samples`, `Analysis`, `Report`, `Click` |
| Restoring | `restore`, `restore_mono`, both also with `_watched`, `removed`, `Restored`, `Stage`, `Merge` |
| Settings | `Settings` with its presets and `set_clicks`, `Strength`, `Sides`, `Span`, and the types of its fields |
| Curves | `curves_78`, `find_curve`, `RIAA`, `Curve`, `Corners` |
| Volume, speed, tracks | `raise_level`, `Volume`, `Louder`, `change_speed`, `frames_at`, `find_tracks`, `find_tracks_in`, `find_tracks_mono`, `Piece`, `seems_mono` |
| Errors | `Error` |
| C and WebAssembly | `moroi_analyze_json`, `moroi_restore` |

- `Settings` can get new fields. They have a default that changes nothing, so build one from a preset or name the fields. The other structs can get new fields too, so read them, but don't build them.
- `Stage` and `Error` can get new cases, so give a `match` on them a last arm for the rest.

Not promised: the single repairs and detectors, such as `detect_clicks` and `dehum`, the parts that let programs share the work among processors (`Grading`, `Chain` and what goes with them), and the packages `moroi-cli`, `moroi-jobs`, `moroi-codecs`, `moroi-server` and `moroi-tui` as libraries.

## The sound

**The sound itself is not promised.** The same version gives the same samples for the same settings, on one kind of processor. A new version may repair better, and then results and measurements differ a little. That is why each result says which version made it.

`moroi` is written in Blood, which is young and changes with each release. A new version of `moroi` may need a newer compiler, and code that uses the library has to go along. This does not count as a break here.
