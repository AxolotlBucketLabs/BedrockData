# Reviewing Java block states across versions

EasyEdit uses the [published data contract](easyedit-contract.md) for Java and
Bedrock conversion. The Java bridge helps review older Java schematics against a
target version. It produces review files without changing the published
`easyedit` branch or the plugin's runtime data.

## Inputs

Generate `reports/blocks.json` for each Java version using that version's server
data generator. The [input preparation script](../scripts/easyedit/prepare_inputs.py)
already produces `java-report.json` for the pinned target. Use matching reports
and verify their versions before running the bridge.

Optional inputs include a source-to-target `blockstates` diff from
[ViaVersion Mappings](https://github.com/ViaVersion/Mappings/tree/main/mappings/diff),
the target version's `blocks/data.json` from the
[mcmeta summary branch](https://github.com/misode/mcmeta/tree/summary/blocks),
and `data/blocks_debug.json` from a matching
[Geyser mappings release](https://github.com/GeyserMC/mappings-generator/releases).
Pin the mcmeta commit for the target version. The moving `summary` branch can
refer to a different release. Review the licenses and provenance of inputs
before redistributing derived data.

## Run a review

The following paths are examples. Supply the actual version labels and files
for the versions being reviewed.

```powershell
python scripts/easyedit/java_bridge.py `
  --source-report C:/review/source/blocks.json --source-version 26.3 `
  --target-report C:/review/target/blocks.json --target-version 26.4 `
  --via-diff C:/review/mapping-26.3to26.4.json `
  --mcmeta-target C:/review/mcmeta-blocks.json `
  --target-geyser C:/review/blocks_debug.json `
  --output C:/review/summary.json --mappings C:/review/states.json
```

The summary records input checksums and counts. The optional state file maps
each source state to a target state. When a matching Geyser mapping is supplied,
it also records the corresponding Bedrock identifier and state where available.
The script does not verify the supplied version labels or the diff direction.
Check those against the source revisions during review.

## Interpret the results

- `exact` means the state string remains unchanged and has no detected collision.
- `mapped` means the target state differs. New properties use the target default
  when no value is supplied.
- `lossy` identifies dropped properties, material substitutions or multiple
  source states converging on one target state. Review these individually.
- `unsupported` means the rule explicitly leaves the state unmapped or the
  target block or state is missing.

ViaVersion rules support selectors, property renames, value remaps and
whole-word material substitutions. Other registry mappings are outside this
tool's scope. Without a diff, only same-name states are considered. The mcmeta
comparison checks property domains and defaults, not every valid combination.
The Geyser join checks that a mapping exists, without proving visual equivalence.

Use `--strict` to return a failure after writing the reports when losses,
unsupported states, mcmeta differences or missing supplied Geyser mappings are
found. Without it, a successful exit means the review files were generated.
Review orientation, connected blocks and block entities with the existing
EasyEdit validation workflow before publishing any changed dataset. State
validity alone cannot establish in-world behavior.
