# EasyEdit data contract

The pinned EasyEdit revision reads `dataRepo.json` and seven JSON files.
The data uses Java block names for forward conversion and Bedrock block names
for reverse conversion. The following examples describe the consumer format.
The [compatibility guide](easyedit.md) records the pinned revisions and tests.

| File | Shape and use |
| --- | --- |
| `java-to-bedrock.json` | Maps a Java block name to a translator definition. An empty array represents an unchanged block such as `minecraft:stone`. A definition can rename the block or its properties, add or remove properties and remap values. |
| `bedrock-to-java.json` | Maps a Bedrock block name to a translator definition in the other direction. It can include defaults for Java properties that Bedrock cannot represent. Reverse collisions can lose Java-only properties. |
| `legacy-conversion-map.json` | Maps a numeric block ID and metadata key such as `1:0` to a block state string. The legacy schematic reader uses these entries to interpret old numeric IDs. |
| `item-conversion-map.json` | Maps a Java item name to an object with a Bedrock `name` and integer `damage`. Several Java items may share a Bedrock name with different damage values. |
| `bedrock-defaults.json` | Maps a Bedrock block name to an object of property names and string values. The block parser uses these values when a state string omits properties. |
| `manipulation-data.json` | Maps a Bedrock block name to rules for `rotate`, `flip-x`, `flip-y` and `flip-z`. Each rule maps property names to value remaps. The reserved `__rename` entry renames properties. |
| `block-tags.json` | Maps a tag name such as `stairs` to a list of block identifiers. The plugin uses these lists for tag-based block selection. |

## Block definitions

`SimpleStateTranslator` reads fields including `name`, `additions`,
`removals`, `renames`, `remaps`, `defaults` and `values`. Property
values use the string representation understood by `BlockParser`.
`MultiStateTranslator` uses an ordered `identifier` list and a nested
`mapping` object to choose a definition from property values. A `def`
entry can supply a fallback. The compiler validates both directions against
the pinned Java mapping and Bedrock palette.

Tile conversion can require additional data before the Bedrock state is
stripped of Java properties. The `tile_extra` field records those properties
for the tile converter. The integration patch registers the canonical banner
and shulker box names used by the target palette. Unclassified tile behavior
remains subject to review.

## Index and selection

The index has a string `version` for cache invalidation, a `latest` entry and
entries keyed by the four-component block state version. Each entry contains
the integer `state-version` and URLs for all seven files. The state version
is distinct from the Minecraft game version.

The patched plugin selects the exact server state version when present and
otherwise selects `latest`. It logs when it uses a different version.
The plugin validates the downloaded dataset as a unit before activating it.
If a download or validation fails, it retains the bundled dataset and its
version. An unknown server version can still require conversion review.
