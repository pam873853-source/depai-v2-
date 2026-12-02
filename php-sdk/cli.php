<?php
// Chat DEPAI di terminal:  php cli.php   (ketik "keluar" untuk berhenti)
// Bisa juga: DEPAI_API_KEY=sk-ant-... php cli.php
require_once __DIR__ . '/bootstrap.php';
try {
    $ai = depai_make(depai_config());
} catch (DepaiAIException $e) {
    fwrite(STDERR, $e->getMessage() . PHP_EOL);
    exit(1);
}
echo "DEPAI siap (provider: {$ai->provider()}, model: {$ai->model}). Ketik \"keluar\" untuk berhenti.\n";
while (true) {
    $line = readline('Kamu > ');
    if ($line === false || in_array(strtolower(trim($line)), ['keluar', 'exit', 'quit'], true)) break;
    if (trim($line) === '') continue;
    readline_add_history($line);
    try {
        if (($r = depai_memory_command($ai, $line)) !== null) { echo "DEPAI > $r\n"; continue; }
        echo 'DEPAI > ';
        $ai->stream($line, function ($t) { echo $t; flush(); });
        echo "\n";
    } catch (DepaiAIException $e) {
        echo "\n[!] " . $e->getMessage() . "\n";
    }
}
