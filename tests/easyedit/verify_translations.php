<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\block\MultiStateTranslator;
use platz1de\EasyEdit\convert\block\SimpleStateTranslator;
use platz1de\EasyEdit\convert\TileConvertor;
use platz1de\EasyEdit\utils\BlockParser;
use pocketmine\data\bedrock\block\BlockStateData;
use pocketmine\nbt\tag\CompoundTag;

if ($argc !== 5) {
    fwrite(STDERR, "Usage: php verify_translations.php <Axolotl-PM> <EasyEdit> <candidate> <Geyser blocks.json>\n");
    exit(2);
}
require $argv[1] . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($argv): void {
    $file = $argv[2] . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});

$entries = json_decode(file_get_contents($argv[3] . '/java-to-bedrock.json'), true, 512, JSON_THROW_ON_ERROR);
$reverseEntries = json_decode(file_get_contents($argv[3] . '/bedrock-to-java.json'), true, 512, JSON_THROW_ON_ERROR);
$geyser = json_decode(file_get_contents($argv[4]), true, 512, JSON_THROW_ON_ERROR);
$translators = [];
$reverseTranslators = [];
$bedrockStates = [];
$failures = [];
$tileChecks = 0;
TileConvertor::load(18168865);

function signature(BlockStateData $state): string
{
    $properties = [];
    foreach ($state->getStates() as $key => $tag) {
        $properties[$key] = [get_class($tag), $tag->getValue()];
    }
    ksort($properties);
    return json_encode([$state->getName(), $properties], JSON_THROW_ON_ERROR);
}

function translator(array $entries, string $name): SimpleStateTranslator
{
    $entry = $entries[$name] ?? throw new RuntimeException('Missing translator');
    return isset($entry['identifier']) ? new MultiStateTranslator($entry) : new SimpleStateTranslator($entry);
}
foreach ($geyser as $java => $expected) {
    try {
        [$name, $suffix] = array_pad(explode('[', $java, 2), 2, '');
        $properties = [];
        if ($suffix !== '') {
            foreach (explode(',', rtrim($suffix, ']')) as $pair) {
                [$key, $value] = explode('=', $pair, 2);
                $properties[$key] = BlockParser::tagFromStringValue($value);
            }
        }
        if (!isset($translators[$name])) {
            $translators[$name] = translator($entries, $name);
        }
        $translator = $translators[$name];
        $state = $translator->applyDefaults(new BlockStateData($name, $properties, 0), true);
        $translated = $translator->translate($state);
        $result = $translator->removeTileData($translated);
        $expectedName = 'minecraft:' . ($expected['bedrock_identifier'] ?? substr($name, 10));
        $actualStates = [];
        foreach ($result->getStates() as $key => $tag) {
            $actualStates[$key] = $tag->getValue();
        }
        $expectedStates = $expected['state'] ?? [];
        ksort($actualStates);
        ksort($expectedStates);
        if ($result->getName() !== $expectedName || $actualStates !== $expectedStates) {
            throw new RuntimeException('Translation differs from Geyser');
        }
        if (isset($entries[$name]['tile_extra'])) {
            $tileIds = ['minecraft:bed' => 'Bed', 'minecraft:standing_banner' => 'Banner',
                'minecraft:wall_banner' => 'Banner', 'minecraft:flower_pot' => 'FlowerPot'];
            $tileId = str_ends_with($result->getName(), '_shulker_box') ? 'ShulkerBox' : $tileIds[$result->getName()];
            $tile = TileConvertor::preprocessTileState($translated) ?? CompoundTag::create();
            $tile->setString('id', $tileId);
            $tileState = BlockParser::toStateString($result);
            TileConvertor::toJava($tile, $tileState);
            $withTile = BlockParser::fromStateString($tileState, 18168865);
            $reverse = $reverseTranslators[$result->getName()] ??= translator($reverseEntries, $result->getName());
            $restored = $reverse->applyDefaults($reverse->translate($withTile), true);
            if ($restored->getName() !== $name) {
                throw new RuntimeException('Tile data restored ' . $restored->getName() . ' instead of ' . $name
                    . ' from ' . $tileState . ' with ' . json_encode($tile->getValue(), JSON_PARTIAL_OUTPUT_ON_ERROR));
            }
            if ($tileId === 'ShulkerBox' &&
                BlockParser::tagToStringValue($restored->getStates()['facing']) !== BlockParser::tagToStringValue($properties['facing'])) {
                throw new RuntimeException('Shulker box facing restored as '
                    . BlockParser::tagToStringValue($restored->getStates()['facing']) . ' instead of '
                    . BlockParser::tagToStringValue($properties['facing']));
            }
            ++$tileChecks;
        }
        $bedrockStates[signature($result)] = $result;
    } catch (Throwable $error) {
        $failures[] = "$java: " . $error->getMessage();
    }
}
foreach ($bedrockStates as $expected => $state) {
    try {
        $name = $state->getName();
        $reverseTranslators[$name] ??= translator($reverseEntries, $name);
        $reverse = $reverseTranslators[$name];
        $java = $reverse->applyDefaults($reverse->translate($state), true);
        $forward = $translators[$java->getName()] ?? throw new RuntimeException('Unknown Java result');
        $roundTrip = $forward->removeTileData($forward->translate($forward->applyDefaults($java, true)));
        if (signature($roundTrip) !== $expected) {
            throw new RuntimeException('Reverse mapping does not return to the source Bedrock state');
        }
    } catch (Throwable $error) {
        $failures[] = $state->getName() . ': ' . $error->getMessage();
    }
}
if ($failures !== []) {
    fwrite(STDERR, implode("\n", array_slice($failures, 0, 10)) . "\n");
    fwrite(STDERR, count($failures) . " translations failed.\n");
    exit(1);
}
echo count($geyser) . " Java to Bedrock translations matched Geyser.\n";
echo count($bedrockStates) . " Bedrock states passed the reverse round trip.\n";
echo "$tileChecks tile states passed the tile round trip.\n";
