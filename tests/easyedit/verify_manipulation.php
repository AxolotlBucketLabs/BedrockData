<?php

declare(strict_types=1);

use platz1de\EasyEdit\convert\block\BlockRotationTranslator;
use pocketmine\data\bedrock\block\BlockStateData;
use pocketmine\nbt\tag\ByteTag;
use pocketmine\nbt\tag\IntTag;
use pocketmine\nbt\tag\StringTag;

if ($argc !== 5) {
    fwrite(STDERR, "Usage: php verify_manipulation.php <Axolotl-PM> <EasyEdit> <candidate> <palette>\n");
    exit(2);
}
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
    if (!isset($rules[$name])) {
        continue;
    }
    $translator = $translators[$name] ??= new BlockRotationTranslator($rules[$name]);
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
