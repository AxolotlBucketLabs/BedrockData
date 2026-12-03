## Axolotl-PM agent guidance

Use the [AxolotlBucketLabs skill](https://github.com/AxolotlBucketLabs/axolotl-bucket-labs/blob/main/SKILL.md) for AxolotlBucketLabs repository maintenance and Axolotl-PM or PocketMine-MP plugin, virion, and PHP library work. Read its [writing style](https://github.com/AxolotlBucketLabs/axolotl-bucket-labs/blob/main/references/writing-style.md) before writing human-facing prose.

Write natural, complete sentences. Do not use em dash or en dash punctuation or semicolons in prose. Avoid unnecessary `Label: content` phrasing. Use Markdown inline code for technical names and paths.

## BedrockData instructions

- Keep generated Bedrock data reproducible and include its source version and checksums.
- Never store or use a Microsoft account password for BDS login. Use `BEDROCKDATA_MICROSOFT_REFRESH_TOKEN` as a repository Actions secret and rotate it only from the trusted `main` workflow.
- Keep refreshed token files in the runner's temporary directory. Never print them or include them in uploaded artifacts.
- Store the secret-writer GitHub App private key as a repository Actions secret. Scope the app installation to `BedrockData` with only the `Secrets: write` permission needed for token rotation.
- If Microsoft rejects or revokes the refresh token, stop collection and require a new device-code sign-in. Do not attempt password-based recovery.
