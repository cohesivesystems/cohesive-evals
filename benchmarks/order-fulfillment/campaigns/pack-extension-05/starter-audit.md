# Where the pack-extension gap comes from

[Issue #318](https://github.com/cohesivesystems/cohesive-evals/issues/318) · [Comparison](README.md) · [Per trial](starter-usage.csv) · [Per file](starter-files.csv) · [Audit code](../../tasks/pack-extension/starter_audit.py)

**Start with the domain file.** Four of five Cohesive authors printed the entire application in a single command. All five went back to the domain declarations. The backend was read once per author. The database mappings were read repeatedly but never changed. Reducing the cost of locating transitions looks more promising than adding another host wrapper.

## Where the tokens went

The audit covers all five passing application patches per stack, including work saved at cutoff. Cohesive uses the current run. The other stacks use their original runs. Values are medians, computed independently.

| Stack | Input before first edit | Remaining input | Output | Charged | Production source bytes returned before edit | Production files changed | Net production LOC |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cohesive | 29,025 | 13,217 | 10,385 | 54,530 | 79,361 | 5 | +125 |
| Native Alchemy | 23,693 | 18,286 | 11,857 | 57,404 | 21,993 | 3 | +108 |
| Conventional C# | 11,596 | 8,706 | 7,465 | 28,263 | 28,608 | 5 | +79 |
| Raw SQL Alchemy | 10,084 | 6,564 | 5,443 | 21,347 | 16,522 | 2 | +73 |

Across five attempts Cohesive used 154,369 more charged tokens than raw SQL Alchemy. The difference comprised 107,047 uncached input tokens before the first logged production edit (69%), 27,896 remaining uncached input tokens (18%) and 19,426 output tokens (13%). Moving the boundary one usage update later gives 70% for the first component. Against conventional C#, pre-edit input accounts for 77% of the total difference.

That first component also includes the task, API discovery, tests, documentation and environment inspection. The controller can report a tool completion before reporting usage for the call that launched it. For example, a 55,858-byte Cohesive read was followed by updates of 103 and 8,171 uncached tokens. Per-command billing cannot be inferred from proximity. The [discovery intervals](discovery.csv) overlap the pre-edit window and must not be added to it.

## Which files drew attention?

Totals over the five Cohesive sessions before the first production edit. Repeated bytes match source lines already returned in that same session.

| Starter file | Returned bytes | Repeated bytes | Authors changing file | Total net LOC |
|---|---:|---:|---:|---:|
| FulfillmentDomain.cs | 186,775 | 83,560 | 5 | +102 |
| FulfillmentBackend.cs | 53,765 | 0 | 5 | +199 |
| FulfillmentQueries.cs | 35,294 | 10,084 | 2 | +13 |
| FulfillmentPostgresMappings.cs | 30,312 | 13,472 | 0 | 0 |
| Program.cs | 16,295 | 0 | 5 | +27 |
| Other starter files | 56,731 | 0 | 4 (Contracts.cs) | +6 |
| New ExtendPackProcess.cs | 0 | 0 | 5 | +274 |

Of 379,172 matched source bytes, 107,116 (28%) were repeats. The domain file contributed 78% of those repeats. It combines entity shapes, order transitions, reservation creation, inventory transitions and a separate fulfillment process. A large shell result can be truncated before model consumption, so a repeated read may recover missing context. Repeat 4 inspected selected files and used the fewest charged tokens, 42,969. One observation cannot establish the effect of that strategy.

## Passing code side by side

Cohesive repeat 1 and raw SQL repeat 3 had the median production LOC for their respective stacks. These excerpts omit unrelated lines. Both implementations stop at a second reservation match and return a refusal for ambiguous orders.

**Raw SQL Alchemy, +73 production lines.** The route explicitly manages the transaction. The command locks the order, then reads and locks the reservation rows.

```ts
const { rows: reservations } = await connection.query<Reservation>(
  "SELECT id, sku, quantity FROM reservations WHERE order_id=$1 LIMIT 2 FOR UPDATE", [id]);
if (!reservations.length) return { status: 409, code: "NoReservation" };
if (reservations.length > 1) return { status: 409, code: "AmbiguousReservation" };
```

**Cohesive, +125 production lines.** A relation projection selects the ID, SKU and quantity. The reusable process query wraps it in a bounded match. All five authors set the byte cap to `long.MaxValue`.

```csharp
public ProcessQuery<string, QueryMatch<PackReservation>> ReservationForOrder { get; } =
    ProcessQuery.Match(queries.PackReservations, new("1"), maximumBytes: long.MaxValue);

// Inside Process.Atomic, after reading the order
var reservation = await process.Query(ReservationForOrder, id);
if (reservation.IsAmbiguous)
    return new ExtendPackResult(ExtendPackOutcome.AmbiguousReservation, null);
if (reservation.Row == null)
    return new ExtendPackResult(ExtendPackOutcome.NoReservation, null);
```

The stock invariant explains why simply reusing the original reserve operation is tricky. With two already reserved, three extra units and a per-order limit of four, a check against the increment alone would succeed. The final quantity of five must fail. Raw SQL checks both limits at the update.

```ts
const debit = await connection.query(
  "UPDATE inventory SET available=available-$2 WHERE sku=$1 AND available >= $2 AND max_per_order >= $3",
  [sku, targetQuantity - quantity, targetQuantity]);
if (debit.rowCount !== 1) return { status: 409, code: "StockUnavailable" };
```

Cohesive puts the two checks in a stock transition, invokes it with a typed refusal and uses strict transitions for the other two writes. A strict refusal rolls back the stock debit.

```csharp
var extension = new PackExtension(quantity);
var reserved = await process.TryTransition(domain.InventoryTransitions.ReservePackDifference, reservation.Row.Sku, extension);
if (!reserved)
    return new ExtendPackResult(ExtendPackOutcome.StockUnavailable, null);

await process.Transition(domain.ReservationTransitions.ExtendPack, reservation.Row.Id, extension);
await process.Transition(domain.OrderTransitions.ExtendPack, id, extension);
```

Both handlers verify the caller and read fresh inventory after commit. The C# handler also checks the host identity, grant, partition and query reference. The raw handler explicitly handles transaction rollback and connection release. These are different responsibilities even where the observed HTTP results match.

## Which abstractions look worthwhile?

| Responsibility | Cohesive median | Raw SQL median | Cohesive total | Raw SQL total |
|---|---:|---:|---:|---:|
| Command, types, queries and domain rules | 80 | 36 | 395 | 177 |
| Host, route, transaction wiring and migration | 45 | 37 | 226 | 191 |
| All production changes | 125 | 73 | 621 | 368 |

The command group accounted for 218 of the 253 additional lines (86%) under this classification. This is a manual grouping. Counting the entire new TypeScript module as command code would misclassify the embedded HTTP handler. C# declarations and formatting also contribute to the gap. LOC describes the changes a reader encounters and cannot establish comprehension.

1. **Test a smaller reading surface first.** Split the 342-line domain file along the existing entity, transition and process boundaries. Keep declarations, SDK, test fixture and prompt identical. Explicitly measure wildcard reads, pre-edit input and repeated bytes. File splitting alone may fail if authors keep printing every file. Compare a short file index independently before combining the two changes.
2. **Prototype a typed reservation lookup.** Let a relation projection declare a bounded match in one place, with an explicit projection byte budget and a generated reference usable by authorization. Preserve missing and ambiguous outcomes and tenant filtering. Avoid a task-specific stock helper. The final quantity and increment are different business inputs.
3. **Test a smaller HTTP mapping change separately.** The three MapAtomicPost submissions each enumerate four conflict mappings. A grouped mapping accepting a typed error selector could reduce repetition while retaining exhaustive outcome checks. The two manual handlers consume a typed process result containing the SKU. A success projection that receives this result could let them use MapAtomicPost and still read fresh stock by SKU. The total host difference averaged seven lines per attempt, so this alone is unlikely to close the LOC gap.

## Reproduction and limits

From the repository root, with the private pack-297 and atomic-current evidence and raw sessions available, run the following commands. No model sessions or database restores are needed.

```sh
tasks=benchmarks/order-fulfillment/tasks
export PYTHONPATH="$PWD:$tasks/driver:benchmarks/sdk-discovery:$tasks/pack-extension"
python3.13 "$tasks/pack-extension/starter_audit.py"
python3.13 -m unittest discover -s "$tasks/pack-extension"
```

The audit checks the dispatched starter hashes, graded patch hashes, 38 passing observations, production patch replay, net LOC and usage totals. The first edit is a manually reviewed one-based completion event in the private trace. It includes shell writes followed by a failed build in the same command. Input includes uncached tokens from usage updates strictly before this event. The next update is reported separately for sensitivity and is already included in remaining input. Output counts all generated tokens.

The source measure matches consecutive literal lines totaling at least 100 UTF-8 bytes in each shell result against the original production files. Longer blocks take precedence on overlaps. Whitespace changes, prefixed search results and short fragments can escape detection. The counts describe recorded shell results before any model-side truncation. Zero matched repeats means none detected by this method. The audit excludes test files from production source bytes and LOC.

For C#, host LOC includes FulfillmentBackend.cs and Program.cs. Other production changes count toward the command. For TypeScript, nonblank command lines of extend-pack.ts by repeat were 1–5 and 24–55, 1–33, 1–36, 1–33 and 1–38. The remainder plus server.ts count toward the host. Imports count with their enclosing block. The comparison uses historical controls, one task, one model and five attempts per stack.
