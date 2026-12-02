<?php
/**
 * Contoh lengkap pemakaian DEPAI API (https://depai-v2.vercel.app/api/v1).
 *
 * Jalankan dari terminal:
 *     php contoh-api.php API_KEY_AI_KAMU
 * atau set environment:  DEPAI_API_KEY=sk-ant-xxxx php contoh-api.php
 * atau buka di browser (isi $API_KEY di bawah).
 */
require_once __DIR__ . '/DepaiApi.php';

$API_KEY = $argv[1] ?? getenv('DEPAI_API_KEY') ?: 'ISI_API_KEY_AI_KAMU';   // ChatGPT / Claude / Gemini / DeepSeek / OpenRouter / Groq / Mistral / xAI
$nl = PHP_SAPI === 'cli' ? "\n" : "<br>\n";
if (PHP_SAPI !== 'cli') header('Content-Type: text/html; charset=utf-8');

$api = new DepaiApi($API_KEY);
if (getenv('DEPAI_API_URL')) $api->api_url = getenv('DEPAI_API_URL');
// $api->api_url  = 'https://depai-v2.vercel.app/api/v1';   // default, domain DEPAI
// $api->provider = 'anthropic';                           // paksa provider (default: auto)
// $api->model    = 'claude-sonnet-5-5';                   // ganti model
// $api->system   = 'Kamu CS toko kopi yang ramah.';       // kepribadian bot
$api->session = 'contoh-user-1';                           // riwayat & ingatan per pengguna

try {
    // 1. Info & provider (tanpa key)
    $info = $api->info();
    echo "API      : {$info->name} v{$info->version} ({$info->base_url})$nl";
    $providers = $api->providers();
    foreach ($providers->providers as $p) {
        echo "  - {$p->name} [{$p->id}] model default: {$p->default_model}, key: {$p->key_prefix}$nl";
    }

    // 2. Deteksi jenis API key
    $d = $api->detect();
    echo "Key      : " . ($d->detected ? "{$d->provider_name} (model default {$d->default_model})" : 'tidak dikenali, isi $api->provider') . $nl;

    // 3. Cek API key ke provider (seperti cek saldo di panel)
    $cek = $api->check();
    echo "Cek key  : valid, {$cek->models_count} model tersedia di {$cek->provider_name}$nl";

    // 4. Simpan ingatan
    $api->remember('Nama pengguna Bos, tinggal di Denpasar');
    $api->remember(['Suka jawaban singkat', 'Sedang membuat website toko kopi pakai PHP']);
    echo "Ingatan  : " . implode(' | ', $api->memory()->memory) . $nl;

    // 5. Chat (riwayat & ingatan otomatis dipakai karena ada session)
    $res = $api->chat('Halo, siapa namaku dan aku lagi bikin apa?');
    echo "DEPAI    : {$res->reply}$nl";
    echo "Token    : {$res->usage->prompt_tokens} masuk + {$res->usage->completion_tokens} keluar, {$res->time_ms} ms, model {$res->model}$nl";

    // 6. Lanjutan percakapan (ingat konteks sebelumnya)
    echo "DEPAI    : " . $api->ask('Kasih 3 ide nama untuk website itu') . $nl;

    // 7. Opsi per pesan
    $res = $api->chat('Tulis fungsi PHP untuk format rupiah', ['max_tokens' => 400, 'temperature' => 0.3]);
    echo "Kode     :$nl{$res->reply}$nl";

    // 8. Streaming (jawaban muncul bertahap)
    echo "Stream   : ";
    $done = $api->stream('Ceritakan Bali dalam 2 kalimat', function ($potongan) { echo $potongan; flush(); });
    echo "$nl          ({$done->usage->total_tokens} token)$nl";

    // 9. Riwayat percakapan sendiri (tanpa session server)
    $res = $api->messages([
        ['role' => 'system', 'content' => 'Jawab hanya dengan satu kata.'],
        ['role' => 'user', 'content' => 'Ibu kota Indonesia?'],
    ]);
    echo "Messages : {$res->reply}$nl";

    // 10. Perintah ingatan lewat chat (0 token)
    echo "DEPAI    : " . $api->ask('ingat aku lebih suka kopi susu') . $nl;
    echo "DEPAI    : " . $api->ask('lupakan kopi susu') . $nl;

    // 11. Mulai percakapan baru (ingatan tetap)
    $api->reset();
    // $api->clearMemory();   // hapus semua ingatan
} catch (DepaiApiException $e) {
    // kode error: missing_key, invalid_key, insufficient_credit, rate_limited, model_not_found, unknown_provider, ...
    echo "Error [{$e->errorCode}] (HTTP {$e->httpStatus}): {$e->getMessage()}$nl";
}
