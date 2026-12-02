<?php
// Memuat konfigurasi + membuat objek DepaiAI. Dipakai oleh index.php, api.php, dan cli.php.
require_once __DIR__ . '/DepaiAI.php';

function depai_config(): array
{
    $file = file_exists(__DIR__ . '/config.php') ? __DIR__ . '/config.php' : __DIR__ . '/config.example.php';
    $cfg = require $file;
    if (empty($cfg['api_key']) || $cfg['api_key'] === 'ISI_API_KEY_KAMU_DI_SINI') {
        throw new DepaiAIException('API key belum diisi. Salin config.example.php menjadi config.php lalu isi api_key (atau set environment DEPAI_API_KEY).');
    }
    return $cfg;
}

function depai_make(array $cfg): DepaiAI
{
    $opts = ['provider' => $cfg['provider'] ?? 'auto', 'max_tokens' => $cfg['max_tokens'] ?? 1024];
    if (!empty($cfg['model'])) $opts['model'] = $cfg['model'];
    if (!empty($cfg['base_url'])) $opts['base_url'] = $cfg['base_url'];
    if (!empty($cfg['system'])) $opts['system'] = $cfg['system'];
    return new DepaiAI($cfg['api_key'], $opts);
}

/** Perintah memori: "ingat ..." / "lupakan ..." — dijawab tanpa memanggil AI (0 token). */
function depai_memory_command(DepaiAI $ai, string $msg): ?string
{
    if (preg_match('/^\s*(?:tolong\s+)?(?:ingat(?:lah|kan)?|catat(?:lah)?|remember)(?:\s+(?:bahwa|kalau|ya))?\s*[:,\-]?\s+(.{3,400})$/iu', $msg, $m)) {
        $ai->remember(trim($m[1]));
        return 'Oke, sudah aku ingat: ' . trim($m[1]);
    }
    if (preg_match('/^\s*(?:tolong\s+)?(?:lupakan|lupain|forget)(?:\s+(?:soal|tentang))?\s*[:,\-]?\s+(.{2,200})$/iu', $msg, $m)) {
        $before = count($ai->memory());
        $ai->forget(trim($m[1]));
        return $before > count($ai->memory()) ? 'Sudah aku lupakan.' : 'Hmm, aku nggak menemukan ingatan soal itu.';
    }
    return null;
}
