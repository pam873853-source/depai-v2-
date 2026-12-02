<?php
/**
 * DEPAI Chat (PHP) — halaman chat web siap pakai.
 * Jalankan:  php -S localhost:8080   lalu buka http://localhost:8080
 * API key diambil dari config.php / env DEPAI_API_KEY, atau ditempel langsung di halaman
 * (disimpan hanya di sesi PHP browser kamu, tidak ditulis ke file).
 */
require_once __DIR__ . '/bootstrap.php';
session_start();
if (empty($_SESSION['csrf'])) $_SESSION['csrf'] = bin2hex(random_bytes(16));

function cfg_or_session(): array
{
    try { $cfg = depai_config(); } catch (DepaiAIException $e) { $cfg = ['provider' => 'auto', 'max_tokens' => 1024, 'api_key' => '']; }
    if (!empty($_SESSION['api_key'])) {
        $cfg['api_key'] = $_SESSION['api_key'];
        $cfg['provider'] = $_SESSION['provider'] ?? 'auto';
        $cfg['model'] = $_SESSION['model'] ?? null;
    }
    return $cfg;
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    header('Content-Type: application/json; charset=utf-8');
    $in = json_decode(file_get_contents('php://input') ?: '{}', true) ?: [];
    if (!hash_equals($_SESSION['csrf'], (string)($in['csrf'] ?? ''))) { http_response_code(403); echo '{"ok":false,"error":"Sesi kedaluwarsa, muat ulang halaman."}'; exit; }
    $action = $in['action'] ?? 'chat';
    try {
        if ($action === 'key') {
            $key = trim((string)($in['api_key'] ?? ''));
            $prov = (string)($in['provider'] ?? 'auto');
            $test = new DepaiAI($key, ['provider' => $prov] + (!empty($in['model']) ? ['model' => (string)$in['model']] : []));
            $_SESSION['api_key'] = $key; $_SESSION['provider'] = $prov; $_SESSION['model'] = $in['model'] ?: null;
            echo json_encode(['ok' => true, 'provider' => $test->provider(), 'model' => $test->model]); exit;
        }
        if ($action === 'reset') { $_SESSION['history'] = []; echo '{"ok":true}'; exit; }
        $cfg = cfg_or_session();
        if (empty($cfg['api_key'])) throw new DepaiAIException('Tempel API key dulu (ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, dll.).');
        $ai = depai_make($cfg)->setHistory($_SESSION['history'] ?? [])->setMemory($_SESSION['memory'] ?? []);
        $msg = trim((string)($in['message'] ?? ''));
        if ($msg === '') throw new DepaiAIException('Pesan kosong.');
        $reply = depai_memory_command($ai, $msg) ?? $ai->chat($msg);
        $_SESSION['history'] = $ai->history();
        $_SESSION['memory'] = $ai->memory();
        echo json_encode(['ok' => true, 'reply' => $reply, 'provider' => $ai->provider(), 'model' => $ai->model, 'usage' => $ai->usage(), 'memory' => $ai->memory()], JSON_UNESCAPED_UNICODE);
    } catch (DepaiAIException $e) {
        echo json_encode(['ok' => false, 'error' => $e->getMessage()], JSON_UNESCAPED_UNICODE);
    }
    exit;
}
$cfg = cfg_or_session();
$hasKey = !empty($cfg['api_key']);
$h = fn($s) => htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
?><!doctype html>
<html lang="id">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DEPAI Chat — PHP</title>
<style>
  :root{--bg:#0d0f0e;--panel:#151816;--line:#262b28;--ink:#eef2ef;--mute:#93a09a;--accent:#5fc39b}
  *{box-sizing:border-box}body{margin:0;font:15px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink);height:100vh;display:flex;flex-direction:column}
  header{display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line)}
  header b{font-size:17px}header small{color:var(--mute)}header button{margin-left:auto}
  #log{flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:10px;max-width:820px;width:100%;margin:0 auto}
  .m{padding:10px 14px;border-radius:14px;max-width:85%;white-space:pre-wrap;word-wrap:break-word}
  .u{align-self:flex-end;background:#1f3a2f}.a{align-self:flex-start;background:var(--panel);border:1px solid var(--line)}
  .e{align-self:center;color:#ff9b9b;font-size:13px}
  form{display:flex;gap:8px;padding:12px 16px;border-top:1px solid var(--line);max-width:820px;width:100%;margin:0 auto}
  input,select,textarea{background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:10px 12px;font:inherit}
  textarea{flex:1;resize:none;height:46px}
  button{background:var(--accent);color:#06120d;border:0;border-radius:10px;padding:0 16px;font-weight:600;cursor:pointer;min-height:40px}
  button.ghost{background:transparent;color:var(--mute);border:1px solid var(--line)}
  #setup{max-width:520px;margin:8vh auto;padding:20px;background:var(--panel);border:1px solid var(--line);border-radius:16px;display:grid;gap:10px}
  #setup p{color:var(--mute);margin:0;font-size:14px}
</style>
</head>
<body>
<header><b>DEPAI</b><small id="info"><?= $hasKey ? 'siap' : 'butuh API key' ?></small>
  <button class="ghost" id="keyBtn" type="button">API key</button><button class="ghost" id="resetBtn" type="button">Chat baru</button></header>
<div id="setup" <?= $hasKey ? 'hidden' : '' ?>>
  <b>Tempel API key AI kamu</b>
  <p>Boleh dari mana saja: ChatGPT (sk-…), Claude (sk-ant-…), Gemini (AIza…), DeepSeek, OpenRouter (sk-or-…), Groq, Mistral, xAI. Jenisnya terdeteksi otomatis. Key hanya disimpan di sesi browser ini.</p>
  <input id="key" type="password" placeholder="API key" autocomplete="off">
  <select id="prov"><option value="auto">Deteksi otomatis</option><option value="openai">ChatGPT (OpenAI)</option><option value="anthropic">Claude (Anthropic)</option><option value="gemini">Gemini (Google)</option><option value="deepseek">DeepSeek</option><option value="openrouter">OpenRouter</option><option value="groq">Groq</option><option value="mistral">Mistral</option><option value="xai">xAI (Grok)</option></select>
  <input id="model" placeholder="Model (opsional, kosongkan untuk default)">
  <button id="saveKey" type="button">Simpan & mulai chat</button>
</div>
<div id="log"></div>
<form id="f"><textarea id="msg" placeholder="Tulis pesan… (Enter kirim, Shift+Enter baris baru)"></textarea><button>Kirim</button></form>
<script>
const CSRF = <?= json_encode($_SESSION['csrf']) ?>;
const log = document.getElementById('log'), msg = document.getElementById('msg'), info = document.getElementById('info'), setup = document.getElementById('setup');
const post = (data) => fetch(location.pathname, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({...data, csrf: CSRF})}).then(r => r.json());
const add = (cls, text) => { const d = document.createElement('div'); d.className = 'm ' + cls; d.textContent = text; log.appendChild(d); log.scrollTop = log.scrollHeight; return d; };
document.getElementById('keyBtn').onclick = () => { setup.hidden = !setup.hidden; };
document.getElementById('resetBtn').onclick = async () => { await post({action:'reset'}); log.innerHTML = ''; };
document.getElementById('saveKey').onclick = async () => {
  const r = await post({action:'key', api_key: document.getElementById('key').value, provider: document.getElementById('prov').value, model: document.getElementById('model').value});
  if (r.ok) { setup.hidden = true; info.textContent = r.provider + ' · ' + r.model; } else add('e', r.error);
};
document.getElementById('f').onsubmit = async (e) => {
  e.preventDefault(); const text = msg.value.trim(); if (!text) return;
  msg.value = ''; add('u', text); const wait = add('a', '…');
  try { const r = await post({action:'chat', message: text});
    if (r.ok) { wait.textContent = r.reply; info.textContent = r.provider + ' · ' + r.model + (r.usage && r.usage.prompt_tokens ? ` · ${r.usage.prompt_tokens}+${r.usage.completion_tokens} token` : ''); }
    else { wait.remove(); add('e', r.error); } } catch (err) { wait.remove(); add('e', 'Koneksi gagal: ' + err.message); }
};
msg.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); document.getElementById('f').requestSubmit(); } });
</script>
</body>
</html>
