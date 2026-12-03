# Source coverage

This table tracks data observed in the current snapshots published on the `latest` branch. A project being listed does not mean its full data set has been reproduced.

| Dataset or project | Current evidence | Remaining work |
| --- | --- | --- |
| BDS generated documentation | Stable `1.26.66.1` contains 2,287 generated documentation files and 2,154 JSON schemas. Preview `1.26.70.26` contains 2,422 documentation files and 2,285 schemas. API metadata is retained when emitted by BDS. | Compare generated sections and schema history against `bedrock-apis/bds-docs`. |
| BDS vanilla data modules | Stable `1.26.66.1` exports 12 modules with 3,487 records. Preview `1.26.70.26` exports 12 modules with 3,539 records. Both include blocks, items, entities, biomes, features, enchantments, and effects. Each export keeps the source module hash and raw records. | Add version-to-version change summaries and dataset-specific schemas. |
| BDS Script API data | Stable `1.26.66.1` returned 161 block state definitions, 1,480 block types with default states, 1,623 item types with tags and component type identifiers, and 129 entity types. Preview `1.26.70.26` returned 163 block state definitions, 1,507 block types, 1,651 item types, and 131 entity types. | Enumerate full block state permutations and inspect detailed component values where the API exposes them. Compare field by field with other projects. |
| Gophertunnel network registry | No authenticated registry snapshot is available yet. Stable BDS reports NetherNet error code 37 for an anonymous client identity. Preview reports protocol 2259, while Gophertunnel `v1.63.0` supports protocol 2225. | Sign in through the registry dumper's local `--auth` flow for stable, then verify item entries, custom blocks, and actor identifier export. Update Gophertunnel or add an evidence-backed preview protocol adapter. The scheduled workflow currently does not authenticate. |
| Customies | The raw export builder exists, but no current snapshot has an authenticated registry from which to produce Customies item data. | Capture the registry and compare its exported fields with Customies' component registration needs. Keep raw NBT separate from inferred component meanings. |
| `tecton-mc/BedrockData` | The Script API collector overlaps with its block state, block type, item type, and entity type collection approach. No field-level comparison has been completed. | Compare output shapes and verify whether it records more block permutation or component details. |
| `SerenityJS/bedrock-data` | The Script API collector overlaps with its type registry coverage. No field-level comparison has been completed. | Compare output shapes and add any missing supported fields. |
| `bedrock-apis/bds-docs` | BDS generated documentation is retained as raw source material. | Compare coverage, TypeScript declarations, generated formats, and update behavior. |
| `helix-bedrock/helix-data` | The current snapshots do not contain its broad gameplay, behavior pack, collision, recipe, or creative inventory datasets. | Add focused BDS source adapters and compare each normalized data family. |
| `pmmp/BedrockData` | Vanilla modules and Script API type registries cover a subset of its item, block, entity, and biome identifiers. | Add and compare creative inventory, recipes, enums, item tags, upgrade mappings, sound IDs, and other PMMP datasets. |

## Collection boundaries

The BDS version index discovers stable and preview builds and their official download metadata. The collector verifies the downloaded server archive against its SHA-1 value before starting BDS. Generated docs, vanilla modules, and Script API data are separate datasets with source metadata. The Script API collector uses BDS content logs as a local transport, so it does not require `@minecraft/server-net` or a player login.

The Gophertunnel network capture reads server-provided game data and the `AvailableActorIdentifiers` packet. Current BDS requires a trusted NetherNet client identity, so an unauthenticated capture is recorded as unavailable. Workflow runs do not use Microsoft credentials. Registry output, Script API observations, generated documentation, and inferred meanings must remain distinguishable. Missing or unavailable data is retried after seven days.
