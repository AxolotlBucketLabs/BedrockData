<?php

declare(strict_types=1);

use platz1de\EasyEdit\utils\RepoDataset;
use pocketmine\utils\InternetException;

if ($argc !== 3 && $argc !== 4) {
    fwrite(STDERR, "Usage: php verify_dataset.php <Axolotl-PM> <patched EasyEdit> [dataset directory]\n");
    exit(2);
}
require $argv[1] . '/vendor/autoload.php';
spl_autoload_register(static function (string $class) use ($argv): void {
    $file = $argv[2] . '/src/' . str_replace('\\', '/', $class) . '.php';
    if (is_file($file)) {
        require_once $file;
    }
});

$urls = array_fill_keys(RepoDataset::FILES, 'https://example.org/data');
$fixtures = [
    'java-to-bedrock' => '{"minecraft:stone":[]}',
    'bedrock-to-java' => '{"minecraft:stone":[]}',
    'legacy-conversion-map' => '{"1:0":"minecraft:stone"}',
    'item-conversion-map' => '{"minecraft:stone":{"name":"minecraft:stone","damage":0}}',
    'bedrock-defaults' => '{"minecraft:stone":{}}',
    'manipulation-data' => '{"minecraft:stone":{}}',
    'block-tags' => '{"stone":["minecraft:stone"]}',
];
$files = RepoDataset::load($urls, static fn(string $name, string $url): string => $fixtures[$name]);
if (array_keys($files) !== RepoDataset::FILES) {
    throw new RuntimeException('Incomplete dataset');
}
foreach (['missing', 'invalid', 'empty', 'structure', 'download'] as $failure) {
    $input = $urls;
    if ($failure === 'missing') {
        unset($input['block-tags']);
    }
    try {
        RepoDataset::load($input, static function (string $name, string $url) use ($failure, $fixtures): string {
            if ($name === 'block-tags') {
                return match ($failure) {
                    'invalid' => '{',
                    'empty' => '{}',
                    'structure' => '{"stone":true}',
                    'download' => throw new InternetException('Simulated failure'),
                    default => $fixtures[$name],
                };
            }
            return $fixtures[$name];
        });
        throw new RuntimeException("Accepted $failure dataset");
    } catch (InternetException) {
    }
}
if (isset($argv[3])) {
    RepoDataset::load($urls, static fn(string $name, string $url): string =>
        file_get_contents($argv[3] . '/' . $name . '.json') ?: throw new RuntimeException('Cannot read dataset'));
}
echo "Complete dataset and failure checks passed.\n";
