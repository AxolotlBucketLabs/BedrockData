# EasyEdit compatibility data

BedrockData can build a review export for the pinned
[AxolotlBucketLabs/EasyEdit](https://github.com/AxolotlBucketLabs/EasyEdit)
and [Axolotl-PM](https://github.com/axolotl-pm/PocketMine-MP) revisions.
The [stable export](https://github.com/AxolotlBucketLabs/BedrockData/tree/easyedit)
is published and integrated through
[EasyEdit PR 1](https://github.com/AxolotlBucketLabs/EasyEdit/pull/1).
The default source now points to the BedrockData index.
See [ROADMAP.md](../ROADMAP.md) for the remaining work.

The published index is now available on `easyedit`. The former
`easyedit-v3.1` branch remains a compatibility mirror for older installations.
The publisher advances it after verifying the new index. Both branches retain
previously published version directories. Remove the legacy branch only after
clients using its URL have migrated.

## Sources and contract

The lock in `sources/easyedit/geyser-26.3-1.26.70.json` identifies Java 26.3,
BDS 1.26.70.3, the canonical Bedrock palette and the target commits. The server
reports block state version `1.21.60.33` for this target. The version is
distinct from the Minecraft game version.

The compiler checks the Geyser block mappings against the Java report and the
target palette. It projects BDS defaults onto that palette. Java items,
legacy IDs and nested block tags come from pinned inputs. The imported
`sources/easyedit/1.21.60.33` directory preserves the MIT-licensed upstream
snapshot for historical checks. Its original revision and checksums are
recorded in `source.json`. The candidate build reads versioned rules from
`sources/easyedit/rules` and does not read the historical snapshot. The
source lock pins the rules by checksum. Their provenance records the upstream
revision and source file checksums. The rules retain selected tile conventions,
rotation mappings, legacy entries and tag memberships. The compiler checks
palette membership and records omitted identifiers.
The resulting union preserves older EasyEdit tag membership where possible.
Review the reported memberships against current Java tag semantics.
The versioned rules also include renamed Java block and item aliases.
Item entries with the same Bedrock name and damage place the canonical Java
name last so the target plugin chooses it when decoding.
Attribution and source notices are in `integration/easyedit/NOTICE.md`.
The [source review](easyedit-sources.md) records license evidence and remaining
questions about underlying game data.

The consumer expects `dataRepo.json` and seven files for block conversion,
legacy conversion, items, defaults, manipulation and tags. The index contains
`latest`, an exact block state version entry and a cache version. Each URL
points into an immutable revision directory. Older index entries and their
files are retained when publishing.
The [data contract](easyedit-contract.md) describes the file shapes and
version selection.

The integration patches target the EasyEdit commit in the lock.
`canonical-tile-names.patch` registers the Bedrock banner and shulker box
names for tile preprocessing. `coherent-dataset.patch` loads and validates the entire
remote dataset before activating it. A failed download or invalid dataset
keeps the bundled data and its version together. `legacy-item-name.patch`
resolves the former Bedrock chain item name when the active dataset contains
the current name.

## Reproduce a review bundle

The preparation step needs Python 3, Java 25, PHP 8.4 with the target server's
extensions, Composer and Git. Install the pinned Axolotl-PM Composer dependencies
before preparing inputs. The Java server archive is used in a temporary
directory and is not included in the export.

The following PowerShell commands run from the BedrockData checkout. Use a new
working directory for each run. The paths passed to output options must not
already exist.

```powershell
$work = Join-Path $env:TEMP ("easyedit-review-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $work | Out-Null
$pm = Join-Path $work "pm"
$plugin = Join-Path $work "plugin"
$devtools = Join-Path $work "devtools"
$lock = "sources/easyedit/geyser-26.3-1.26.70.json"

git clone https://github.com/axolotl-pm/PocketMine-MP.git $pm
git -C $pm checkout 6f76778a7bed75ca75046d2f0c185bef1ed59ae9
composer install --working-dir=$pm --no-interaction --prefer-dist --no-scripts
git clone https://github.com/AxolotlBucketLabs/EasyEdit.git $plugin
git -C $plugin checkout f7f4b5c93c01976d5f61e90ab240a8c6318c2746
git -C $plugin apply (Join-Path (Get-Location) "integration/easyedit/canonical-tile-names.patch")
git -C $plugin apply (Join-Path (Get-Location) "integration/easyedit/coherent-dataset.patch")
git -C $plugin apply (Join-Path (Get-Location) "integration/easyedit/legacy-item-name.patch")
git clone https://github.com/AxolotlBucketLabs/DevTools.git $devtools
git -C $devtools checkout 950edd29601275212a9cca5b1f57d705c06b3dba
composer install --working-dir=$devtools --no-interaction --prefer-dist --no-scripts --no-plugins --ignore-platform-req=ext-webrtc

python scripts/easyedit/prepare_inputs.py --lock $lock --output "$work/inputs" --java java --axolotl-pm $pm
python scripts/easyedit/build_candidate.py --inputs "$work/inputs" --lock $lock --output "$work/candidate"
python scripts/easyedit/generate.py --source "$work/candidate" --allow-unverified --output "$work/export" --public-base-url https://example.org/easyedit
```

The example URL is a placeholder for local review. The generated bundle contains
`source.json` and reports under `reports/`. Run the build again into a second
directory and compare the files to check determinism. The review workflow also
performs this comparison.

## Test the target plugin

The target plugin tests use `AXOLOTL_PM_DIR`. The translation tests exercise
the actual target translators and the patched tile converters.

```powershell
$env:AXOLOTL_PM_DIR = $pm
New-Item -ItemType Directory -Force "$plugin/resources/repo" | Out-Null
Copy-Item "$work/export/*" "$plugin/resources/repo" -Recurse -Force
foreach ($test in @("conversion-data", "item-conversion", "repo-manifest", "offline-repo-version")) {
    php "$plugin/tests/$test.php"
}
php -d memory_limit=1G tests/easyedit/verify_dataset.php $pm $plugin "$work/candidate"
php -d memory_limit=1G tests/easyedit/verify_translations.php $pm $plugin "$work/candidate" "$work/inputs/geyser-blocks.json"
php -d memory_limit=1G tests/easyedit/verify_manipulation.php $pm $plugin "$work/candidate" "$work/inputs/palette.json"
php -d memory_limit=1G tests/easyedit/verify_compatibility_rules.php $pm $plugin "$work/candidate" sources/easyedit/rules/1.21.60.33.json sources/easyedit/rules/reverse-fallbacks-1.21.60.33.json sources/easyedit/rules/reverse-recoveries-1.21.60.33.json
php -d memory_limit=1G tests/easyedit/compare_reference.php $pm $plugin sources/easyedit/1.21.60.33 "$work/candidate" "$work/inputs/geyser-blocks.json" "$work/inputs/palette.json" "$work/reference-differences.json"
python scripts/easyedit/summarize_reference.py --report "$work/reference-differences.json" --output "$work/reference-summary.json"

php -d phar.readonly=0 "$devtools/bin/devtools.php" build "--project=$plugin" "--out=$work/phar" --json
```

## Review differences

The [comparison summary](easyedit-differential.json) records the pinned
reference and candidate hashes. The full report includes changed outputs and
failures for current Java states, the canonical Bedrock palette, legacy IDs,
items, rotation rules and tag membership. The review workflow uploads it as
an artifact and checks the generated summary against the committed copy.
Different outputs can reflect changed Java properties or loss of information.
The comparison does not establish in-world appearance.

The versioned reverse fallbacks select a valid current Java state when the
reference can decode a state and its Geyser mapping keeps the same Bedrock
name with one differing property. The compiler checks that condition and the
target test checks every fallback. These mappings can lose the recorded
property. The separate reverse recovery rules cover 61 additional states.
They preserve liquid levels and comparator properties where possible. They
also record explicit substitutions for unsupported growth, structure modes,
portal axes and block names. The target tests check every recovery. Review the
changed results before
approval. When updating the candidate, regenerate and review the summary before
running the migration check or creating an approval draft.

To test a local connection, obtain the Windows x64 executable from
[BedrockEngineeringSuite v0.10.0](https://github.com/NhanAZ/BedrockEngineeringSuite/releases/tag/v0.10.0).
The runner checks its SHA-256 and the PHAR's bundled files. Set `$suite` to
the executable's absolute path.

```powershell
python scripts/easyedit/verify_golem.py --server $pm --plugin $plugin --phar "$work/phar/EasyEdit.phar" --export "$work/export" --source "$work/candidate" --suite $suite --output "$work/golem"
```

The runner starts disposable servers bound to loopback, disables online
authentication only for those local servers, and uses Golem's `--auth none`
mode. It tests offline data, a local HTTP export and an incomplete remote
dataset. It reconnects in each mode and records results in `summary.json`.
It stops each server afterward. Golem observes protocol behavior and sends
stationary input. It cannot render the game or establish visual correctness.

The schematic check uses Golem to run EasyEdit commands on a disposable server.
It imports a fixture containing stairs, a chest and stone, then checks the
exported block order, orientation and chest contents after rotation, mirroring
and inverse transformations. Run it once for each data mode.

```powershell
foreach ($mode in @("offline", "online", "fallback")) {
    python scripts/easyedit/verify_schematics.py --server $pm --plugin $plugin --phar "$work/phar/EasyEdit.phar" --export "$work/export" --source "$work/candidate" --suite $suite --mode $mode --output "$work/schematics-$mode"
    if ($LASTEXITCODE -ne 0) { throw "Schematic check failed for $mode" }
}
```

The online mode uses a local HTTP index and the fallback mode serves an
incomplete dataset. Each run records its results in `summary.json`.
The test also round trips a fixture with a red bed, banners, a blue shulker
box and a potted dandelion. It verifies serialized schematic contents.
Visual appearance and in-world persistence still require a retail client.

## Record suite verification

Run the Golem connection and schematic checks against the same candidate,
patched plugin and PHAR. The runners verify the pinned suite executable, the
PHAR resources and the patched source files. Pass the candidate with
`--source` to both runners. The three schematic runs produce one
`summary.json` each.

```powershell
python scripts/easyedit/verify_golem.py --server $pm --plugin $plugin --phar "$work/phar/EasyEdit.phar" --export "$work/export" --source "$work/candidate" --suite $suite --output "$work/golem"
foreach ($mode in @("offline", "online", "fallback")) {
    python scripts/easyedit/verify_schematics.py --server $pm --plugin $plugin --phar "$work/phar/EasyEdit.phar" --export "$work/export" --source "$work/candidate" --suite $suite --mode $mode --output "$work/schematics-$mode"
    if ($LASTEXITCODE -ne 0) { throw "Schematic check failed for $mode" }
}
python scripts/easyedit/record_suite.py --source "$work/candidate" --golem "$work/golem/summary.json" --schematics "$work/schematics-offline/summary.json" "$work/schematics-online/summary.json" "$work/schematics-fallback/summary.json" --output "$work/suite-validation.json"
```

Review the recorded evidence before updating
[`easyedit-suite-validation.json`](easyedit-suite-validation.json).
The publication gate checks the candidate hash, target commits, patch hashes,
suite version and all three data modes. Golem verifies protocol behavior and
serialized schematic contents. It cannot render the game or establish in-world
persistence after a real player reconnects.

## Optional retail-client inspection

The interactive runner can start a disposable loopback server for additional
visual inspection. This is useful for the limitations that Golem cannot cover.

```powershell
python scripts/easyedit/manual_client.py --server $pm --plugin $plugin --phar "$work/phar/EasyEdit.phar" --export "$work/export" --output "$work/retail-offline" --mode offline
```

Join `127.0.0.1:19142` with the matching client. Grant operator access from
the server console. Load and paste the visual fixture, inspect the directional
blocks and containers, then rotate and mirror the clipboard. Save the world
and reconnect to check persistence. Repeat with `--mode online` and a new
output directory. Record any observations and failures separately. The runner
enables Xbox authentication by default and never requests a Microsoft password.

## Prepare an approval draft

```powershell
python scripts/easyedit/draft_review.py --source "$work/candidate" --output "$work/approval-draft.json"
```

The draft binds the candidate, integration patches, reference comparison and
suite evidence. Review the mapping differences and record the reviewer, scope,
limitations and reference review notes before copying the draft to
`sources/easyedit/approval.json`. The draft cannot be published while its
reference review is incomplete.

## Review and publication

Review `reports/blocks.json` and `reports/other.json` before promotion.
Reverse collisions use the Java state closest to its default, with a
deterministic tie break. This preserves the Bedrock state in the tested
round trip and can lose Java-only properties. The current candidate reports
28 legacy entries retained after an exact palette check, one
excluded rotation block and 134 inferred rotation blocks. The legacy fallback
states still need semantic review. Blocks without a rule require classification. Project-specific
tags and tile conventions beyond colors, flower pots and shulker boxes remain unverified.
The item coverage report also flags names absent from the BDS snapshot.
The current examples are `minecraft:light_block` and `minecraft:written_book`.

The publication workflow requires a reviewed `sources/easyedit/approval.json`.
The record must bind the candidate's `source.json` SHA-256 and all integration
patch hashes to the BedrockEngineeringSuite evidence. It must identify
the target commits, reviewer, scope and limitations. The suite covers connection,
reconnection, schematic transformations, serialized block entities and container
items. Visual appearance remains unverified.

The [review workflow](../.github/workflows/easyedit-review.yml) rebuilds the
candidate and runs the pinned PHP checks. On trusted `main`, adding a matching
approval enables publication. A manual run can also request publication.
The publisher stages immutable files, downloads and verifies indexed files,
then updates the root index. A failure before promotion leaves the previous
index available. No Microsoft credentials are needed.
The reviewed version directory also contains the checksum verified
`reports/blocks.json`, `reports/other.json`, `reports/reference.json` and
`reports/suite.json` files. The last two contain the comparison summary and
the recorded suite evidence.

The review workflow also tests the migration patch against a clean plugin
checkout using a synthetic local export. The test uses temporary review data
and never publishes it. The synthetic check does not establish runtime acceptance.

## Rollback

Keep the previous index and its immutable version directories. To roll back
an index promotion, restore the root index on
`easyedit`, verify it, and advance the legacy mirror if it still exists. Verify the index with
`scripts/easyedit/verify_published.py`. Keep the staged version directories
available for clients that already downloaded their URLs. For the plugin,
revert the migration commit to restore its previous submodule pin and
`data-source` default. Existing operator configuration remains unchanged.
For the first release, revert the plugin migration before removing any index.

After publication, clone the published branch and use
`scripts/easyedit/prepare_integration.py` with the pinned plugin checkout,
the approved candidate and the approval record. It verifies the published
head and provenance and writes a patch containing the submodule pin, default
source change and the three plugin fixes. It does not modify the supplied
checkout. Apply and test the patch in the EasyEdit repository only after
review. Existing operator configuration remains unchanged.

```powershell
python scripts/easyedit/prepare_integration.py --plugin $plugin --published "$work/published" --source "$work/candidate" --approval sources/easyedit/approval.json --output "$work/easyedit-migration.patch"
```

## Local verification record

The pinned target passed the four EasyEdit tests and the generated-data checks
for 35,723 Java states, 17,832 distinct Bedrock states, 716 tile state round trips and
19,636 palette states with manipulation rules. A DevTools 4.3.0 PHAR was built
and loaded on Axolotl-PM 5.53.0 for Bedrock 1.26.70. Golem v0.10.0, protocol
2259, joined and reconnected in all three local modes. One earlier run
encountered a Golem batch decoding error. The runner retries that specific
error up to twice and records the attempt count.
The measured candidate hashes and results are recorded in
[`easyedit-validation.json`](easyedit-validation.json).

The [published commit](https://github.com/AxolotlBucketLabs/BedrockData/tree/c955513c4c81e1a85aa2da00587845381cc465f8)
was verified through its public URLs. A disposable server using the migrated
plugin's default URL cached all seven files with matching checksums.
BedrockEngineeringSuite joined and reconnected. The merged EasyEdit build
and PHP quality workflows passed.

The schematic checks exercise offline, online and fallback modes. The
historical archives passed representative checks using the corresponding
pinned server libraries. The historical audit also records round trip
differences and errors. These results do not establish full historical
compatibility.

No retail Minecraft client was available for visual inspection. In-world
schematic appearance, container contents after reconnect, historical behavior,
preview versions and unclassified tile behavior still require verification.
The published default covers the pinned stable version. Existing operator
configuration remains unchanged. To opt in, set `data-source` to
`https://raw.githubusercontent.com/AxolotlBucketLabs/BedrockData/easyedit/dataRepo.json`
and enable `download-data` in the existing configuration, then restart the server.
Historical versions are not in the published index. Operators who need them
can retain their previous data source.

## Historical data

The [inventory](../sources/easyedit/history/inventory.json) records the eleven
historical versions in the original index and their upstream commits. Nine
archives contain all seven files and the MIT license. The versions
`1.19.70.15` and `1.18.10.1` lack a local block tag file and license at their
tagged commits. The original index points to another version for those tags.
Their data remains blocked until the license and intended file provenance
are established.

The archives are local inputs with checksums for both the archive and each
file. They do not require the original repository at build time. Run
`python scripts/easyedit/history.py verify` to check them. The
`check-target` command also loads every available archive through the pinned
EasyEdit translator constructors. It checks representative stone and stair
round trips, bed color, diamond conversion, stair tags and manipulation cycles.
These checks use the current pinned target.

The [historical verification workflow](../.github/workflows/easyedit-history.yml)
also loads each archive with a pinned server library whose block state version
matches the archive. It runs representative checks and audits legacy and item
round trips and default-state rotation cycles. The
[recorded results](easyedit-history-validation.json) include differences and
errors from the diagnostic audit. Legacy round trips are not all exact.
No live historical server or historical client was tested.

To repeat the library checks, use the patched plugin checkout described above.
The preparation step fetches the pinned server revisions and installs their
Composer dependencies for library testing.

```powershell
python scripts/easyedit/verify_historical.py --prepare --servers "$work/historical-servers" --plugin $plugin --output "$work/history-validation.json"
```

To stage a historical version, create
`sources/easyedit/history/reviews.json` with schema version 1 and a
`versions` object. Each version requires its `archiveSha256`, the tested
`targets` with full `axolotlPm` and `easyEdit` commits, a `reviewer`,
`evidence`, `limitations` and true checks for `forward`, `reverse`,
`legacy`, `items`, `manipulation`, `tags` and `blockEntities`.
Record behavior and URL verification against the corresponding target before
adding a review. Publication verifies every indexed public URL and checksum.
No historical review is currently approved.

## Collection coverage

After a successful trusted BedrockData collection workflow, the read only
review workflow compares the collected stable version with the pinned source
lock. A match runs candidate generation and the target checks. A mismatch
reports the coverage gap and leaves the last verified export unchanged.
Preview versions remain outside the approved scope. The workflow summary
lists the pinned targets and historical inventory.
The release check also compares the pinned Geyser and Java versions with
their latest releases. A newer Java release requires a compatibility review
before changing the lock. Candidate reports show mapping gaps and collisions.
