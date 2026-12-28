<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\ItemConvertor;
use platz1de\EasyEdit\convert\block\BlockRotationTranslator;
use platz1de\EasyEdit\convert\block\MultiStateTranslator;
use platz1de\EasyEdit\convert\block\SimpleStateTranslator;

if ($argc !== 5) {
    fwrite(STDERR, "Usage: php verify_history.php <Axolotl-PM> <EasyEdit> <dataset> <state-version>\n");
    exit(2);
}
require $argv[1] . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($argv): void {
    $file = $argv[2] . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});

foreach (['java-to-bedrock', 'bedrock-to-java', 'manipulation-data'] as $name) {
    $entries = json_decode(file_get_contents($argv[3] . "/$name.json"), true, 512, JSON_THROW_ON_ERROR);
    foreach ($entries as $key => $entry) {
        try {
            if ($name === 'manipulation-data') {
                new BlockRotationTranslator($entry);
            } elseif (isset($entry['identifier'])) {
                new MultiStateTranslator($entry);
            } else {
                new SimpleStateTranslator($entry);
            }
        } catch (Throwable $error) {
            throw new RuntimeException("Cannot load $name entry $key", 0, $error);
        }
    }
}
ItemConvertor::loadResourceData(file_get_contents($argv[3] . '/item-conversion-map.json'));

function historicalKey(\pocketmine\data\bedrock\block\BlockStateData $state): string
{
    $values = [];
    foreach ($state->getStates() as $key => $tag) {
        $values[$key] = [get_class($tag), $tag->getValue()];
    }
    ksort($values);
    return json_encode([$state->getName(), $values], JSON_THROW_ON_ERROR);
}

function historicalTranslator(array $entry): \platz1de\EasyEdit\convert\block\BlockStateTranslator
{
    return isset($entry['identifier']) ? new MultiStateTranslator($entry) : new SimpleStateTranslator($entry);
}

$version = (int) $argv[4];
\platz1de\EasyEdit\convert\TileConvertor::load($version);
$forward = json_decode(file_get_contents($argv[3] . '/java-to-bedrock.json'), true, 512, JSON_THROW_ON_ERROR);
$reverse = json_decode(file_get_contents($argv[3] . '/bedrock-to-java.json'), true, 512, JSON_THROW_ON_ERROR);
$rules = json_decode(file_get_contents($argv[3] . '/manipulation-data.json'), true, 512, JSON_THROW_ON_ERROR);
$tags = json_decode(file_get_contents($argv[3] . '/block-tags.json'), true, 512, JSON_THROW_ON_ERROR);
$legacy = json_decode(file_get_contents($argv[3] . '/legacy-conversion-map.json'), true, 512, JSON_THROW_ON_ERROR);
foreach (['minecraft:stone', 'minecraft:oak_stairs[facing=east,half=bottom,shape=straight,waterlogged=false]'] as $sample) {
    $java = \platz1de\EasyEdit\utils\BlockParser::fromStateString($sample, $version);
    $encode = historicalTranslator($forward[$java->getName()]);
    $bedrock = $encode->removeTileData($encode->translate($encode->applyDefaults($java, true)));
    $decode = historicalTranslator($reverse[$bedrock->getName()]);
    $restored = $decode->applyDefaults($decode->translate($bedrock), true);
    $encode = historicalTranslator($forward[$restored->getName()]);
    $roundTrip = $encode->removeTileData($encode->translate($encode->applyDefaults($restored, true)));
    if (historicalKey($bedrock) !== historicalKey($roundTrip)) {
        throw new RuntimeException("Historical block round trip failed for $sample");
    }
    if (isset($rules[$bedrock->getName()])) {
        $rotation = new BlockRotationTranslator($rules[$bedrock->getName()]);
        foreach (['rotate' => 4, 'flipX' => 2, 'flipY' => 2, 'flipZ' => 2] as $method => $count) {
            $state = $bedrock;
            for ($i = 0; $i < $count; ++$i) {
                $state = $rotation->$method($state);
            }
            if (historicalKey($state) !== historicalKey($bedrock)) {
                throw new RuntimeException("Historical $method cycle failed for $sample");
            }
        }
    }
}
if (!in_array('minecraft:oak_stairs', $tags['stairs'] ?? [], true) || !isset($legacy['1:0'])) {
    throw new RuntimeException('Historical tag or legacy sample is missing');
}
$bed = \platz1de\EasyEdit\utils\BlockParser::fromStateString(
    'minecraft:red_bed[facing=east,occupied=false,part=foot]', $version);
$bedEncoder = historicalTranslator($forward[$bed->getName()]);
$translatedBed = $bedEncoder->translate($bedEncoder->applyDefaults($bed, true));
$tile = \platz1de\EasyEdit\convert\TileConvertor::preprocessTileState($translatedBed)
    ?? throw new RuntimeException('Historical bed color was not extracted');
$tile->setString('id', 'Bed');
$bedState = \platz1de\EasyEdit\utils\BlockParser::toStateString($bedEncoder->removeTileData($translatedBed));
\platz1de\EasyEdit\convert\TileConvertor::toJava($tile, $bedState);
$bedrockBed = \platz1de\EasyEdit\utils\BlockParser::fromStateString($bedState, $version);
$bedDecoder = historicalTranslator($reverse[$bedrockBed->getName()]);
$restoredBed = $bedDecoder->applyDefaults($bedDecoder->translate($bedrockBed), true);
if ($restoredBed->getName() !== 'minecraft:red_bed') {
    throw new RuntimeException('Historical bed color did not round trip');
}
$diamond = (new \pocketmine\data\bedrock\item\SavedItemData('minecraft:diamond'))->toNbt();
$javaItem = ItemConvertor::convertItemJava($diamond);
$bedrockItem = $javaItem === null ? null : ItemConvertor::convertItemBedrock($javaItem);
if ($bedrockItem === null || $bedrockItem->getString(\pocketmine\data\bedrock\item\SavedItemData::TAG_NAME) !== 'minecraft:diamond') {
    throw new RuntimeException('Historical diamond item round trip failed');
}
echo "Historical constructors and representative block, item, tag and manipulation checks passed.\n";
