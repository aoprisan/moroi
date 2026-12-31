// Runs build/moroi.wasm in Node and compares it with build/moroi: node tools/check_wasm.mjs FIXTURES
//
// FIXTURES is the folder that make_fixture.py wrote. Needs nothing but Node.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const BUILD = join(dirname(fileURLToPath(import.meta.url)), "../build");
const MOROI = join(BUILD, "moroi");
const FIXTURES = resolve(process.argv[2]);
const module = new WebAssembly.Module(readFileSync(join(BUILD, "moroi.wasm")));

function check(yes, text) {
    if (!yes) throw new Error(text);
}

/** The samples of a WAV file as floats, just as moroi reads them, and what its header says. */
function wav(path) {
    const b = readFileSync(path);
    check(b.toString("latin1", 0, 4) === "RIFF", `${path} is no WAV file`);
    let channels, rate, bits;
    for (let at = 12; at + 8 <= b.length;) {
        const name = b.toString("latin1", at, at + 4), size = b.readUInt32LE(at + 4), from = at + 8;
        if (name === "fmt ") [channels, rate, bits] = [b.readUInt16LE(from + 2), b.readUInt32LE(from + 4), b.readUInt16LE(from + 14)];
        if (name === "data") {
            const wide = bits / 8, samples = new Float32Array(size / wide);
            for (let i = 0; i < samples.length; i++) samples[i] = b.readIntLE(from + i * wide, wide) / 2 ** (bits - 1);
            return { samples, channels, rate };
        }
        at = from + size + size % 2;
    }
    throw new Error(`${path} has no samples`);
}

/** A new module for each call, as after a trap no other call is allowed. */
function start() {
    const e = new WebAssembly.Instance(module, {}).exports;
    e.__wasm_call_ctors?.();
    const room = (bytes) => {
        const p = e.blood_alloc(bytes, 16) >>> 0;
        check(p !== 0, "no memory");
        return p;
    };
    const put = (samples) => {
        const p = room(Math.max(samples.length * 4, 16));
        new Float32Array(e.memory.buffer, p, samples.length).set(samples);
        return p;
    };
    return { e, room, put };
}

function analyze({ samples, channels, rate }, most = 100_000) {
    const { e, room, put } = start();
    const p = put(samples), out = room(most);
    const size = e.moroi_analyze_json(p, samples.length, channels, rate, out, most);
    return size < 0 ? size : JSON.parse(new TextDecoder().decode(new Uint8Array(e.memory.buffer, out, size)));
}

function restore({ samples, channels, rate }, preset) {
    const { e, put } = start();
    const p = put(samples);
    const code = e.moroi_restore(p, samples.length, channels, rate, preset);
    return { code, samples: new Float32Array(e.memory.buffer, p, samples.length).slice() };
}

const folder = mkdtempSync(join(tmpdir(), "moroi-wasm-"));
try {
    let far = 0, off = 0;
    for (const name of ["damaged.wav", "worn.wav"]) {
        const file = join(FIXTURES, name), sound = wav(file);
        const here = analyze(sound), native = JSON.parse(execFileSync(MOROI, ["analyze", "--json", file]));
        check(Object.keys(here).join() === Object.keys(native).join(), `${name}: other measurements`);
        for (const [key, value] of Object.entries(native)) {
            if (typeof value === "number") off = Math.max(off, Math.abs(here[key] - value));
            else check(here[key] === value, `${name}: ${key} is ${here[key]}, not ${value}`);
        }
        for (const [number, preset] of ["vinyl", "shellac", "tape"].entries()) {
            const out = join(folder, "out.wav");
            execFileSync(MOROI, ["restore", file, out, "--preset", preset]);
            const want = wav(out).samples, got = restore(sound, number);
            check(got.code === 0 && got.samples.length === want.length, `${name}, ${preset}: ${got.code}`);
            let same = 0;
            for (let i = 0; i < want.length; i++) {
                far = Math.max(far, Math.abs(got.samples[i] - want[i]));
                same += want[i] === sound.samples[i];
            }
            check(same < want.length, `${name}, ${preset}: nothing was restored`);
        }
    }
    // The same machine code can't be expected everywhere, but the command writes 24 bits: a step is 1.2e-7, and rounding and
    // the scale of the file make up to two of them.
    console.log(`furthest: ${off} in the reports, ${far} in the samples`);
    check(off < 1e-6 && far < 2.5 / 2 ** 23, "too far from the command");
    console.log("ok  the module grades and restores like the command");

    // What is refused stays as it was.
    const few = { samples: new Float32Array(64).fill(0.5), channels: 1, rate: 44100 };
    check(analyze({ ...few, channels: 3 }) === -1 && analyze({ ...few, rate: 0 }) === -1, "a wrong form is graded");
    check(analyze(wav(join(FIXTURES, "clean.wav")), 10) === -2, "a report is written beyond its room");
    for (const [sound, preset] of [[{ ...few, channels: 0 }, 0], [few, 3], [{ ...few, samples: few.samples.map((v, i) => i === 9 ? NaN : v) }, 0]]) {
        const got = restore(sound, preset);
        check(got.code === -1 && got.samples.every((v, i) => Object.is(v, sound.samples[i])), "a wrong form is restored");
    }
    console.log("ok  what makes no sense is refused, and left as it is");
} finally {
    rmSync(folder, { recursive: true });
}
