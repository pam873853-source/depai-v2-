<?php
/**
 * DEPAI REST API sederhana.
 *   POST api.php   Content-Type: application/json
 *   Body : {"message": "Halo", "session": "id-bebas (opsional, untuk ingatan percakapan)", "model": "opsional"}
 *   Hasil: {"ok": true, "reply": "...", "provider": "anthropic", "model": "...", "usage": {...}}
 * Header X-DEPAI-Key wajib bila 'access_key' diisi di config.php.
 */
require_once __DIR__ . '/bootstrap.php';
header('Content-Type: application/json; charset=utf-8');

function out(int $code, array $data): void
{
    http_response_code($code);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

if ($_SERVER['REQUEST_METHOD'] !== 'POST') out(405, ['ok' => false, 'error' => 'Gunakan metode POST.']);
try {
    $cfg = depai_config();
    if (!empty($cfg['access_key']) && !hash_equals($cfg['access_key'], $_SERVER['HTTP_X_DEPAI_KEY'] ?? '')) {
        out(401, ['ok' => false, 'error' => 'X-DEPAI-Key salah atau tidak dikirim.']);
    }
    $in = json_decode(file_get_contents('php://input') ?: '{}', true) ?: [];
    $msg = trim((string)($in['message'] ?? ''));
    if ($msg === '') out(422, ['ok' => false, 'error' => 'Field "message" wajib diisi.']);
    if (strlen($msg) > 60000) out(422, ['ok' => false, 'error' => 'Pesan terlalu panjang (maks 20.000 karakter).']);

    // ingatan per sesi disimpan di file JSON (folder data/)
    $sid = preg_replace('/[^A-Za-z0-9_\-]/', '', (string)($in['session'] ?? '')) ?: null;
    $dir = __DIR__ . '/data';
    $file = $sid ? "$dir/session_$sid.json" : null;
    $ai = depai_make($cfg);
    if ($file && is_file($file)) {
        $st = json_decode((string)file_get_contents($file), true) ?: [];
        $ai->setHistory($st['history'] ?? [])->setMemory($st['memory'] ?? []);
    }
    $reply = depai_memory_command($ai, $msg);
    if ($reply === null) {
        $opts = !empty($in['model']) ? ['model' => (string)$in['model']] : [];
        $reply = $file ? $ai->chat($msg, $opts) : $ai->ask($msg, $opts);
    }
    if ($file) {
        if (!is_dir($dir)) mkdir($dir, 0700, true);
        file_put_contents($file, json_encode(['history' => $ai->history(), 'memory' => $ai->memory()], JSON_UNESCAPED_UNICODE), LOCK_EX);
    }
    out(200, ['ok' => true, 'reply' => $reply, 'provider' => $ai->provider(), 'model' => $ai->model, 'usage' => $ai->usage()]);
} catch (DepaiAIException $e) {
    out($e->status >= 400 && $e->status < 600 ? $e->status : 500, ['ok' => false, 'error' => $e->getMessage()]);
}
