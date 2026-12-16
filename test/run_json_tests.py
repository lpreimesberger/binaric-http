#!/usr/bin/env python3
"""Oracle tests for query_get, json_escape, json_get_str (and the helpers they use).
Stdlib json/urllib are the oracle; every implementation is a binaric .sexpr run by the CLI.
Run after test/run_tests.py (which stores the base libs), or standalone: it stores all of lib/ itself.
"""
import json, random, sys, os, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_tests as rt  # shared helpers: sh(), store_lib(), stats, failures, fail()

LIBS = ["rev_fill", "nibble_table", "crc32_table", "hex_encode", "crc32",
        "hex_decode", "base64_encode", "b64_rev_table", "b64_char",
        "base64_decode", "pct_decode", "url_decode", "find_byte",
        "json_string_end", "json_skip_ws", "json_esc_table", "json_unesc_table",
        "utf8_put", "json_escape", "json_unescape", "query_get", "json_get_str"]


def rust_debug(s: str) -> str:
    """Format a str the way the binaric runner prints Str(...): Rust-style escapes."""
    out = []
    for ch in s:
        o = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\0":
            out.append("\\0")
        elif o < 0x20 or o == 0x7F or o in (0x2028, 0x2029):
            out.append("\\u{%x}" % o)
        else:
            out.append(ch)
    return "".join(out)


def fmt_str(s):
    return f'Str("{rust_debug(s)}")'


def decl_arg(i, kind, val):
    """Returns (sexpr decl lines, variable name) for one argument."""
    if kind == "strb":  # bytes literal turned into a str (may be invalid UTF-8 -> ok=false)
        return [f'(%b{i} (const bytes #x"{val.hex()}"))',
                f"((%ok{i} %a{i}) (prim str_from_bytes %b{i}))"], f"%a{i}"
    if kind == "bytes":
        return [f'(%a{i} (const bytes #x"{val.hex()}"))'], f"%a{i}"
    if kind == "i64":
        return [f"(%a{i} (const i64 {val}))"], f"%a{i}"
    raise ValueError(kind)


def run(label, fn, args, outs, expected):
    lines, names = [], []
    for i, (kind, val) in enumerate(args):
        d, n = decl_arg(i, kind, val)
        lines += d
        names.append(n)
    res = [f"%r{i}" for i in range(len(outs))]
    call = f"(call @{fn} {' '.join(names)})"
    if len(outs) == 1:
        body = f"  (%r0 {call})\n  (results %r0)"
    else:
        body = f"  (({' '.join(res)}) {call})\n  (results {' '.join(res)})"
    prog = ("(program [] () -> (" + " ".join(outs) + ")\n  "
            + "\n  ".join(lines) + "\n" + body + ")\n")
    with open(rt.CASE, "w") as f:
        f.write(prog)
    r = rt.sh(["store", "put", rt.CASE, "--name", rt.NAME])
    if r.returncode != 0:
        rt.fail(label, f"store put failed: {r.stderr.strip() or r.stdout.strip()}")
        return
    r = rt.sh(["store", "run", rt.NAME])
    try:
        got = json.loads(r.stdout.strip().splitlines()[-1])["results"]
    except Exception as e:  # noqa: BLE001
        rt.fail(label, f"no result: {r.stdout!r} {r.stderr!r} {e}")
        return
    if got == expected:
        rt.stats["pass"] += 1
    else:
        rt.fail(label, f"got {got} want {expected}")


def B(b):  # bool formatting
    return "Bool(true)" if b else "Bool(false)"


def I(v):
    return f"I64({v})"


# ---- random JSON generation (valid UTF-8, no \b/\f so Python's and our escapes agree on text) ----
ALPHABET = ("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-/.,:;!?@#$%^&*()[]{}<>+=|~`'"
            "\"\\\n\r\t\x00\x01\x1f\x7f" "é中😀 ")


def rand_text(rng, maxlen=12):
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randrange(maxlen + 1)))


def rand_value(rng, depth=0):
    r = rng.random()
    if depth < 2 and r < 0.15:
        return {rand_key(rng): rand_value(rng, depth + 1) for _ in range(rng.randrange(3))}
    if depth < 2 and r < 0.25:
        return [rand_value(rng, depth + 1) for _ in range(rng.randrange(3))]
    if r < 0.4:
        return rng.randrange(-10**6, 10**6)
    if r < 0.5:
        return rng.random() < 0.5
    if r < 0.55:
        return None
    return rand_text(rng)


def rand_key(rng):
    return "".join(rng.choice("abcdefgh_XYZ0123") for _ in range(rng.randrange(1, 6)))


def main():
    rng = random.Random(20260)
    print("storing libs...")
    for lib in LIBS:
        rt.store_lib(lib)

    # json_escape: must equal Python's json.dumps body, for strings without \b and \f
    # (Python emits \b and \f; we emit \u0008 and \u000c; both valid JSON, but not byte-equal).
    esc_cases = ["", "plain", 'say "hi"', "back\\slash", "line\nbreak\ttab\r", "\x00\x01\x1f\x7f",
                 "é中😀", "a/b"]
    for _ in range(40):
        s = "".join(c for c in rand_text(rng, 20) if c not in "\b\f")
        esc_cases.append(s)
    for s in esc_cases:
        want = json.dumps(s, ensure_ascii=False)[1:-1]
        run(f"json_escape {s!r}", "json_escape",
            [("strb", s.encode("utf-8"))], ["str"], [fmt_str(want)])

    # json_get_str on random flat-ish objects with decoy keys inside nested values.
    for case in range(120):
        obj = {}
        for _ in range(rng.randrange(1, 6)):
            obj[rand_key(rng)] = rand_value(rng)
        text = json.dumps(obj, ensure_ascii=False, separators=(rng.choice([",", ", "]), rng.choice([":", ": "])))
        keys = list(obj.keys())
        probe_keys = keys + ["missing_key"]
        for k in probe_keys:
            v = obj.get(k, None)
            if k in obj and isinstance(v, str):
                want = [B(True), fmt_str(v)]
            else:
                want = [B(False), fmt_str("")]
            run(f"json_get_str case{case} key={k!r}", "json_get_str",
                [("strb", text.encode("utf-8")), ("strb", k.encode("utf-8"))],
                ["bool", "str"], want)

    # hand-written JSON edge cases
    edge = [
        ('{"a":"x","b":"y"}', "b", True, "y"),
        ('{ "a" : "x" , "b" : "y" }', "a", True, "x"),
        ('{"outer":{"k":"decoy"},"k":"real"}', "k", True, "real"),
        ('{"k":{"k":"inner"}}', "k", False, ""),         # value is an object, not a string
        ('{"k":42,"j":"z"}', "k", False, ""),             # number value
        ('{"s":"he said \\"hi\\""}', "s", True, 'he said "hi"'),
        ('{"s":"\\u00e9\\u4e2d"}', "s", True, "é中"),
        ('{"s":"\\ud83d\\ude00"}', "s", False, ""),        # surrogate pair: rejected
        ('{"s":"\\q"}', "s", False, ""),                  # bad escape
        ('{"s":"unterminated', "s", False, ""),
        ('{"a\\"b":"esc key"}', 'a"b', False, ""),        # escaped keys are not matched (raw compare)
        ('{"s":"back\\\\slash"}', "s", True, "back\\slash"),
        ('{"s":"tab\\there"}', "s", True, "tab\there"),
        ("", "k", False, ""),
        ("{}", "k", False, ""),
    ]
    for text, key, ok, val in edge:
        run(f"json_get_str edge {text!r} key={key!r}", "json_get_str",
            [("strb", text.encode("utf-8")), ("strb", key.encode("utf-8"))],
            ["bool", "str"], [B(ok), fmt_str(val)])

    # query_get: form-encoded name=value pairs. Oracle: urllib.parse.parse_qsl-style first match.
    for case in range(80):
        pairs = []
        for _ in range(rng.randrange(1, 5)):
            name = rand_key(rng) if rng.random() < 0.7 else rand_text(rng, 4)
            val = rand_text(rng, 8)
            pairs.append((name, val))
        query = "&".join(f"{urllib.parse.quote_plus(n)}={urllib.parse.quote_plus(v)}" for n, v in pairs)
        probes = [n for n, _ in pairs] + ["absent"]
        for k in probes:
            hits = [v for n, v in pairs if n == k]
            if hits:
                want = [B(True), fmt_str(hits[0])]
            else:
                want = [B(False), fmt_str("")]
            run(f"query_get case{case} key={k!r}", "query_get",
                [("strb", query.encode("utf-8")), ("strb", k.encode("utf-8"))],
                ["bool", "str"], want)

    query_edge = [
        ("a=1&b=2", "b", True, "2"),
        ("a=1&a=2", "a", True, "1"),                 # first occurrence wins
        ("flag&x=1", "flag", True, ""),             # flag without '='
        ("x=1&flag", "flag", True, ""),
        ("q=a+b%20c", "q", True, "a b c"),          # '+' and %20 are both space
        ("name=%E4%B8%AD", "name", True, "中"),      # UTF-8 percent-encoding
        ("name=%FF", "name", False, ""),            # invalid UTF-8 after decoding
        ("name=%zz", "name", False, ""),            # malformed escape
        ("a%20b=yes", "a b", True, "yes"),          # names are decoded before matching
        ("a=1&", "a", True, "1"),                   # trailing ampersand
        ("", "a", False, ""),
        ("a=1", "", False, ""),
        ("=empty", "", True, "empty"),              # empty key matches empty name
    ]
    for q, k, ok, val in query_edge:
        run(f"query_get edge {q!r} key={k!r}", "query_get",
            [("strb", q.encode("utf-8")), ("strb", k.encode("utf-8"))],
            ["bool", "str"], [B(ok), fmt_str(val)])

    try:
        os.remove(rt.CASE)
    except OSError:
        pass
    print(f"pass={rt.stats['pass']} fail={rt.stats['fail']}")
    for f in rt.failures[:60]:
        print("  FAIL", f)
    sys.exit(1 if rt.stats["fail"] else 0)


if __name__ == "__main__":
    main()
