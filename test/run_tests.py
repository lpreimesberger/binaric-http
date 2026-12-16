#!/usr/bin/env python3
"""Test driver for the lib/ primitives. Not library code: Python is used only as
the *oracle* (stdlib base64/zlib/urllib) and to generate test programs. Every
implementation under test is a binaric .sexpr stored and executed by the binaric CLI.

Usage: python3 test/run_tests.py   (from the project root)
"""
import atexit, base64, binascii, os, random, shutil, subprocess, sys, json, tempfile, urllib.parse, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = shutil.which("binaric") or os.path.join(ROOT, "binaric")
CASE = os.path.join(ROOT, "test", ".case.sexpr")
NAME = "tcase"

# Libraries stored in order, callees before callers.
LIBS = ["rev_fill", "nibble_table", "crc32_table", "hex_encode", "crc32",
        "hex_decode", "base64_encode", "b64_rev_table", "b64_char",
        "base64_decode", "pct_decode", "url_decode", "find_byte",
        "json_string_end", "json_skip_ws", "json_esc_table", "json_unesc_table",
        "utf8_put", "json_escape", "json_unescape", "query_get", "json_get_str"]

stats = {"pass": 0, "fail": 0}
failures = []


# Each run uses a throwaway store so the committed .binaric/ never changes.
STORE = tempfile.mkdtemp(prefix="binaric-test-store-")
atexit.register(shutil.rmtree, STORE, True)


def sh(args):
    return subprocess.run([BIN] + args + ["--store", STORE], cwd=ROOT, capture_output=True, text=True)


def store_lib(name):
    r = sh(["store", "put", os.path.join("lib", name + ".sexpr"), "--name", name])
    if r.returncode != 0:
        sys.exit(f"store put {name} failed: {r.stderr or r.stdout}")


def sexpr_bytes(data: bytes) -> str:
    return "#x\"" + data.hex() + "\""


def sexpr_str(s: str) -> str:
    assert '"' not in s and "\\" not in s, "test string needs escaping"
    return "\"" + s + "\""


def fmt_bytes(data: bytes) -> str:
    return f'Bytes(#x"{data.hex()}")'


def fmt_str(s: str) -> str:
    return f'Str("{s}")'


def fmt_bool(b: bool) -> str:
    return "Bool(true)" if b else "Bool(false)"


def run_case(label, fn, in_sexpr, out_types, in_kind, expected):
    """in_sexpr is the const literal text; expected is a list of formatted results."""
    if in_kind == "bytes":
        in_decl = f"(%in (const bytes {in_sexpr}))"
    else:
        in_decl = f"(%in (const str {in_sexpr}))"
    outs = " ".join(out_types)
    if len(out_types) == 1:
        call = f"(%r (call @{fn} %in))\n  (results %r)"
    else:
        names = " ".join(f"%r{i}" for i in range(len(out_types)))
        call = f"(({names}) (call @{fn} %in))\n  (results {names})"
    prog = f"(program [] () -> ({outs})\n  {in_decl}\n  {call})\n"
    with open(CASE, "w") as f:
        f.write(prog)
    r = sh(["store", "put", CASE, "--name", NAME])
    if r.returncode != 0:
        fail(label, f"store put failed: {r.stderr.strip() or r.stdout.strip()}")
        return
    r = sh(["store", "run", NAME])
    if r.returncode != 0:
        fail(label, f"store run failed: {r.stderr.strip() or r.stdout.strip()}")
        return
    try:
        got = json.loads(r.stdout.strip().splitlines()[-1])["results"]
    except Exception as e:  # noqa: BLE001
        fail(label, f"unparsable output: {r.stdout!r} {e}")
        return
    if got == expected:
        stats["pass"] += 1
    else:
        fail(label, f"got {got} want {expected}")


def fail(label, msg):
    stats["fail"] += 1
    failures.append(f"{label}: {msg}")


def rand_bytes(rng, n):
    return bytes(rng.randrange(256) for _ in range(n))


def main():
    rng = random.Random(12345)  # deterministic
    print("storing libs...")
    for lib in LIBS:
        store_lib(lib)

    sizes = list(range(0, 41)) + [255, 256, 1000, 4000]

    # hex_encode(bytes) -> str
    for n in sizes:
        d = rand_bytes(rng, n)
        run_case(f"hex_encode[{n}]", "hex_encode", sexpr_bytes(d), ["str"], "bytes",
                 [fmt_str(d.hex())])

    # hex_decode(str) -> (bool, bytes): valid mixed case, plus invalid inputs
    for n in list(range(0, 41)) + [1000]:
        d = rand_bytes(rng, n)
        h = "".join(c.upper() if rng.random() < 0.5 else c for c in d.hex())
        run_case(f"hex_decode[{n}]", "hex_decode", sexpr_str(h), ["bool", "bytes"], "str",
                 [fmt_bool(True), fmt_bytes(d)])
    for bad in ["abc", "zz", "0g", "g0", "a", "00 "]:
        run_case(f"hex_decode bad {bad!r}", "hex_decode", sexpr_str(bad), ["bool", "bytes"],
                 "str", [fmt_bool(False), fmt_bytes(b"")])

    # base64_encode(bytes) -> str  (RFC 4648 with padding)
    for n in sizes:
        d = rand_bytes(rng, n)
        run_case(f"base64_encode[{n}]", "base64_encode", sexpr_bytes(d), ["str"], "bytes",
                 [fmt_str(base64.b64encode(d).decode())])

    # base64_decode(str) -> (bool, bytes): round trips, then malformed inputs
    for n in list(range(0, 41)) + [1000]:
        d = rand_bytes(rng, n)
        e = base64.b64encode(d).decode()
        run_case(f"base64_decode[{n}]", "base64_decode", sexpr_str(e), ["bool", "bytes"],
                 "str", [fmt_bool(True), fmt_bytes(d)])
    bad_b64 = ["Zm9", "Zm9vYg=", "Zg==Zg==", "ab=c", "====", "Zm9*", "Zm9v YQ==", "Z===",
               "Zh==", "=", "Zm9vYg=="]
    for s in bad_b64:
        try:
            want = base64.b64decode(s, validate=True)
            expected = [fmt_bool(True), fmt_bytes(want)]
        except binascii.Error:
            expected = [fmt_bool(False), fmt_bytes(b"")]
        run_case(f"base64_decode bad {s!r}", "base64_decode", sexpr_str(s), ["bool", "bytes"],
                 "str", expected)

    # crc32(bytes) -> i64  (CRC-32/ISO-HDLC)
    run_case("crc32 check value", "crc32", sexpr_bytes(b"123456789"), ["i64"], "bytes",
             ["I64(3421780262)"])
    for n in sizes:
        d = rand_bytes(rng, n)
        run_case(f"crc32[{n}]", "crc32", sexpr_bytes(d), ["i64"], "bytes",
                 [f"I64({zlib.crc32(d)})"])

    # url_decode(str) -> (bool, bytes): percent-decoding of random data
    for n in list(range(0, 41)) + [500]:
        d = rand_bytes(rng, n)
        enc = urllib.parse.quote_from_bytes(d, safe="")
        run_case(f"url_decode[{n}]", "url_decode", sexpr_str(enc), ["bool", "bytes"], "str",
                 [fmt_bool(True), fmt_bytes(d)])
    run_case("url_decode plus kept", "url_decode", sexpr_str("a+b"), ["bool", "bytes"], "str",
             [fmt_bool(True), fmt_bytes(b"a+b")])
    for bad in ["%zz", "%4", "%", "%G0", "ab%2"]:
        run_case(f"url_decode bad {bad!r}", "url_decode", sexpr_str(bad), ["bool", "bytes"],
                 "str", [fmt_bool(False), fmt_bytes(b"")])

    try:
        os.remove(CASE)
    except OSError:
        pass

    print(f"pass={stats['pass']} fail={stats['fail']}")
    for f in failures[:50]:
        print("  FAIL", f)
    sys.exit(1 if stats["fail"] else 0)


if __name__ == "__main__":
    main()
