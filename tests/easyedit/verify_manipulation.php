<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\block\BlockRotationTranslator;
use pocketmine\data\bedrock\block\BlockStateData;
use pocketmine\nbt\tag\ByteTag;
use pocketmine\nbt\tag\IntTag;
use pocketmine\nbt\tag\StringTag;

if ($argc !== 5 && !($argc === 6 && $argv[5] === '--wall-semantics')) {
    fwrite(STDERR, "Usage: php verify_manipulation.php <Axolotl-PM> <EasyEdit> <candidate> <palette> [--wall-semantics]\n");
    exit(2);
}
$checkWalls = $argc === 6;
require $argv[1] . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($argv): void {
    $file = $argv[2] . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});
$rules = json_decode(file_get_contents($argv[3] . '/manipulation-data.json'), true, 512, JSON_THROW_ON_ERROR);
$palette = json_decode(file_get_contents($argv[4]), true, 512, JSON_THROW_ON_ERROR)['blocks'];

function keyOf(BlockStateData $state): string
{
    $values = [];
    foreach ($state->getStates() as $key => $tag) {
        $values[$key] = [get_class($tag), $tag->getValue()];
    }
    ksort($values);
    return json_encode([$state->getName(), $values], JSON_THROW_ON_ERROR);
}

/** @return array<string, string> */
function wallConnections(BlockStateData $state): array
{
    $connections = [];
    foreach (['north', 'east', 'south', 'west'] as $direction) {
        $tag = $state->getStates()['wall_connection_type_' . $direction] ?? null;
        if ($tag !== null) {
            $connections[$direction] = get_class($tag) . ':' . $tag->getValue();
        }
    }
    return $connections;
}

$states = [];
foreach ($palette as $block) {
    $tags = [];
    foreach ($block['states'] as $key => $value) {
        $tags[$key] = match (true) {
            is_bool($value) => new ByteTag((int) $value),
            is_int($value) => new IntTag($value),
            is_string($value) => new StringTag($value),
            default => throw new RuntimeException('Unsupported palette value'),
        };
    }
    $state = new BlockStateData($block['name'], $tags, 0);
    $states[keyOf($state)] = $state;
}
$failures = [];
$count = 0;
$translators = [];
foreach ($states as $key => $state) {
    $name = $state->getName();
    $connections = wallConnections($state);
    if ($checkWalls && count($connections) === 4 && !isset($rules[$name])) {
        $failures[] = "$name: wall connections have no manipulation rules";
    }
    if (!isset($rules[$name])) {
        continue;
    }
    $translator = $translators[$name] ??= new BlockRotationTranslator($rules[$name]);
    if ($checkWalls && count($connections) === 4) {
        // Check direction semantics independently of the four-rotation cycle.
        $expected = [
            'rotate' => ['north' => 'east', 'east' => 'south', 'south' => 'west', 'west' => 'north'],
            'flipX' => ['north' => 'north', 'east' => 'west', 'south' => 'south', 'west' => 'east'],
            'flipZ' => ['north' => 'south', 'east' => 'east', 'south' => 'north', 'west' => 'west'],
        ];
        foreach ($expected as $method => $directions) {
            $actual = wallConnections($translator->$method($state));
            foreach ($directions as $from => $to) {
                if (($actual[$to] ?? null) !== $connections[$from]) {
                    $failures[] = "$name: $method moves $from incorrectly";
                }
            }
        }
    }
    foreach (['rotate' => 4, 'flipX' => 2, 'flipY' => 2, 'flipZ' => 2] as $method => $times) {
        $current = $state;
        for ($i = 0; $i < $times; ++$i) {
            $current = $translator->$method($current);
            if (!isset($states[keyOf($current)])) {
                $failures[] = "$name: $method leaves the palette";
                break;
            }
        }
        if (keyOf($current) !== $key) {
            $failures[] = "$name: $method does not return to its starting state";
        }
    }
    ++$count;
}
if ($failures !== []) {
    fwrite(STDERR, implode("\n", array_slice($failures, 0, 10)) . "\n");
    fwrite(STDERR, count($failures) . " manipulation checks failed.\n");
    exit(1);
}
echo "$count palette states passed manipulation closure and cycle checks.\n";
