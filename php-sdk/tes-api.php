<?php
/**
 * Uji coba otomatis DEPAI API.
 *   php tes-api.php                 -> uji server DEPAI (tanpa key / dengan key palsu)
 *   php tes-api.php API_KEY_KAMU    -> uji juga chat sungguhan dengan key-mu
 * Opsi: DEPAI_API_URL=https://domain-lain/api/v1 php tes-api.php
 */
require_once __DIR__ . '/DepaiApi.php';

$url = getenv('DEPAI_API_URL') ?: 'https://depai-v2.vercel.app/api/v1';
$key = $argv[1] ?? (getenv('DEPAI_API_KEY') ?: '');
$pass = 0; $fail = 0;
function hasil($nama, $ok, $info = '') {
    global $pass, $fail;
    $ok ? $pass++ : $fail++;
    echo ($ok ? "  [OK]   " : "  [GAGAL] ") . $nama . ($info !== '' ? " — $info" : '') . "\n";
}
function harus_error(callable $fn, $kode) {
    try { $fn(); return [false, 'tidak ada error']; }
    catch (DepaiApiException $e) { return [$e->errorCode === $kode, "{$e->errorCode}: {$e->getMessage()}"]; }
}

echo "DEPAI API — uji coba ke $url\n\n";
$api = new DepaiApi('', ['api_url' => $url]);

try { $i = $api->info(); hasil('info', $i->name === 'DEPAI API', "{$i->name} v{$i->version}"); }
catch (Exception $e) { hasil('info', false, $e->getMessage()); echo "\nServer tidak bisa dihubungi. Berhenti.\n"; exit(1); }

$p = $api->providers();
hasil('providers', count($p->providers) >= 8, implode(', ', array_map(function ($x) { return $x->id; }, $p->providers)));

$contoh = ['sk-ant-api03-abc' => 'anthropic', 'AIzaSyAbc' => 'gemini', 'sk-proj-abc' => 'openai', 'sk-or-v1-abc' => 'openrouter',
           'sk-0123456789abcdef0123456789abcdef' => 'deepseek', 'gsk_abc' => 'groq', 'xai-abc' => 'xai'];
foreach ($contoh as $k => $harap) { $d = $api->detect($k); hasil("detect $harap", $d->provider === $harap); }

list($ok, $info) = harus_error(function () use ($api) { $api->chat('halo'); }, 'missing_key');
hasil('tanpa key ditolak', $ok, $info);

foreach (['sk-proj-KEYPALSU123' => 'ChatGPT', 'sk-ant-api03-KEYPALSU' => 'Claude', 'AIzaKEYPALSU123' => 'Gemini'] as $palsu => $nama) {
    $x = new DepaiApi($palsu, ['api_url' => $url, 'retries' => 0]);
    list($ok, $info) = harus_error(function () use ($x) { $x->chat('halo'); }, 'invalid_key');
    hasil("key $nama palsu ditolak provider asli", $ok, $info);
}

$x = new DepaiApi('', ['api_url' => $url, 'throw_errors' => false]);
$r = $x->chat('halo');
hasil('mode tanpa exception', $r->ok === false && $r->error->code === 'missing_key');

if ($key !== '') {
    echo "\nUji dengan API key kamu:\n";
    $ai = new DepaiApi($key, ['api_url' => $url, 'session' => 'tes-' . substr(md5((string)microtime(true)), 0, 8)]);
    try {
        $c = $ai->check(); hasil('check key', $c->valid, "{$c->provider_name}, {$c->models_count} model");
        $ai->remember('Nama pengguna Tester');
        $r = $ai->chat('Siapa namaku? jawab 1 kalimat');
        hasil('chat', $r->reply !== '', "{$r->model}: " . substr($r->reply, 0, 80) . " ({$r->usage->total_tokens} token, {$r->time_ms} ms)");
        $s = '';
        $done = $ai->stream('Sebutkan 3 warna saja', function ($t) use (&$s) { $s .= $t; });
        hasil('stream', $s !== '' && $s === $done->reply, substr($s, 0, 60));
        $ai->clearMemory(); $ai->reset();
        hasil('bersihkan sesi', true);
    } catch (DepaiApiException $e) {
        hasil('uji key', false, "{$e->errorCode}: {$e->getMessage()}");
    }
} else {
    echo "\n(Tambahkan API key untuk menguji chat sungguhan: php tes-api.php sk-xxxx)\n";
}
echo "\nHasil: $pass lulus, $fail gagal\n";
exit($fail ? 1 : 0);
