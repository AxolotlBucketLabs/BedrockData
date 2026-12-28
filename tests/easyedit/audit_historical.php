<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\ItemConvertor;
use platz1de\EasyEdit\convert\block\BlockRotationTranslator;
use platz1de\EasyEdit\convert\block\MultiStateTranslator;
use platz1de\EasyEdit\convert\block\SimpleStateTranslator;
use platz1de\EasyEdit\utils\BlockParser;
use pocketmine\data\bedrock\block\BlockStateData;
use pocketmine\data\bedrock\item\SavedItemData;
use pocketmine\nbt\tag\CompoundTag;

if ($argc !== 5) {
    fwrite(STDERR, "Usage: php audit_historical.php <Axolotl-PM> <EasyEdit> <dataset> <state-version>\n");
    exit(2);
}
[, $server, $plugin, $dataset, $version] = $argv;
require $server . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($plugin): void {
    $file = $plugin . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});
function readData(string $path): array
{
    return json_decode(file_get_contents($path), true, 512, JSON_THROW_ON_ERROR);
}
function signature(BlockStateData $state): array
{
    $properties = [];
    foreach ($state->getStates() as $key => $tag) {
        $properties[$key] = [get_class($tag), $tag->getValue()];
    }
    ksort($properties);
    return [$state->getName(), $properties];
}
function translator(array $entries, string $name): SimpleStateTranslator
{
    $entry = $entries[$name] ?? throw new RuntimeException('Missing translator');
    return isset($entry['identifier']) ? new MultiStateTranslator($entry) : new SimpleStateTranslator($entry);
}
function record(array &$result, string $key, callable $check): void
{
    try {
        if ($check()) {
            ++$result['passed'];
        } else {
            ++$result['different'];
            $result['examples'][] = $key;
        }
    } catch (Throwable $error) {
        ++$result['errors'];
        $result['examples'][] = $key . ': ' . $error->getMessage();
    }
    $result['examples'] = array_slice($result['examples'], 0, 20);
}
function counters(): array
{
    return ['passed' => 0, 'different' => 0, 'errors' => 0, 'examples' => []];
}

$forward = readData("$dataset/java-to-bedrock.json");
$reverse = readData("$dataset/bedrock-to-java.json");
$defaults = readData("$dataset/bedrock-defaults.json");
$legacy = readData("$dataset/legacy-conversion-map.json");
$items = readData("$dataset/item-conversion-map.json");
$rules = readData("$dataset/manipulation-data.json");
$legacyResult = $itemResult = $rotationResult = counters();
$encoders = $decoders = [];
foreach ($legacy as $id => $text) {
    record($legacyResult, (string) $id, static function () use ($text, $version, $defaults, $forward, $reverse, &$encoders, &$decoders): bool {
        $state = BlockParser::fromStateString($text, (int) $version);
        $name = $state->getName();
        $properties = $state->getStates();
        foreach ($defaults[$name] ?? [] as $key => $value) {
            $properties[$key] ??= BlockParser::tagFromStringValue($value);
        }
        $state = new BlockStateData($name, $properties, (int) $version);
        $decode = $decoders[$name] ??= translator($reverse, $name);
        $java = $decode->applyDefaults($decode->translate($state), true);
        $encode = $encoders[$java->getName()] ??= translator($forward, $java->getName());
        $actual = $encode->removeTileData($encode->translate($encode->applyDefaults($java, true)));
        return signature($actual) === signature($state);
    });
}
ItemConvertor::loadResourceData(file_get_contents("$dataset/item-conversion-map.json"));
foreach ($items as $name => $mapping) {
    record($itemResult, $name, static function () use ($name): bool {
        $encoded = ItemConvertor::convertItemBedrock(CompoundTag::create()->setString('id', $name));
        if ($encoded === null) {
            return false;
        }
        $bedrockName = $encoded->getString(SavedItemData::TAG_NAME);
        $damage = $encoded->getShort(SavedItemData::TAG_DAMAGE);
        $java = ItemConvertor::convertItemJava($encoded);
        $again = $java === null ? null : ItemConvertor::convertItemBedrock($java);
        return $again !== null && $again->getString(SavedItemData::TAG_NAME) === $bedrockName
            && $again->getShort(SavedItemData::TAG_DAMAGE) === $damage;
    });
}
foreach ($rules as $name => $mapping) {
    record($rotationResult, $name, static function () use ($name, $mapping, $defaults, $version): bool {
        $state = BlockParser::fromStateString($name, (int) $version);
        $tags = [];
        foreach ($defaults[$name] ?? [] as $key => $value) {
            $tags[$key] = BlockParser::tagFromStringValue($value);
        }
        $state = new BlockStateData($state->getName(), $tags, (int) $version);
        $translator = new BlockRotationTranslator($mapping);
        foreach (['rotate' => 4, 'flipX' => 2, 'flipY' => 2, 'flipZ' => 2] as $method => $count) {
            $actual = $state;
            for ($i = 0; $i < $count; ++$i) {
                $actual = $translator->$method($actual);
            }
            if (signature($actual) !== signature($state)) {
                return false;
            }
        }
        return true;
    });
}
echo json_encode(['legacyRoundTrip' => $legacyResult, 'itemBedrockRoundTrip' => $itemResult,
    'rotationDefaultCycles' => $rotationResult], JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES) . "\n";
