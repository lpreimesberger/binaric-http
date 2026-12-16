# binaric-http

Small codec and HTTP-helper primitives for Binaric, written entirely in Binaric `.sexpr` source. They are pure functions with no effects, meant to be called from Binaric cloud handlers.

Maintained by Creative Artistic Technology Camp. Licensed under MIT.

## Package

| field | value |
| --- | --- |
| name | `binaric-http` |
| license | `MIT` |
| copyright | `Copyright (c) 2026 Creative Artistic Technology Camp` |
| author fingerprint | `d330227ca04ca3303d74d0ba31b67f207725f0b8c671b6077db85fb6a218e023` (ML-DSA-87) |
| record format | `binaric-pkg-record/1`, `seq` 1 |
| hash version | 3 |
| effects | none (pure) |
| bundle id | `42256b1be032da52827e92e855f0a2fe4ae07ae4ad6df089ee46fd23094af983` |
| signature | ML-DSA-87, verified (`binaric bundle verify`) |
| status | signed bundle; package record exists, not yet published to a catalog |

## Public functions

Every function is a `root` in `binaric.json`.

| name | signature | notes |
| --- | --- | --- |
| `hex_encode` | `bytes -> str` | lowercase hex |
| `hex_decode` | `str -> (bool, bytes)` | accepts upper and lower case; odd length or non-hex gives `(false, "")` |
| `base64_encode` | `bytes -> str` | RFC 4648, with `=` padding |
| `base64_decode` | `str -> (bool, bytes)` | RFC 4648; rejects bad length, data after padding, and non-alphabet characters |
| `url_decode` | `str -> (bool, bytes)` | percent-decoding; `+` is kept as `+` |
| `crc32` | `bytes -> i64` | CRC-32/ISO-HDLC (zlib, PNG) |
| `query_get` | `(query str, key str) -> (bool, str)` | scans `&`-separated pairs; names are form-decoded (`+` becomes space); first match wins; a flag-only key gives `""`; invalid UTF-8 or a malformed value gives `(false, "")` |
| `json_escape` | `str -> str` | produces a JSON string body without the surrounding quotes; escapes `"`, `\`, `\n`, `\r`, `\t`, and other control bytes as `\u00XX` |
| `json_get_str` | `(json str, key str) -> (bool, str)` | flat lookup of a top-level string value; skips nested objects and arrays; decodes JSON escapes including `\uXXXX` |

Notes:
- `json_get_str` returns the first top-level match. A duplicate key whose first value is an object returns `(false, "")`.
- Surrogate pairs and lone surrogates (`\uD800`–`\uDFFF`) are rejected.
- Decoding failures return `(false, "")` rather than a partial result.

## Using it in a cloud handler

The raw query string is the last `str` argument a handler receives. This handler reads `name` from the query:

```sexpr
; examples/query_greet.sexpr
(program [] ((%path str) (%qv str) (%api str) (%body str) (%raw str)) -> (str)
  (%k (const str "name"))
  ((%found %v) (call @query_get %raw %k))
  (results %v))
```

Run it locally:

```sh
binaric cloud invoke query_greet --path /hello --query "name=Ada+Lovelace&x=1" --api-key k
```

`examples/json_greet.sexpr` reads `name` from a JSON request body with `json_get_str`.

## Build and test

```sh
binaric project import-dir lib     # store every lib/*.sexpr
binaric project test               # run the 15 manifest tests
binaric project build --all        # writes dist/binaric-http.bnr
```

Test oracles under `test/` (Python stdlib, used only to generate expected values):

```sh
python3 test/run_tests.py          # hex, base64, crc32, url: 285 cases
python3 test/run_json_tests.py     # json_escape, json_get_str, query_get: 817 cases
```

## Layout

```text
binaric.json      manifest: roots, bundle target, tests
lib/              library sources
examples/         runnable cloud handlers
test/             native test wrappers and oracle scripts
keys/             public keys only (*.bpub.json)
dist/             build output (gitignored)
docs/             static catalog mirror (GitHub Pages)
```

## Known issues

- The package closure includes test, probe, and example roots (`bt_*`, `t_*`, `probe`, `qprobe`, `p`, `tcase`, `greet_handler`, `query_greet`). Only the nine functions above are public. These should be excluded from the package before publishing.
- The record's summary text was set to "HTTP and related functions" and should be updated to describe the codec and JSON/query helpers.
- Generated package state (`lib/bundles/`, `lib/by-name/`, `lib/catalog/`) sits inside `lib/` and should move out of the source tree.
- `buf_new` is capped at 65535 bytes by the compiler, so any function that builds output in a buffer inherits that limit. Not yet measured against real request sizes.
