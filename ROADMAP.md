# BedrockData roadmap

## Goal

Provide the conversion data used by [AxolotlBucketLabs/EasyEdit](https://github.com/AxolotlBucketLabs/EasyEdit) from BedrockData. The first milestone is a verified stable version that the plugin can use both online and from its bundled resources. The longer-term goal is to retire the plugin's dependency on [platz1de/EasyEdit-Data](https://github.com/platz1de/EasyEdit-Data) across the versions we commit to support.

The compatibility export is a separate output. The existing BDS snapshots remain available to other consumers. Java mappings and project-specific rules will have their own recorded sources.

## Current progress

The pinned stable candidate builds reproducibly and passes the local
translation, manipulation and Golem connection checks described in
[the compatibility guide](docs/easyedit.md). The stable export is published on
[`easyedit-v3.1`](https://github.com/AxolotlBucketLabs/BedrockData/tree/easyedit-v3.1)
and integrated through [EasyEdit PR 1](https://github.com/AxolotlBucketLabs/EasyEdit/pull/1).
The [runtime comparison](docs/easyedit-differential.json) records differences
against the same-version reference, 2,121 intentional reverse fallbacks and
61 documented reverse recoveries.
BedrockEngineeringSuite verifies protocol and serialized schematic behavior.
Retail-client visual inspection, unresolved mappings and historical behavior
remain open. The EasyEdit default now uses the stable BedrockData index. The historical inventory
contains nine pinned archives and two blocked versions.

## Compatibility scope

- Start with the Axolotl-PM revision pinned by [EasyEdit's quality workflow](https://github.com/AxolotlBucketLabs/EasyEdit/blob/main/.github/workflows/quality.yml). Record its actual block state version and choose a matching Java and Bedrock mapping set.
- Preserve the [`format-v3.1` contract](https://github.com/platz1de/EasyEdit-Data/blob/format-v3.1/README.md) for the initial integration. EasyEdit reads `dataRepo.json` and seven data files from `resources/repo` or their indexed URLs.
- Support stable releases first. Publish preview or historical versions only when their mappings and state versions have been verified. Track unsupported versions explicitly.
- A successful build or valid JSON alone does not establish conversion compatibility. Test the generated files with the target plugin and server.

## 1. Establish the contract and prove feasibility

- [x] Record the EasyEdit, Axolotl-PM and reference data revisions used for the first target.
- [x] Document the shapes and runtime expectations of the seven files in [the data contract](docs/easyedit-contract.md).
- [x] Inspect the target plugin's data loading, translators, tile conversion and tags. Record version selection, fallback and offline behavior.
- [ ] Check the availability and redistribution terms of each mapping source. Review the EasyEdit-Data generator and patches for reusable code, preserving applicable notices and attribution.
- [x] Build and test representative block and entity conversions with the pinned translators. The schematic fixture also verifies serialized tile and item data.

The milestone is complete when the target version, inputs and known gaps are recorded and the prototype demonstrates the mapping approach. Resolve missing source coverage before committing to a full export for that version.

## 2. Make inputs reproducible

- [ ] Record immutable source revisions, download checksums, licenses and the Java and Bedrock versions for each mapping set.
- [x] Use the BDS snapshot for observed Bedrock defaults and identifiers. Use pinned Geyser mappings and Java data for cross-edition mappings, legacy IDs and Java tags where applicable.
- [ ] Keep version-specific patches with a reason and a test for each exception. Record which values come from BDS, upstream mappings or local rules.
- [x] Cache or fetch verified inputs without relying on moving branches during generation. Do not redistribute the Java client or other restricted inputs without permission.
- [x] Make generation deterministic and emit a provenance manifest with input and output checksums and the generator revision.

Run generation twice from the same inputs and compare output bytes. Fail on checksum mismatches or missing required inputs.

## 3. Generate the compatibility files

Implement the generator under `scripts/easyedit/`. Add focused tests and schemas or validators where they enforce the consumer contract.

- [x] Generate `bedrock-defaults.json` from observed block defaults. Convert values to the strings expected by EasyEdit and report missing defaults.
- [x] Generate `item-conversion-map.json` from the pinned item mappings. Verify names and damage values, including multiple Java items sharing a Bedrock name. Do not treat a network runtime ID as damage.
- [x] Generate `legacy-conversion-map.json` from Java numeric IDs and metadata using the target Bedrock mappings.
- [x] Generate both block conversion files. Handle property renames, additions, removals, value remaps, defaults, conditional mappings and `tile_extra`.
- [x] Define how reverse mappings handle collisions and information loss. Report unmapped states and distinguish intentional fallbacks from errors.
- [x] Generate `manipulation-data.json` for `rotate`, `flip-x`, `flip-y` and `flip-z`. Reuse verified rules where permitted and record blocks without rules.
- [x] Generate `block-tags.json` from the selected tag sources and mappings. Resolve nested tags, detect cycles, remove duplicates and retain applicable project-specific tags.

Validate every file against the target consumer. Compare with EasyEdit-Data only where versions match, and review differences by behavior as well as by JSON structure. Record coverage and unresolved exceptions for each version.

## 4. Publish an index and versioned data

- [x] Generate `dataRepo.json` with a cache version, `latest`, exact block state version keys and URLs for all seven files. Obtain the state version from the target server's data contract.
- [x] Publish a generated `easyedit-v3.1` branch with the index and seven files at its root for use as the `resources/repo` submodule. Include provenance and license notices with the export.
- [x] Give each published data revision versioned URLs. Keep older URLs available when the branch advances and avoid replacing published bytes under the same revision.
- [x] Upload the data files before updating the rolling index. Download and verify every indexed file before promoting the index and branch. Change the cache version when the indexed data changes.
- [x] Keep stable and preview selection explicit. The pinned candidate contains only the stable version.

Verify that a clean checkout can read the bundled files and that the target plugin can download the same data through the index. Test exact-version selection and fallback separately.

## 5. Integrate with AxolotlBucketLabs/EasyEdit

- [x] Change `resources/repo` in `.gitmodules` to BedrockData and pin a verified export commit. Update the submodule branch setting to `easyedit-v3.1`.
- [x] Change the default `data-source` to the published BedrockData index after it is available. Preserve operator configuration and document how existing installations can opt in.
- [x] Run `tests/conversion-data.php`, `tests/item-conversion.php`, `tests/repo-manifest.php` and `tests/offline-repo-version.php` with the pinned Axolotl-PM checkout.
- [x] Add behavior tests for both block conversion directions, tile data, legacy IDs, item damage, rotation, mirroring and tag lookup. Test representative states and documented exceptions.
- [x] Test unavailable URLs and invalid data. Update the plugin to fall back to a coherent bundled dataset.
- [x] Build the PHAR with DevTools and verify its bundled resources. Run schematic import and export on a disposable Axolotl-PM server with downloads enabled and disabled.
- [x] Before switching the default, connect BedrockEngineeringSuite to the disposable server. Verify reconnection, schematic rotation and mirroring, serialized block entities and container items in all data modes. Record the suite and server versions and remaining visual limitations.
- [x] Update the plugin documentation and CI to use the verified source. Remove obsolete links to the former data repository after migration.

Promote the plugin change only after the bundled and online paths pass against the same target revision and the recorded suite evidence matches. Existing tests cover selected cases, so record any remaining runtime gaps.

## 6. Automate and expand coverage

- [x] Add fixture-based generator tests to pull request CI. Keep these tests independent of Microsoft credentials and publishing permissions.
- [x] Run export generation after BDS snapshot validation in the trusted publication workflow. Keep token files and credentials outside exports, logs and artifacts.
- [x] Stage and validate the compatibility export before promotion. If it fails, retain the last verified EasyEdit index and report the failure. Preserve independent BDS snapshot publication where possible.
- [x] Add a version coverage report showing source revisions, mapping gaps and supported server revisions. Track new Geyser and Java data releases before updating pins.
- [x] Inventory historical versions in the existing index. Record pinned commits and checksums for available MIT licensed archives. Keep versions with missing files or license information blocked.
- [ ] Verify historical behavior against the corresponding server revisions and publish only separately reviewed versions.
- [ ] Evaluate preview mappings separately. Publish them only after the same checks pass for their target state version.
- [ ] Retire the old dependency once the supported version range and rollback procedure are documented and verified.

## Completion criteria

The initial stable integration is ready when EasyEdit can use the new index and bundled data, the target server passes conversion tests, and the published files can be reproduced from recorded inputs. Full replacement also requires verified coverage of the agreed historical versions and no remaining runtime or build dependency on EasyEdit-Data.

Keep the previous verified export commit and index available for rollback. Document unsupported mappings and versions in the release notes before expanding the default source.
