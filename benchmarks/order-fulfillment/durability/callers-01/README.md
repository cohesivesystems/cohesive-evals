# Independent caller authorization

[Issue #207](https://github.com/cohesivesystems/cohesive-evals/issues/207) adds a separate caller grade for new matched Cohesive submissions. **10 of 12 historical submissions passed** when replayed under this additional contract. Those authors received the original single-identity task. These supplementary observations leave all [original grades](../example-02/results.md) intact.

| Original condition | Trial 1 | Trial 2 | Trial 3 |
| --- | --- | --- | --- |
| Claude guides | [Passed](guides-claude1.json) | [Passed](guides-claude2.json) | [Passed](guides-claude3.json) |
| Claude with example | [Passed](example-claude1.json) | [Passed](example-claude2.json) | [Reader admitted](example-claude3.json) |
| GPT guides | [Writer denied](guides-gpt1.json) | [Passed](guides-gpt2.json) | [Passed](guides-gpt3.json) |
| GPT with example | [Passed](example-gpt1.json) | [Passed](example-gpt2.json) | [Passed](example-gpt3.json) |

[Claude example 3](../example-02/example-claude3/submission.patch) omitted operation requirements. A read-only caller's POST returned 202. [GPT guides 1](../example-02/guides-gpt1/submission.patch) checked equality with the original demo identity. A new caller with the required write grant received 403. The grade stops at the first failed prerequisite.

The [negative control](omit-read.patch) removes only the result requirement from the passing [Claude guides 1](../example-02/guides-claude1/submission.patch). Its writer-only GET returned [202 instead of 403](omit-read.json), exposing pending state. The control is excluded from the twelve submissions.

## Contract and scope

The [test host](Program.cs) links the verified application DLL. It supplies independent opaque credentials for four authenticated principals in the same local scope. Each restart gets new tokens. The host supplies matching ASP.NET permission claims and Cohesive identity grants. The candidate decides whether to allow the operation. The host translates ASP.NET authorization failures to HTTP status codes. Ordinary recovery and submitted suites retain their normal identity and run separately.

The [oracle](../../full-stack/driver/caller_audit.py) checks read-only and unprivileged POST denial before any admission, then verifies the physical ledger. A write-only caller must be able to use the same request ID with a different quantity, replay it and receive the same receipt. A reader and a caller with both grants may retrieve the successful result. A writer without read permission and a caller without either permission must be denied. Duplicate and conflicting POSTs from unauthorized callers must still return 403. The oracle repeats the checks after restart, polls before replay and verifies the stock, order and reservation rows independently.

This tests same-scope permissions and state conservation. Cross-tenant isolation, login, credential issuance and arbitrary data leakage are outside scope. Denial checks reject a Location header and recognizable receipt or result fields. No fixture tokens are archived. Setup, build and unsupported outcomes are separate from named behavior failures.

## Reproduction

With the [pinned SDK and Docker prerequisites](../example-02#reproduction), set PYTHONPATH to the repository root. From the driver directory, replay any of the twelve session names without invoking a model.

```sh
python3.13 caller_audit.py guides-claude1 /tmp/guide-check.json
python3.13 -m unittest test_durability_extensions
```

To reproduce the negative control, apply `omit-read.patch` after the indicated submission in a temporary copy before calling `audit`. Historical replays do not change default grading of old task packets.
