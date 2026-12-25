#!/bin/sh
# Run from the disposable npm build after compiling the inherited model.
set -eu
revision=ef8d8df51cf39002108fabf671d4a4a289a86e17
archive=${ALCHEMY_ARCHIVE:-source.tar.gz}
if [ -z "${ALCHEMY_ARCHIVE:-}" ]; then
  gh api "repos/alchemy-run/alchemy/tarball/$revision" > "$archive"
fi
echo "a87aab82646e7f24b3e9a56fc91ea7977459589c51289f061ec02cca1b60f4fe  $archive" | shasum -a 256 -c -
for package in alchemy domain effect-cluster; do
  prefix=alchemy-run-alchemy-ef8d8df/packages/$package
  tar -xzf "$archive" --strip-components=1 "$prefix/src" "$prefix/package.json"
  target=node_modules/@alchemy.run/$package
  if [ "$package" = alchemy ]; then target=node_modules/alchemy; fi
  # Never allow stale compiled files in the release package to satisfy imports.
  mv "$target/lib" "$package-release-lib"
  node --input-type=module - "$package" "$target" <<'JS'
import fs from "node:fs";
const [, , name, target] = process.argv;
const manifest = JSON.parse(fs.readFileSync("packages/" + name + "/package.json"));
manifest.exports = manifest.publishConfig.exports;
fs.writeFileSync(target + "/package.json", JSON.stringify(manifest));
JS
  cat > "packages/$package/tsconfig.json" <<CONFIG
{"compilerOptions":{"module":"NodeNext","target":"ES2023","rewriteRelativeImportExtensions":true,
 "noCheck":true,"rootDir":"src","outDir":"../../$target/lib"},"include":["src/**/*.ts"]}
CONFIG
  node_modules/.bin/tsc -p "packages/$package"
done
echo "Alchemy runtime source $revision"
