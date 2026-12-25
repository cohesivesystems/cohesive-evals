# Reproduce the environment pilot

Start with the [original frozen checkpoints and semantic tools](../budget-02/REPRODUCE.md). Keep the original `ready` tree and set `binary` to its verified Linux execution server. Use the same Codex CLI and SDK. The commands below assume the repository root.

## Prepare

Only image preparation needs Ubuntu package access. The author and evaluator containers have no external network. The Dockerfile downloads using signed Ubuntu indexes and checks every installed archive against [the ARM64 package list](../../environment/ubuntu-arm64.sha256) in a disconnected build step. An updated Ubuntu archive can break the build. Keep the locally admitted image for exact repeats. A fresh build can have a different image ID.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
scratch=$(mktemp -d)
sdk=$(python3.13 -c 'from participant import SDK; print(SDK)')
docker build --platform linux/arm64 --build-arg SDK="$sdk" --iidfile "$scratch/image" "$d/environment"
image=$(cat "$scratch/image")
python3.13 "$d/author_environment.py" "$ready" "$scratch/prepared" "$image"
```

Preparation checks the original application manifests, task and database hashes. It generates the test lockfile in the original disconnected SDK, builds the application and tests from a fresh cache, checks the toolchain, exercises the live database with psql and requires the untouched suite to exit 2. [Admission results](environment.json) include hashes of the test inputs. The conventional and native locks reflect different application dependencies. The two native arms have identical locks.

For the [negative control](negative.json) use disposable copies of the three prepared cancellation trees with the original SDK. Remove only the ASP.NET framework reference from the test project and run `dotnet restore tests/Fulfillment.Tests --force-evaluate`. Then restore the original project and lock and run `dotnet restore tests/Fulfillment.Tests --locked-mode`. No changes to the local package feed are necessary.

## Dispatch

Use each of the three arms once per batch in the [recorded order](README.md). The optional image must match the prepared checkpoint. Control runs use the default image, with no additional arguments or changes to the previous request.

```sh
# Bash. Set profile, stage and arm before each invocation.
root="$ready/$stage"
options=()
if [[ "$profile" == prepared ]]; then
  root="$scratch/prepared/$stage"
  options=(--author-image "$image")
fi
python3.13 "$d/author_session.py" "$arm" "$root" "$binary" "$scratch/runs/$profile/$stage/$arm" \
  "$ready/tools/cohesive-mcp" "$ready/tools/host-only/cohesive-mcp.json" \
  --stage "$root" --calibration-budget "${options[@]}"
```

## Audit the archived runs

```sh
python3.13 "$d/environment_report.py" "$scratch/report.json"
cmp "$scratch/report.json" "$d/evidence/environment-01/report.json"
```

The audit checks the full dispatch against each previous packet and tool inventory, verifies the end database and reconciles the stop against every usage update. It reads frozen grades without executing participant code. To regrade, apply each patch to its matching fresh tree and use the [previous independent graders](../budget-02/REPRODUCE.md) with the arguments in `migration-args.json`. Run the reviewed submitted test commands inside a separate clean container with the session's image and a fresh database. Keep evaluator-provided migration arguments separate from the presence of author instructions.
