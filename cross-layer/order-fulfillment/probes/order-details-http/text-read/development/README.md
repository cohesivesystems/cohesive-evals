# Text acquisition development captures

These exploratory captures selected the implementation. The [main report](../README.md) uses fresh SDK exports from published commits for its comparisons.

The first [three](first/inputs.json) [acquisition](second/inputs.json) [profiles](third/inputs.json) identified opening the prepared reader as the largest timed step. The original [SDK overlay](sdk.patch.gz) includes a trailing blank context line removed from the final patch. The baseline was rerun after that cleanup to match the published digest. To replay the development profiles, decompress the overlay over `text-read/sdk.patch` in a scratch checkout and call `delivery.summarize_text_read` with this directory, the matrix source directory and the control matrix.

The three exploratory clients below each used one SDK process and one retained session. Each ran 36 rounds with four 128-page blocks per mode. The numbers are median block loop times per returned row, with per-field clocks disabled. All modes checked the same synthetic page contents. They measured about 1,372 B/page by the median block process delta.

| Experiment | Measured ns/row | Decision |
| --- | --- | --- |
| [Acquisition methods](methods/row-loop.json.gz) | reader 529, stream 442, length plus stream 442, synchronous getter 410 | Keep a length check. The synchronous getter can block if the field spans receives. |
| [Production guards](guards/row-loop.json.gz) | reader 440, always-async stream 419 | Keep type, size and encoding checks. |
| [Completion paths](completion/row-loop.json.gz) | reader 366, always-async stream 351, inline stream 316 | Handle completed reads inline and finish pending or partial reads asynchronously. |

Each experiment directory contains the emitted `inputs.json`, a compressed SDK development diff against `94685fae`, a client diff on top of the [row-loop client](../../row-loop/profile.patch) and the original counters. The development SDK diff already includes row clocks. The first experiment assumes the exact fixture encoding and length and is unsuitable for production. The other two used an early placement of the encoding check on the reader. The published code checks once per runtime binding. Only the pinned benchmark results enter the main report.
