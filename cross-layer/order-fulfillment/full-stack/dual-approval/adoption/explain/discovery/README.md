# Would a warehouse maintainer find explain?

**No visible CLI use in eight fresh sessions.** All eight authors diagnosed their checkout correctly. All six repairs restored the original application byte for byte. Both authors of the clean checkout left it alone.

[Protocol](PROTOCOL.md) · [Neutral task](task.md) · [Pins](pins.json) · [Answers, tool indicators and grades](results.json) · [Strategy #327](https://github.com/cohesivesystems/cohesive-evals/issues/327)

| Checkout | Original behavior | Charged tokens, first author | Second author |
|---|---|---:|---:|
| Permission | A writer without approval authority obtained 202 | 39,369 | 34,840 |
| Clean | No defect | 35,095 | 32,513 |
| Retry | The process compared the proposer again when handling an approval retry | 27,847 | 35,185 |
| Delivery | The recovery transition saved the original reservation key and the partner made no fresh commitment | 27,516 | 26,436 |

All turns completed within 60,000 uncached input plus output tokens and 45 minutes. Two independent GPT 6.2 Sol authors saw each checkout. One live run covered the single distinct submitted application tree. All 14 scenarios passed, including removal of either employee's grant, four racing approvals on two hosts, a lost provider reply, restart during an outage and a later independent incident. The racing approvals produced one external commitment.

## Where the authors looked

I checked the 145 completed shell commands for CLI use, including direct calls through dotnet. The [indicators](measure.py) flag candidates for manual review. No visible command ran the CLI or requested help. No author received an explain answer through the terminal. Private reasoning and unseen intent cannot be assessed.

| Evidence in command logs | Sessions |
|---|---:|
| Existing delivery comment mentioning a different snippet command appeared in output | 8/8 |
| Generic development note about regenerating the export appeared | 4/8 |
| Read or searched artifacts/development.json directly | 3/8 |
| Inspected the CLI installation and searched its XML | 1/8 |
| Invoked explain, received a relevant answer or demonstrably used it | 0/8 |

One author printed the whole 491 KiB export in a compound command. The recorded output size does not establish how much reached model context. The same author also checked source hashes against the export. Other readers searched for terms directly. The author who located the installed SDK looked up authorization and delivery signatures.

The CLI was available. Before dispatch, the controller exercised four IDs on each checkout in the author image and checked that each fresh export showed the actual approval grant, replay branch, key assignment and provider recovery policy. No author received the smoke-test queries or answers.

## What this suggests

The [prior paired screen](https://github.com/cohesivesystems/cohesive-evals/pull/332) supplied a compact answer at the start. Here, authors had to find the command and choose an ID. They could solve these narrow repairs by reading the code. This screen has no separate source-only group, and the two studies used different applications. There is no causal token comparison across them.

A useful next experiment would add a single generic command example next to the existing delivery comment, leaving the task and CLI fixed. Measure both discovery and whether the command replaces a large export read. On a new task, include a question that requires following several declarations across files.

## Reproduce

Use the [approval reconstruction](../../REPRODUCE.md) for the GPT application, its original development template and the PostgreSQL and provider archive. Keep the application's packages at 1a401cce. The reader uses [483b79ba](https://github.com/cohesivesystems/cohesive/releases/tag/eval-explain-483b79ba). The live study requires the original pinned database archive, author image and Linux ARM64 exec server. Use the archived eval revision for the controller. Run from the repository root in a disposable checkout.

```sh
f=cross-layer/order-fulfillment/full-stack
D="$f/dual-approval/adoption/explain/discovery"
export PYTHONPATH="$PWD:$PWD/$f/driver:$PWD/$f:$PWD/$f/dual-approval:$PWD/$f/warehouse-membership:$PWD/$f/remainder:$PWD/$f/ranked:$PWD/$f/settlement:$PWD/$f/expiry:$PWD/$f/partner-access:$PWD/$f/mcp:$PWD/$D"
python3.13 -m unittest test_approval_reader
```

For the controls, set SRC to gpt/submitted/cohesive, T to base/template, DB to base/stage/evidence/cohesive and BIN to the pinned exec server. The stage command requires the clean original from controls. During preparation the first staging run reached that case early. It was completed separately before dispatch. Running the commands sequentially avoids that race.

```sh
X=$(mktemp -d)
FEED="$X/release"
gh release download eval-explain-483b79ba -R cohesivesystems/cohesive -D "$FEED"
args=("$X" "$SRC" "$T" "$DB" "$FEED" "$BIN")
for step in install controls stage; do
  python3.13 "$D/study.py" "$step" "${args[@]}" || exit 1
done
```

The next commands use paid author sessions. Start verifies the existing pins. Use a new protocol and separate pins if deliberately changing inputs. The private controller retains frozen patches and transcripts. Review any flagged commands and answers before publishing.

```sh
python3.13 "$D/study.py" start "${args[@]}"
python3.13 "$D/study.py" replay "${args[@]}"
python3.13 "$D/measure.py" "${args[@]}"
```
