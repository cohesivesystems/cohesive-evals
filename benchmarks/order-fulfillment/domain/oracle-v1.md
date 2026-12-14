# Fulfillment transition oracle v1

A trusted evaluator supplies the current **expected** state and one operation.
The reference returns the expected status and next state. The grader calls the
participant over HTTP separately. It never seeds the next expectation with an
observed participant response.

The default runs the existing Python rules in process. An alternate executable
receives one UTF-8 JSON object on standard input, followed by EOF. It must write
one JSON object on standard output, exit zero and finish within ten seconds.
Every invocation is independent. Send diagnostics to standard error. Use no
application credentials, network requests or persistent state.

From the repository root, try the Python executable.

```sh
python3.13 -m cohesive_evals.oracles <<'JSON'
{"version":1,"task":"partial-release","state":{"status":"Packed","held":true,"remaining":3,"released":2},"command":"ship","quantity":1}
JSON
```

Expected reply

```json
{"version":1,"status":200,"state":{"status":"Packed","held":true,"remaining":2,"released":1}}
```

## Fields

All fields shown above are required. Extra and duplicate fields are invalid.
Use integer version 1. State field names persist across a step. Counts are nonnegative
integers. The request quantity is a signed 32-bit integer or null, as specified below.

| Task | State | Commands | Reply status |
|---|---|---|---|
| [partial-release](../../../cohesive_evals/oracles/release.py) | status (Submitted, Packed or Shipped), held (boolean), remaining, released | ship and release-quantity take an integer. pack, unpack, hold and release take null. | 200, 400 or 409 |
| [remainder](../../../cohesive_evals/oracles/remainder.py) | shipped, cancelled, outstanding, allowance, available | ship one unit, cancel or restart. All use null quantity. | 200 or 409, null for restart |

In the second row the wire command for shipping is `ship`. The initial ledger is
`{"shipped":1,"cancelled":0,"outstanding":2,"allowance":1,"available":7}`.
Cancellation returns remaining stock at most once. Restart preserves state. For the
ship/cancel race, the grader computes both legal serial orders using the selected
reference. A business rejection is a successful oracle call with the expected status
and unchanged state.

## Select a backend

Append `--oracle python3.13 -m cohesive_evals.oracles` as the final option to
[grade_release.py](../tasks/driver/grade_release.py) or
[remainder/grade.py](../tasks/remainder/grade.py) to exercise the process boundary.
Substitute a trusted executable and its arguments to use another language. No shell
is involved. Run from the repository root or install the package for module resolution.
Omit the option for the in-process backend.

Malformed envelopes, incorrect scalar types, invalid statuses, timeouts and failed
processes are evaluator setup failures. They earn no behavioral result. The
[protocol](../../../cohesive_evals/oracles/protocol.py) checks structure. Qualify
the semantics of a new backend independently before scoring participants.
