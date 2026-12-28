<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\ItemConvertor;
use platz1de\EasyEdit\convert\TileConvertor;
use platz1de\EasyEdit\convert\block\BlockRotationTranslator;
use platz1de\EasyEdit\convert\block\BlockStateTranslator;
use platz1de\EasyEdit\convert\block\MultiStateTranslator;
use platz1de\EasyEdit\convert\block\SimpleStateTranslator;
use platz1de\EasyEdit\utils\BlockParser;
use pocketmine\data\bedrock\block\BlockStateData;
use pocketmine\data\bedrock\item\SavedItemData;
use pocketmine\nbt\tag\ByteTag;
use pocketmine\nbt\tag\CompoundTag;
use pocketmine\nbt\tag\IntTag;
use pocketmine\nbt\tag\Tag;

if ($argc !== 8) {
    fwrite(STDERR, "Usage: php compare_reference.php <Axolotl-PM> <EasyEdit> <reference> <candidate> <geyser> <palette> <new-report>\n");
    exit(2);
}

[, $server, $plugin, $reference, $candidate, $geyserPath, $palettePath, $output] = $argv;
require $server . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($plugin): void {
    $file = $plugin . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});

function readJson(string $path): array
{
    return json_decode(file_get_contents($path), true, 512, JSON_THROW_ON_ERROR);
}

function stateValue(BlockStateData $state): array
{
    $properties = [];
    foreach ($state->getStates() as $key => $tag) {
        $properties[$key] = [get_class($tag), $tag->getValue()];
    }
    ksort($properties);
    return [$state->getName(), $properties];
}

function tagValue(?Tag $tag): mixed
{
    if ($tag === null) {
        return null;
    }
    $value = $tag->getValue();
    if (is_array($value)) {
        if (!array_is_list($value)) {
            ksort($value);
        }
        $value = array_map(static fn($child) => $child instanceof Tag ? tagValue($child) : $child, $value);
    }
    return [get_class($tag), $value];
}

function translators(array $entries): array
{
    $result = [];
    foreach ($entries as $name => $entry) {
        $result[$name] = isset($entry['identifier']) ? new MultiStateTranslator($entry) : new SimpleStateTranslator($entry);
    }
    return $result;
}

function forwardValue(array $translators, BlockStateData $state): array
{
    $translator = $translators[$state->getName()] ?? throw new RuntimeException('No block translator');
    $translated = $translator->translate($translator->applyDefaults($state, true));
    $tile = TileConvertor::preprocessTileState($translated);
    return [stateValue($translator->removeTileData($translated)), tagValue($tile)];
}

function reverseValue(array $translators, BlockStateData $state): array
{
    $translator = $translators[$state->getName()] ?? throw new RuntimeException('No block translator');
    return stateValue($translator->applyDefaults($translator->translate($state), true));
}

function attempt(callable $operation): array
{
    try {
        return ['value' => $operation()];
    } catch (Throwable $error) {
        return ['error' => $error->getMessage()];
    }
}

function compareValue(array &$section, string $key, array $before, array $after): void
{
    $status = match (true) {
        isset($before['error']) && isset($after['error']) => 'unsupported',
        isset($before['error']) => 'added',
        isset($after['error']) => 'lost',
        $before['value'] === $after['value'] => 'same',
        default => 'changed',
    };
    ++$section['counts'][$status];
    if ($status === 'changed' || $status === 'lost') {
        $section['differences'][$key] = ['reference' => $before, 'candidate' => $after];
    }
}

function section(): array
{
    return ['counts' => array_fill_keys(['same', 'changed', 'lost', 'added', 'unsupported'], 0), 'differences' => []];
}

$metadata = readJson($candidate . '/source.json');
$referenceMetadata = readJson($reference . '/source.json');
if ($metadata['stateVersion'] !== $referenceMetadata['stateVersion']
    || hash_file('sha256', $geyserPath) !== $metadata['sourceLock']['sha256']['geyserBlocks']
    || hash_file('sha256', $palettePath) !== $metadata['sourceLock']['sha256']['palette']) {
    throw new RuntimeException('Inputs do not match the candidate lock or reference version');
}
foreach ([$reference => $referenceMetadata, $candidate => $metadata] as $directory => $manifest) {
    foreach ($manifest['files'] as $name => $hash) {
        if (hash_file('sha256', $directory . '/' . $name) !== $hash) {
            throw new RuntimeException("Checksum mismatch for $name");
        }
    }
}
$version = $metadata['stateVersionInt'];
TileConvertor::load($version);
$forward = $reverse = $rotation = $legacy = $itemForward = $itemReverse = section();
$oldForward = translators(readJson($reference . '/java-to-bedrock.json'));
$newForward = translators(readJson($candidate . '/java-to-bedrock.json'));
$oldReverse = translators(readJson($reference . '/bedrock-to-java.json'));
$newReverse = translators(readJson($candidate . '/bedrock-to-java.json'));

foreach (array_keys(readJson($geyserPath)) as $java) {
    $state = BlockParser::fromStateString($java, $version);
    compareValue($forward, $java, attempt(static fn() => forwardValue($oldForward, $state)),
        attempt(static fn() => forwardValue($newForward, $state)));
}

$palette = readJson($palettePath)['blocks'];
$oldRules = readJson($reference . '/manipulation-data.json');
$newRules = readJson($candidate . '/manipulation-data.json');
$oldRotations = $newRotations = [];
foreach (array_intersect_key($oldRules, $newRules) as $name => $rules) {
    $oldRotations[$name] = new BlockRotationTranslator($rules);
    $newRotations[$name] = new BlockRotationTranslator($newRules[$name]);
}
foreach ($palette as $block) {
    $tags = [];
    foreach ($block['states'] as $key => $value) {
        $tags[$key] = match (true) {
            is_bool($value) => new ByteTag((int) $value),
            is_int($value) => new IntTag($value),
            default => BlockParser::tagFromStringValue($value),
        };
    }
    $state = new BlockStateData($block['name'], $tags, $version);
    $key = BlockParser::toStateString($state);
    compareValue($reverse, $key, attempt(static fn() => reverseValue($oldReverse, $state)),
        attempt(static fn() => reverseValue($newReverse, $state)));
    $name = $block['name'];
    if (isset($oldRotations[$name])) {
        foreach (['rotate', 'flipX', 'flipY', 'flipZ'] as $method) {
            compareValue($rotation, "$key/$method",
                attempt(static fn() => stateValue($oldRotations[$name]->$method($state))),
                attempt(static fn() => stateValue($newRotations[$name]->$method($state))));
        }
    }
}

$oldLegacy = readJson($reference . '/legacy-conversion-map.json');
$newLegacy = readJson($candidate . '/legacy-conversion-map.json');
foreach (array_unique(array_merge(array_keys($oldLegacy), array_keys($newLegacy))) as $id) {
    $value = static fn(array $map) => stateValue(BlockParser::fromStateString(
        $map[$id] ?? throw new RuntimeException('No legacy entry'), $version));
    compareValue($legacy, $id, attempt(static fn() => $value($oldLegacy)), attempt(static fn() => $value($newLegacy)));
}

$oldItems = readJson($reference . '/item-conversion-map.json');
$newItems = readJson($candidate . '/item-conversion-map.json');
$javaItems = array_unique(array_merge(array_keys($oldItems), array_keys($newItems)));
$bedrockItems = [];
foreach (array_merge(array_values($oldItems), array_values($newItems)) as $item) {
    $bedrockItems[$item['name'] . ':' . $item['damage']] = [$item['name'], $item['damage']];
}
$itemResults = [];
foreach ([$reference, $candidate] as $directory) {
    ItemConvertor::loadResourceData(file_get_contents($directory . '/item-conversion-map.json'));
    $results = ['forward' => [], 'reverse' => []];
    foreach ($javaItems as $name) {
        $results['forward'][$name] = attempt(static function () use ($name) {
            $item = ItemConvertor::convertItemBedrock(CompoundTag::create()->setString('id', $name));
            return $item === null ? throw new RuntimeException('No item mapping') : tagValue($item);
        });
    }
    foreach ($bedrockItems as $key => [$name, $damage]) {
        $results['reverse'][$key] = attempt(static function () use ($name, $damage) {
            $item = ItemConvertor::convertItemJava((new SavedItemData($name, $damage))->toNbt());
            return $item === null ? throw new RuntimeException('No item mapping') : tagValue($item);
        });
    }
    $itemResults[] = $results;
}
foreach ($javaItems as $name) {
    compareValue($itemForward, $name, $itemResults[0]['forward'][$name], $itemResults[1]['forward'][$name]);
}
foreach (array_keys($bedrockItems) as $key) {
    compareValue($itemReverse, $key, $itemResults[0]['reverse'][$key], $itemResults[1]['reverse'][$key]);
}

$oldTags = readJson($reference . '/block-tags.json');
$newTags = readJson($candidate . '/block-tags.json');
$tagChanges = [];
foreach (array_unique(array_merge(array_keys($oldTags), array_keys($newTags))) as $tag) {
    $removed = array_values(array_diff($oldTags[$tag] ?? [], $newTags[$tag] ?? []));
    $added = array_values(array_diff($newTags[$tag] ?? [], $oldTags[$tag] ?? []));
    if ($removed !== [] || $added !== []) {
        sort($removed);
        sort($added);
        $tagChanges[$tag] = ['removed' => $removed, 'added' => $added];
    }
}
ksort($tagChanges);
$report = [
    'schemaVersion' => 1,
    'candidateManifestSha256' => hash_file('sha256', $candidate . '/source.json'),
    'referenceRevision' => $referenceMetadata['revision'],
    'referenceManifestSha256' => hash_file('sha256', $reference . '/source.json'),
    'scope' => 'Pinned target translators with current Java inputs and canonical Bedrock palette. Differences require review.',
    'forward' => $forward, 'reverse' => $reverse, 'rotation' => $rotation, 'legacy' => $legacy,
    'itemForward' => $itemForward, 'itemReverse' => $itemReverse, 'tags' => $tagChanges,
    'rotationRulesAdded' => array_values(array_diff(array_keys($newRules), array_keys($oldRules))),
    'rotationRulesRemoved' => array_values(array_diff(array_keys($oldRules), array_keys($newRules))),
];
$file = fopen($output, 'x');
if ($file === false) {
    throw new RuntimeException('Cannot create report');
}
fwrite($file, json_encode($report, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES) . "\n");
fclose($file);
foreach (['forward', 'reverse', 'rotation', 'legacy', 'itemForward', 'itemReverse'] as $name) {
    echo $name . ' ' . json_encode($report[$name]['counts'], JSON_THROW_ON_ERROR) . "\n";
}
echo 'Changed tags ' . count($tagChanges) . "\n";
