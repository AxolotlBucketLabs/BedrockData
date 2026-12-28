# Stable compatibility review

The [comparison summary](easyedit-differential.json) covers the pinned target
and the same block state version from EasyEdit-Data. The
[suite record](easyedit-suite-validation.json) covers the exact candidate and
integration patches. The published release scope is the pinned stable target.

The comparison found no lost outputs among states the reference could decode.
Both implementations could not decode 5,032 palette states. Of the 3,859 changed
reverse outputs, 2,362 include a facing property change. The 2,121 intentional
fallbacks can discard a property, including facing on hanging signs. The 61
recoveries preserve current Java values where possible. Some recoveries clamp
growth or substitute a structure mode, portal axis or block name. These
substitutions can change appearance or behavior.

Forward differences often involve connection or corner properties. The comparison
also records 216 changed legacy outputs and differences in item names. The
177 changed tag groups include 11 removed memberships. Those removed names
are absent from the target palette. The generated tags retain applicable
memberships and use the pinned Java tag mappings.

BedrockEngineeringSuite verified connection, reconnection, schematic import
and export, transformations and serialized container data in offline, online
and fallback modes. It does not render the game. Visual appearance and
in-world persistence remain unverified. Historical library checks found legacy
round trip differences and errors. Historical publication and preview support
remain unapproved. See the [historical record](easyedit-history-validation.json)
and [source review](easyedit-sources.md) for additional limitations.
