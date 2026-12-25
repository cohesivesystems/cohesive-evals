# Stage 2 calibration method

The application change is [partial delivery](../contract.md#stage-2--author-request).
Each stack uses a single reviewed stage 1 lineage from [reference qualification](../QUALIFICATION.md).
Every trial starts fresh. The template and SDK environment are part of the treatment.

## Inputs

[author.py](author.py) checks the reference input hashes against the retained
qualification, takes only stage 1 sources, pins compiler images and mounts
a local PostgreSQL database visible only from the corresponding disconnected
container. The C# applications use direct references to the offline binaries
from the qualified builds. The shared Node image contains the TypeScript
toolchain and Alchemy dependencies. Only one source file is editable. Both
hosts use the same JSON protocol and snapshot boundary as qualification.

One seeded permutation rotates through four blocks. Two adjacent sessions
can run concurrently, so position means scheduled slot within a block.
Each condition has each position once. A session has 45 minutes and 60,000
uncached input plus output tokens, enforced at usage notifications.
The model is GPT-6.2 Sol. No effort override was requested. No agent
has access to the oracle or to another participant's files.

The first ./check saves a copy before invoking the compiler and prints its
hash. [report.py](report.py) compares that hash with the retained draft,
replays token accounting from private events and checks the immutable
packet files. This checkpoint is the first requested build, which may
follow inspection or manual reasoning. The author can exercise the
application locally and edit again. All results are sealed before hidden
grading. No independent grader feedback is returned to an author.

## Grading

[grade.py](grade.py) rebuilds just the application source against an untouched
copy of its starter in a disconnected temporary container. Each distinct
checkpoint gets a fresh PostgreSQL instance. A byte-identical final reuses
the draft result for that slot. The driver exercises each of the 22 fixed
histories twice, once as qualified and once with shifted windows, different
IDs, swapped vehicles and scaled quantities. These are 44 schedules for 19
obligations per checkpoint. The second instance checks sensitivity to inputs,
not an independent sample of applications. Restarts destroy process memory
and keep the committed database.

Every observed response and full snapshot is compared with the independent
model except for deliberately lost acknowledgements. Each schedule stops
at the first discrepancy. Repeated prerequisite failures that block the
probe are marked masked when the same failing prefix and fields were
observed for a missing prerequisite. Other discrepancies remain observable
failures for review. Compile failures have a separate build status. Protocol
and fixture errors interrupt grading and cannot earn behavioral credit.
The four clean references and two targeted failures (reject partial receipts,
release a reused vehicle after replay) were checked through this grading path.

Added and removed physical lines use Python SequenceMatcher without popular
line suppression. Each contiguous non-equal opcode counts as one region.
Report gross tokens and cached input separately from charged effort. Identical
solutions and repeated starters constrain inference. Do not pool the
language pairs or interpret trial differences as framework effects.

## Offline replay

Run `python3.13 calibration/report.py` from the Load Lifecycle directory.
This validates checkpoint hashes, archived outcomes and token arithmetic.
Fresh authoring requires isolated runtime images, original qualification
builds, a matching execution server, a fresh workspace and a separately
authorized cohort. The raw event logs and private workspaces are excluded.
