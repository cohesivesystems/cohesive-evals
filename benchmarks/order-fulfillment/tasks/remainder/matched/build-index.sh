#!/bin/sh
# Use an immutable SDK archive for both the deployment compiler and the release host.
set -eu
sdk=$1
out=$2
revision=c370ac8086cbda3fd013252869e261f4fbc1dcc9
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out/pinned"
out=$(cd "$out" && pwd)
git -C "$sdk" archive -o "$out/pinned/sdk.tar" "$revision" lean rust
tar xf "$out/pinned/sdk.tar" -C "$out/pinned" lean
cd "$out/pinned/lean"
cp "$here/../lean-rust/Candidate.lean" Examples/EvalOrder.lean
cp "$here/../lean-rust/Shipping.lean" Examples/Shipping.lean
lake build Examples.Shipping
# Keep Shipping.lean as the basename to preserve source locations in the program digest.
for module in Examples/Shipping.lean "$here/Indexed.lean"; do
    name=Candidate
    if [ "$module" = "$here/Indexed.lean" ]; then name=Indexed; fi
    lake env lean -DwarningAsError=true "$module" > "$out/pinned/$name.json"
    python3.13 -B - "$out/pinned/$name" <<'PY'
"""Frame the exact Lean model like prepare.py."""
from pathlib import Path
import hashlib
import sys

base = Path(sys.argv[1])
model = base.with_suffix(".json").read_bytes().strip()
digest = hashlib.sha256(model).hexdigest().encode()
base.with_suffix(".cohesive").write_bytes(b'{"sha256":"' + digest + b'","model":' + model + b'}')
PY
done
sh "$here/build-linux.sh" "$out/pinned" "$out"
cp "$out/pinned/Indexed.cohesive" "$out/lean-rust/"
