<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\ItemConvertor;
use platz1de\EasyEdit\convert\TileConvertor;
use platz1de\EasyEdit\convert\block\BlockStateTranslator;
use platz1de\EasyEdit\convert\block\MultiStateTranslator;
use platz1de\EasyEdit\convert\block\SimpleStateTranslator;
use platz1de\EasyEdit\utils\BlockParser;
use pocketmine\data\bedrock\block\BlockStateData;
use pocketmine\data\bedrock\item\SavedItemData;
use pocketmine\nbt\tag\CompoundTag;

if ($argc !== 7) {
    fwrite(STDERR, "Usage: php verify_compatibility_rules.php <Axolotl-PM> <EasyEdit> <candidate> <rules> <fallbacks> <recoveries>\n");
    exit(2);
}
[, $server, $plugin, $candidate, $rulesPath, $fallbackPath, $recoveryPath] = $argv;
require $server . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($plugin): void {
    $file = $plugin . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});

function jsonFile(string $path): array
{
    return json_decode(file_get_contents($path), true, 512, JSON_THROW_ON_ERROR);
}

function makeTranslator(array $entry): BlockStateTranslator
{
    return isset($entry['identifier']) ? new MultiStateTranslator($entry) : new SimpleStateTranslator($entry);
}

function stateKey(BlockStateData $state): array
{
    $properties = [];
    foreach ($state->getStates() as $key => $tag) {
        $properties[$key] = [get_class($tag), $tag->getValue()];
    }
    ksort($properties);
    return [$state->getName(), $properties];
}

$metadata = jsonFile($candidate . '/source.json');
$version = $metadata['stateVersionInt'];
if (hash_file('sha256', $rulesPath) !== $metadata['sourceLock']['localRules']['sha256']
    || hash_file('sha256', $fallbackPath) !== $metadata['sourceLock']['reverseFallbacks']['sha256']
    || hash_file('sha256', $recoveryPath) !== $metadata['sourceLock']['reverseRecoveries']['sha256']) {
    throw new RuntimeException('Compatibility rules do not match the source lock');
}
$rules = jsonFile($rulesPath);
$fallbacks = jsonFile($fallbackPath);
$recoveries = jsonFile($recoveryPath);
$forward = jsonFile($candidate . '/java-to-bedrock.json');
$reverse = jsonFile($candidate . '/bedrock-to-java.json');
TileConvertor::load($version);
$decoders = [];
foreach (array_merge($fallbacks['states'], $recoveries['states']) as $bedrock => $entry) {
    $input = BlockParser::fromStateString($bedrock, $version);
    $decoder = $decoders[$input->getName()] ??= makeTranslator($reverse[$input->getName()]);
    $actual = $decoder->applyDefaults($decoder->translate($input), true);
    $expected = BlockParser::fromStateString($entry['javaState'], $version);
    if (stateKey($actual) !== stateKey($expected)) {
        throw new RuntimeException("Reverse fallback failed for $bedrock");
    }
}
foreach ($rules['aliases']['blocks'] as $alias => $entry) {
    $source = BlockParser::fromStateString($alias, $version);
    $target = BlockParser::fromStateString($entry['target'], $version);
    $a = makeTranslator($forward[$alias]);
    $b = makeTranslator($forward[$entry['target']]);
    if (isset($entry['defaults'])) {
        $expected = BlockParser::fromStateString($entry['target'] . '[rotation=' . $entry['defaults']['rotation'] . ']', $version);
    } else {
        $expected = $target;
    }
    $actual = $a->removeTileData($a->translate($a->applyDefaults($source, true)));
    $wanted = $b->removeTileData($b->translate($b->applyDefaults($expected, true)));
    if (stateKey($actual) !== stateKey($wanted)) {
        throw new RuntimeException("Block alias failed for $alias");
    }
}
$items = jsonFile($candidate . '/item-conversion-map.json');
ItemConvertor::loadResourceData(file_get_contents($candidate . '/item-conversion-map.json'));
foreach ($rules['aliases']['items'] as $alias => $entry) {
    if ($items[$alias] !== $items[$entry['target']]) {
        throw new RuntimeException("Item alias failed for $alias");
    }
}
foreach ($items as $name => $item) {
    if ($name !== $item['name']) {
        continue;
    }
    $result = ItemConvertor::convertItemJava((new SavedItemData($item['name'], $item['damage']))->toNbt());
    if ($result === null || $result->getString('id') !== $name) {
        throw new RuntimeException("Canonical item reverse mapping failed for $name");
    }
}
$oldChain = ItemConvertor::convertItemJava((new SavedItemData('minecraft:chain', 0))->toNbt());
if ($oldChain === null || $oldChain->getString('id') !== 'minecraft:iron_chain') {
    throw new RuntimeException('Legacy Bedrock item name failed to resolve');
}
echo count($fallbacks['states']) . " reverse fallbacks, " . count($recoveries['states'])
    . " recoveries and all block and item aliases passed.\n";
