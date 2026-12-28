<?php

declare(strict_types=1);

// Use the same NBT implementation as the target Axolotl-PM checkout.
if ($argc !== 4 || !is_file($argv[1] . '/vendor/autoload.php')) {
    fwrite(STDERR, "Usage: php read_palette.php <Axolotl-PM directory> <canonical_block_states.nbt> <output.json>\n");
    exit(2);
}
require $argv[1] . '/vendor/autoload.php';

use pocketmine\network\mcpe\protocol\serializer\NetworkNbtSerializer;
use pocketmine\nbt\tag\ByteTag;
use pocketmine\nbt\tag\IntTag;
use pocketmine\nbt\tag\StringTag;

$bytes = file_get_contents($argv[2]);
if ($bytes === false || file_exists($argv[3])) {
    throw new RuntimeException('The input must exist and the output must be a new file.');
}
$palette = [];
foreach ((new NetworkNbtSerializer())->readMultiple($bytes) as $root) {
    $block = $root->mustGetCompoundTag();
    $states = $block->getCompoundTag('states') ?? throw new RuntimeException('Missing block states.');
    $values = [];
    foreach ($states->getValue() as $name => $tag) {
        $values[$name] = match (true) {
            $tag instanceof ByteTag && in_array($tag->getValue(), [0, 1], true) => (bool) $tag->getValue(),
            $tag instanceof IntTag, $tag instanceof StringTag => $tag->getValue(),
            default => throw new RuntimeException("Unsupported state type for $name."),
        };
    }
    ksort($values);
    $palette[] = ['name' => $block->getString('name'), 'states' => (object) $values];
}
$json = json_encode(['sourceSha256' => hash('sha256', $bytes), 'blocks' => $palette], JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES);
if (file_put_contents($argv[3], $json . "\n", LOCK_EX) === false) {
    throw new RuntimeException('Could not write the palette.');
}
