# BedrockData

[![Collect Bedrock data](https://github.com/AxolotlBucketLabs/BedrockData/actions/workflows/update.yml/badge.svg)](https://github.com/AxolotlBucketLabs/BedrockData/actions/workflows/update.yml) [![Discord](https://img.shields.io/discord/1568295845374206052?label=Discord&logo=discord&logoColor=white&color=5865F2)](https://discord.gg/Pk4FrNvHnM)

BedrockData collects versioned data from Minecraft Bedrock Dedicated Server for server implementations and tools such as Customies. Each snapshot keeps its source version, download checksum, and raw BDS documentation so consumers can trace where a value came from.

The collector targets the latest Windows stable and preview builds. It saves BDS generated documentation, API metadata, and vanilla data modules. A BDS Script API add-on exports block state definitions, block and item types, item tags and component type identifiers, and entity types. Gophertunnel can collect the network registry when BDS accepts the client identity.

## Automatic updates

GitHub Actions checks the Bedrock-OSS BDS version index daily. When a stable or preview build changes, it downloads the official server archive, checks its SHA-1 against the version index, collects and validates the data, and publishes it to the `latest` branch. That branch keeps one current stable snapshot and one current preview snapshot. A new channel version also gets its own GitHub Release. Stable versions are regular releases, and preview versions are prereleases. Rebuilding the same version refreshes the branch without creating a duplicate release. If the network registry is unavailable, other collected data is retained and the registry is retried after seven days.

The workflow does not store Microsoft account credentials or require repository secrets. Current BDS builds may require an authenticated identity for NetherNet registry connections. In that case the manifest records the registry as unavailable. The registry dumper has an optional `--auth` mode for a local interactive collection, but scheduled Actions do not use it.

## Data layout

The `latest` branch contains `catalog/versions.json` and the current snapshots at `data/versions/stable/<version>/` and `data/versions/preview/<version>/`. Each snapshot contains raw BDS documentation, normalized vanilla modules, Script API data when available, and a manifest with source and collection metadata. A successful network capture also contains registry output and the Customies item data export.

Each versioned release includes a ZIP archive of that snapshot and a SHA-256 checksum file. Release tags use `stable-<version>` and `preview-<version>`. The `main` branch contains the collector, schemas, and workflow source.

The version index and snapshot manifest describe their formats in `schemas/`. The `docs/source-coverage.md` file records which parts of the referenced data projects are covered and which still need adapters.

## Current scope

This is an early collection foundation, not yet a drop-in replacement for the referenced projects. Creative inventory, recipes, protocol enums, complete block permutations, upgrade mappings, and several gameplay datasets remain uncollected or unverified. See `docs/source-coverage.md` for measured coverage and gaps.

See `docs/source-coverage.md` before treating a dataset as complete for a consumer.

The [EasyEdit compatibility guide](docs/easyedit.md) describes the reproducible
review export, integration patches and BedrockEngineeringSuite checks. The
default EasyEdit source remains unchanged until the reviewed export is published.
