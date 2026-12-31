# Repository Guidelines

## Project Structure

`workspace.blood` defines the workspace. Each package has a `package.blood` manifest.

- `moroi/` contains audio analysis and restoration code. `moroi-codecs/` handles audio decoding.
- `moroi-cli/` implements the command line. `moroi-program/main.blood` is its executable entry point.
- `moroi-server/` serves the web interface, with page content in `page.blood`. `moroi-tui/` implements the terminal interface. Keep shared job logic and wording in `moroi-jobs/`.
- `tools/` contains fixture generators, integration checks, and release scripts.

## Build and Run

Run commands from the repository root. CI uses Blood 0.0.28. After changing dependencies, run `blood pkg lock` and review `package.lock`.

Build the CLI, generate sample recordings, and analyze a damaged WAV file with these commands.

```sh
blood build moroi_program.main -o build/moroi
python3 tools/make_fixture.py build/fixture
build/moroi analyze build/fixture/worn.wav
```

Build the web server with `blood build moroi_server.main -o build/moroi-server` or the terminal interface with `blood build moroi_tui.main -o build/moroi-tui`. Run the resulting executable from `build/`.

## Coding Style

Indent Blood code with four spaces. Use `snake_case` for files, functions, and variables, `PascalCase` for types, and `UPPER_SNAKE_CASE` for constants. Match the package namespace and mark file-local helpers with `priv fn`. Run `blood check --all-errors` and `blood lint` before submitting.

## Testing

Place Blood tests beside the implementation in `*_tests.blood` files. Give each test a descriptive name such as `test "loudness of the BS.1770 reference tone"`. For numerical assertions, explain the expected value and use an explicit tolerance.

Run `BLOOD_TEST_TIMEOUT_MS=120000 blood test` to match CI. For interface changes, build the affected executable and generate fixtures first. Run `python3 tools/check_page.py build/fixture` for Playwright browser checks or `python3 tools/check_tui.py build/fixture` for terminal checks. After a change to jobs or the server, run `python3 tools/check_server.py build/fixture`. `python3 tools/check_stable.py` compares options, JSON fields and library names with what `STABLE.md` promises. See `.github/workflows/ci.yml` for dependencies and codec checks.

## Commits and Pull Requests

Use short, imperative commit subjects such as `Change the speed of a recording`. Reserve `Release X.Y.Z` for version updates. In pull requests, describe the behavior change, link related issues, and list checks run. Include screenshots for visible interface changes or before-and-after measurements for audio changes.
