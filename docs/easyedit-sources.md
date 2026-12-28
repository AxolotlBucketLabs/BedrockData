# EasyEdit source review

The source lock records the exact input versions and checksums. The export
includes [source notices](../integration/easyedit/NOTICE.md) and the MIT license
for the selected EasyEdit compatibility rules.

| Input | License evidence and use |
| --- | --- |
| EasyEdit-Data | The pinned snapshot includes an MIT license. Selected rules retain its attribution. The candidate generator reads the local rules and does not fetch the original repository. |
| Geyser mappings | The [mapping repository](https://github.com/GeyserMC/mappings) and [generator](https://github.com/GeyserMC/mappings-generator) identify their data as MIT. The export includes the Geyser notice. |
| PrismarineJS legacy IDs | The [pinned README](https://github.com/PrismarineJS/minecraft-data/blob/0472b895985a7be903a86dfd8ce814c1edb8d8d2/README.md) identifies MIT and notes wiki sources. It contains no separate copyright notice. Review the provenance of individual entries if those terms change. |
| Bedrock palette | The [pinned palette repository](https://github.com/axolotl-pm/BedrockData/tree/f02aa5bd4d07417e04e51f51ab0f21a7b6785263) includes CC0. |
| Java reports and BDS snapshot | The build generates Java reports locally and reads identifiers and defaults from the BDS snapshot. It does not redistribute the Java server archive. Review the applicable [Minecraft terms](https://www.minecraft.net/en-us/eula) and [usage guidelines](https://www.minecraft.net/en-us/usage-guidelines) before public distribution. The upstream project licenses alone do not establish permission for all underlying game data. |

The current review records the available license evidence. It does not establish
legal clearance for every underlying game value. The [Minecraft EULA](https://www.minecraft.net/en-us/eula)
restricts distribution of game content. This export contains derived identifiers,
properties and mapping data. It excludes game binaries and assets. Whether every
underlying value is covered by the source licenses remains unverified.
