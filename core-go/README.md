# The stop service in Go

The same stop service as `src/aibrain/core.py`, as one small program. It needs no Python and no other library. Both versions speak the same language and write the same log, so you can change from one to the other at any time.

```
python -m aibrain core go          choose it (needs both owner keys)
python -m aibrain core python      go back
```

The brain copies the program into its own folder, and two owners sign its fingerprint. If the file is changed later, it is not started.

| | Python | Go |
| --- | --- | --- |
| Why | Easier to read and change | Starts faster, needs a third of the memory, has fewer parts that could be attacked |
| Tested | Linux | Linux. The Windows program is built, but nobody has run it yet |

Measured side by side: `bench/results/core_compare.json`.

## Build it yourself

Install [Go](https://go.dev/dl), then run `sh core-go/build.sh`. The same source and the same Go version (1.27.5) always give the same bytes, so you can compare them with `bin/SHA256SUMS`.
