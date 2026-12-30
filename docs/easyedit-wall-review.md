# Reviewing wall connection rules

The published EasyEdit dataset contains wall connection states whose rules can
pass cycle checks while moving individual directions incorrectly. The review
tool checks each palette permutation and prepares a separate corrected candidate.
It leaves the published `easyedit` index and the original candidate unchanged.

## Prepare and check a candidate

After building the original candidate and preparing the pinned palette, run
the following commands with the target server and plugin checkouts.

```powershell
python scripts/easyedit/prepare_wall_candidate.py `
  --source C:/review/first --palette C:/review/inputs/palette.json `
  --output C:/review/wall-candidate
php -d memory_limit=1G tests/easyedit/verify_manipulation.php `
  C:/review/pm C:/review/plugin C:/review/wall-candidate `
  C:/review/inputs/palette.json --wall-semantics
```

The candidate records the original manifest, palette and tool checksums under
`postProcessing`. Its `reports/other.json` includes the changed block names.
The review workflow builds and checks this candidate and uploads it as the
`easyedit-wall-review-candidate` artifact.

The directional check covers blocks with all four `wall_connection_type`
properties. It checks clockwise rotation and horizontal flips against each
palette state using the target EasyEdit translator. Other block families and
world neighbor updates need separate checks.

## Publication

The wall candidate is unapproved. Before publishing it, repeat the reference
comparison and BedrockEngineeringSuite checks for that exact candidate, review
the differences and create matching approval evidence. The existing workflow
continues to publish only the separately approved original candidate. Updating
the published index requires an explicit change to the publication workflow and
its approval records.

The first review of the pinned stable dataset checked 38 blocks with wall
connection properties and identified 12 whose rules needed changes. The corrected
rules passed the target translator's palette and directional checks. This does
not verify rendering or in-world persistence with a retail client.
