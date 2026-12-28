<?php

declare(strict_types=1);

use pocketmine\nbt\BigEndianNbtSerializer;
use pocketmine\nbt\NBT;
use pocketmine\nbt\tag\CompoundTag;
use pocketmine\nbt\tag\ListTag;
use pocketmine\nbt\TreeRoot;

if ($argc !== 4) {
    fwrite(STDERR, "Usage: php schematic_fixture.php <Axolotl-PM> <make|make-visual|inspect> <file>\n");
    exit(2);
}
require $argv[1] . '/vendor/autoload.php';
$serializer = new BigEndianNbtSerializer();
if ($argv[2] === 'make-visual') {
    $states = [
        'minecraft:oak_stairs[facing=east,half=bottom,shape=straight,waterlogged=false]',
        'minecraft:red_bed[facing=east,occupied=false,part=foot]',
        'minecraft:red_bed[facing=east,occupied=false,part=head]',
        'minecraft:red_banner[rotation=4]',
        'minecraft:red_wall_banner[facing=east]',
        'minecraft:blue_shulker_box[facing=up]',
        'minecraft:potted_dandelion',
        'minecraft:chest[facing=north,type=single,waterlogged=false]',
    ];
    $palette = CompoundTag::create();
    $blocks = '';
    foreach ($states as $index => $state) {
        $palette->setInt($state, $index);
        $blocks .= chr($index);
    }
    $tiles = [];
    foreach ([1 => 'minecraft:bed', 2 => 'minecraft:bed', 3 => 'minecraft:banner',
              4 => 'minecraft:banner', 5 => 'minecraft:shulker_box',
              6 => 'minecraft:flower_pot', 7 => 'minecraft:chest'] as $index => $id) {
        $tile = CompoundTag::create()->setString('Id', $id)->setIntArray('Pos', [$index, 0, 0]);
        if ($index === 7) {
            $item = CompoundTag::create()->setString('id', 'minecraft:diamond')->setByte('Count', 3)->setByte('Slot', 0);
            $tile->setTag('Items', new ListTag([$item], NBT::TAG_Compound));
        }
        $tiles[] = $tile;
    }
    $root = CompoundTag::create()->setInt('Version', 2)->setInt('DataVersion', 1343)
        ->setShort('Width', count($states))->setShort('Height', 1)->setShort('Length', 1)
        ->setInt('PaletteMax', count($states))->setTag('Palette', $palette)->setByteArray('BlockData', $blocks)
        ->setTag('BlockEntities', new ListTag($tiles, NBT::TAG_Compound));
    $data = gzencode($serializer->write(new TreeRoot($root)), 9);
    if ($data === false || file_put_contents($argv[3], $data) === false) {
        throw new RuntimeException('Cannot write visual fixture');
    }
} elseif ($argv[2] === 'make') {
    $palette = CompoundTag::create()
        ->setInt('minecraft:oak_stairs[facing=east,half=bottom,shape=straight,waterlogged=false]', 0)
        ->setInt('minecraft:chest[facing=north,type=single,waterlogged=false]', 1)
        ->setInt('minecraft:stone', 2);
    $item = CompoundTag::create()->setString('id', 'minecraft:diamond')->setByte('Count', 3)->setByte('Slot', 0);
    $tile = CompoundTag::create()->setString('Id', 'minecraft:chest')->setIntArray('Pos', [1, 0, 0])
        ->setTag('Items', new ListTag([$item], NBT::TAG_Compound));
    $root = CompoundTag::create()->setInt('Version', 2)->setInt('DataVersion', 1343)
        ->setShort('Width', 3)->setShort('Height', 1)->setShort('Length', 1)
        ->setInt('PaletteMax', 3)->setTag('Palette', $palette)->setByteArray('BlockData', "\x00\x01\x02")
        ->setTag('BlockEntities', new ListTag([$tile], NBT::TAG_Compound));
    $data = gzencode($serializer->write(new TreeRoot($root)), 9);
    if ($data === false || file_put_contents($argv[3], $data) === false) {
        throw new RuntimeException('Cannot write fixture');
    }
} elseif ($argv[2] === 'inspect') {
    $data = gzdecode(file_get_contents($argv[3]));
    if ($data === false) {
        throw new RuntimeException('Invalid compressed schematic');
    }
    $root = $serializer->read($data)->mustGetCompoundTag();
    $palette = $root->getCompoundTag('Palette') ?? throw new RuntimeException('Missing palette');
    $tiles = $root->getListTag('BlockEntities') ?? throw new RuntimeException('Missing tiles');
    $items = [];
    $positions = [];
    foreach ($tiles as $tile) {
        $positions[] = $tile->getIntArray('Pos');
        foreach ($tile->getListTag('Items') ?? [] as $item) {
            $items[] = [$item->getString('id'), $item->getByte('Count')];
        }
    }
    $byId = [];
    foreach ($palette->getValue() as $name => $id) {
        $byId[$id->getValue()] = $name;
    }
    $data = $root->getByteArray('BlockData');
    $blocks = [];
    $value = 0;
    $shift = 0;
    for ($i = 0, $length = strlen($data); $i < $length; ++$i) {
        $byte = ord($data[$i]);
        $value |= ($byte & 0x7f) << $shift;
        if (($byte & 0x80) !== 0) {
            $shift += 7;
            if ($shift > 28) {
                throw new RuntimeException('Invalid palette index');
            }
        } else {
            $blocks[] = $byId[$value] ?? throw new RuntimeException('Unknown palette index');
            $value = $shift = 0;
        }
    }
    if ($shift !== 0) {
        throw new RuntimeException('Incomplete palette index');
    }
    $names = array_keys($palette->getValue());
    sort($names);
    echo json_encode(['palette' => $names, 'blocks' => $blocks, 'items' => $items, 'tilePositions' => $positions,
        'width' => $root->getShort('Width'),
        'height' => $root->getShort('Height'), 'length' => $root->getShort('Length')], JSON_THROW_ON_ERROR);
} else {
    throw new InvalidArgumentException('Unknown operation');
}
