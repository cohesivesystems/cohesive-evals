# Stage 3 · Cumulative substitution calibration

## Matched design

Each of four [stage 2 blocks](../calibration/README.md) contributes one
passing submission per stack. Packet preparation checks the
hash of that exact final before staging it for a new GPT-6.2 Sol session.
There is no conversation carryover. The starting source can repeat across
blocks. The independent unit here is a fresh author session conditioned on
a starter. Four runs do not represent four independent application designs.

The common host adds fields for the switch time, assignment interval and
history. The business rules and example come from the
substitution requirement. The README identifies the third vehicle.
The controller uses the stage 2 instructions with the stage number updated,
the same offline images and shell, and the same balanced order. Each stack
appears once per position. Two authors may run at once. Each gets its own
database, a 45-minute limit and 60,000 uncached input plus output tokens.
The database and build commands are available to all stacks. Authors never
receive the reference changes, grading histories or grader feedback.

## Observations

The first requested build saves the source before compilation. This is a
measurement of the first build attempt, which can follow private reasoning
and inspection. Only a change after that point is visible as a revision.
The final is sealed when the session ends. Both are submitted to
the independent grader. A byte-identical final within a
session reuses its draft grade. Every other attempted implementation gets a fresh copy
of the original packet, a rebuild and an isolated PostgreSQL instance.
An earlier slot can be graded while later authors work in other containers.

Each checkpoint that starts is evaluated on the 35 fixed histories and
35 corresponding variants. Variants change identifiers, swap V and W,
preserve X, scale units threefold, and shift booking and exchange times
by −317 minutes. This also exercises negative UTC minutes. These repeated
inputs do not increase the session count. A restart kills the process
but preserves the database. Compare replies, loads, search and history
after each step except for the two inherited lost-acknowledgement probes,
where the first observation follows restart.

Report the first divergence per history. Combine both variants and all
histories for one obligation into one verdict. A reproduced failure of
a prerequisite masks a later check only if all its observed divergences
match that failed input prefix and fields before the history ends.
Report strict passes, raw outcomes, prerequisite-aware credit and loss of
previously passing checks separately. A masked check earns no preservation
credit. An observed failure of an inherited check counts as a regression.

During grading we encountered a pre-edit build and a lazy initialization
exception. We added two classifications after observing these cases.
A first build that exactly matches the preceding submission is recorded
as unchanged. It remains in the denominator of scheduled first-check
passes and contributes no attempted implementation or repair. Every
final is graded, including a final following a pre-edit build.

A failed compilation is a build outcome. The original host can print
ready before application initialization. After an unexpected exit, a
fresh-database replay of Reset and the first Create must reproduce a
type initialization exception for a startup classification. Other
unexplained exits stop grading for investigation. Neither build nor
startup failures are attributed to individual business rules. A repair
means an attempted but nonpassing first checkpoint became a strict pass. Report changed
checkpoints separately, including revisions to passing code.

## Verification

The local verifier checked each starter against the prior passing submission,
reconciled controller usage and first-build hashes, counted physical additions
and removals against that starter, and reconstructed grades from recorded
divergences. Both checkpoints have source hashes in the published scores.
The evaluation code, reference implementations, participant source, packets
and raw logs are retained locally.

The exploratory post-check measure subtracts cumulative charged tokens at
the first usage notification following the recorded draft hash from the
session total. It includes verification, editing and final explanation.
A notification can cover several commands. This measure was added during
the run and cannot isolate repair time.
