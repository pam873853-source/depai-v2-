# DEPAI PHP SDK

Kode PHP khusus DEPAI. Pakai **API key AI dari mana saja** — ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, atau xAI (Grok). Jenis key terdeteksi otomatis, jadi cukup tempel key-nya.

Ada dua cara pakai:

1. **`DepaiApi.php` (disarankan)** — memanggil server DEPAI di **`https://depai-v2.vercel.app/api/v1`**. Riwayat & ingatan disimpan di server DEPAI per session.
2. **`DepaiAI.php`** — langsung ke provider AI dari server kamu sendiri (tanpa lewat DEPAI).

Kebutuhan: PHP 7.4+ dengan ekstensi `curl`. Tanpa Composer.

**Download:** [depai-php-sdk.zip (Google Drive)](https://drive.google.com/uc?export=download&id=1BZjlCH5NYHiIpyPygA3EBKILjmazJ-ud)

## Cara cepat (tanpa menulis kode)

1. Download & ekstrak `depai-php-sdk.zip`.
2. Upload folder `php-sdk` ke hosting (mis. `public_html/php-sdk`), atau jalankan `php -S localhost:8080` di folder itu.
3. Buka folder tersebut di browser, tempel API key AI kamu — AI chat milikmu langsung jalan.
4. Opsional: salin `config.example.php` menjadi `config.php` dan isi `api_key` agar tidak perlu menempel ulang.

Pasang di website PHP sendiri cukup 3 baris:

```php
<?php
require 'php-sdk/DepaiApi.php';
echo (new DepaiApi('API_KEY_AI_KAMU'))->ask('Halo, kenalin dirimu dong');
```

## DEPAI API — https://depai-v2.vercel.app/api/v1

### Uji langsung dengan cURL

```bash
curl -X POST https://depai-v2.vercel.app/api/v1/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: API_KEY_AI_KAMU" \
  -d '{"message": "Halo DEPAI", "session": "user-123"}'
```

`X-API-Key` diisi API key AI milikmu (mis. `sk-ant-…` Claude, `sk-proj-…` ChatGPT, `AIza…` Gemini). Header `X-DEPAI-Key` dan `Authorization: Bearer …` juga diterima.

Gaya panel (seperti API panel SMM) — satu URL, field `key` + `action`, form biasa:

```bash
curl -X POST https://depai-v2.vercel.app/api/v1 \
  -d "key=API_KEY_AI_KAMU" -d "action=chat" -d "message=Halo DEPAI" -d "session=user-123"
```

Hasil:

```json
{
  "ok": true,
  "provider": "anthropic",
  "provider_name": "Claude / Anthropic",
  "model": "claude-haiku-5-5",
  "session": "user-123",
  "reply": "Halo! Ada yang bisa aku bantu?",
  "usage": {"prompt_tokens": 52, "completion_tokens": 11, "total_tokens": 63},
  "memory": [],
  "time_ms": 820
}
```

Contoh lain:

```bash
# info & daftar provider (tanpa key)
curl https://depai-v2.vercel.app/api/v1
curl https://depai-v2.vercel.app/api/v1/providers

# cek key & daftar model
curl -X POST https://depai-v2.vercel.app/api/v1/check  -H "X-API-Key: API_KEY_AI_KAMU"
curl -X POST https://depai-v2.vercel.app/api/v1/models -H "X-API-Key: API_KEY_AI_KAMU"

# pilih model / provider sendiri
curl -X POST https://depai-v2.vercel.app/api/v1/chat -H "Content-Type: application/json" -H "X-API-Key: API_KEY_AI_KAMU" \
  -d '{"message": "Buat puisi pendek", "model": "gpt-6.1-terra", "max_tokens": 300, "temperature": 0.9}'

# streaming (Server-Sent Events)
curl -N -X POST https://depai-v2.vercel.app/api/v1/chat -H "Content-Type: application/json" -H "X-API-Key: API_KEY_AI_KAMU" \
  -d '{"message": "Ceritakan Bali", "stream": true}'

# ingatan
curl -X POST https://depai-v2.vercel.app/api/v1/remember -H "Content-Type: application/json" -H "X-API-Key: API_KEY_AI_KAMU" \
  -d '{"session": "user-123", "memory": ["Nama pengguna Bos", "Suka jawaban singkat"]}'
```

### Daftar action / endpoint

| Action (`POST /api/v1`) | REST | Field | Fungsi |
|---|---|---|---|
| `info` | `GET /api/v1` | – | Info API |
| `providers` | `GET /api/v1/providers` | – | Provider & model default |
| `detect` | `POST /api/v1/detect` | key | Deteksi jenis key |
| `check` | `POST /api/v1/check` | key | Uji key ke provider |
| `models` | `POST /api/v1/models` | key | Daftar model milik key |
| `chat` | `POST /api/v1/chat` | key, message / messages, session, provider, model, system, temperature, max_tokens, stream, memory[] | Chat |
| `memory` | `POST /api/v1/memory` | key, session | Lihat ingatan |
| `remember` | `POST /api/v1/remember` | key, session, memory[] / text | Simpan ingatan |
| `forget` | `POST /api/v1/forget` | key, session, text | Hapus ingatan berisi kata kunci |
| `memory_clear` | `POST /api/v1/memory_clear` | key, session | Hapus semua ingatan |
| `history` | `POST /api/v1/history` | key, session | Lihat riwayat |
| `reset` | `POST /api/v1/reset` | key, session | Percakapan baru (ingatan tetap) |

Di chat, pesan `ingat …` dan `lupakan …` langsung mengubah ingatan tanpa memakai token.

### Kode error

| `error.code` | HTTP | Arti |
|---|---|---|
| `missing_key` | 401 | API key tidak dikirim |
| `invalid_key` | 401 | Key salah / tidak aktif (ditolak provider) |
| `insufficient_credit` | 402 | Saldo provider habis |
| `model_not_found` | 404 | Nama model salah |
| `rate_limited` | 429 | Terlalu banyak permintaan / kuota provider habis |
| `unknown_provider` | 400 | Jenis key tidak dikenali — kirim `provider` |
| `validation_error` | 422 | Input tidak valid |
| `provider_error` | 502 | Provider AI sedang bermasalah |

### Class PHP (`DepaiApi.php`)

```php
<?php
require 'DepaiApi.php';

$api = new DepaiApi('API_KEY_AI_KAMU');      // key dari provider mana pun
$api->session = 'user-123';                   // riwayat & ingatan per pengguna
// $api->model = 'gpt-6.1-terra';  $api->provider = 'openai';  $api->system = 'Kamu CS toko kopi.';

try {
    $api->remember('Nama pengguna Bos');
    $res = $api->chat('Halo, siapa namaku?');
    echo $res->reply;                          // jawaban
    echo $res->usage->total_tokens;            // token terpakai

    echo $api->ask('Kasih 3 ide nama toko kopi');   // langsung teks

    $api->stream('Ceritakan Bali', function ($potongan) { echo $potongan; flush(); });

    print_r($api->providers());  print_r($api->check());  print_r($api->models());
    print_r($api->memory());     $api->forget('Bos');     $api->reset();
} catch (DepaiApiException $e) {
    echo "Error {$e->errorCode}: {$e->getMessage()}";
}
```

Contoh lengkap ada di `contoh-api.php`. Uji coba otomatis:

```bash
php tes-api.php                    # uji server DEPAI (info, provider, deteksi key, penolakan key palsu)
php tes-api.php API_KEY_AI_KAMU    # + uji chat, streaming, ingatan dengan key-mu
```

## Isi folder

| File | Fungsi |
|---|---|
| `DepaiApi.php` | Class untuk DEPAI API (`https://depai-v2.vercel.app/api/v1`) |
| `contoh-api.php` | Contoh lengkap semua fitur DepaiApi |
| `tes-api.php` | Uji coba otomatis |
| `DepaiAI.php` | Library langsung ke provider (class `DepaiAI`) |
| `config.example.php` | Contoh konfigurasi — salin jadi `config.php` |
| `index.php` | Halaman chat web (bisa tempel API key langsung di halaman) |
| `api.php` | REST API JSON untuk aplikasi/website kamu |
| `cli.php` | Chat dari terminal dengan streaming |
| `bootstrap.php` | Helper bersama (config + perintah ingatan) |

## Cara pakai DepaiAI.php (langsung ke provider)

```bash
cp config.example.php config.php      # lalu isi api_key, atau:
export DEPAI_API_KEY="sk-ant-xxxx"    # key dari provider mana saja
php -S localhost:8080                 # buka http://localhost:8080
php cli.php                           # atau chat lewat terminal
```

Di hosting biasa (cPanel/Apache), cukup upload folder ini. File `.htaccess` sudah melindungi `config.php` dan folder `data/`.

## Jenis API key yang didukung

| Provider | Contoh awalan key | Model default |
|---|---|---|
| ChatGPT / OpenAI | `sk-proj-…`, `sk-…` | `gpt-6-luna` |
| Claude / Anthropic | `sk-ant-…` | `claude-haiku-5-5` |
| Gemini / Google | `AIza…` | `gemini-3.8-flash` |
| DeepSeek | `sk-` + 32 karakter hex | `deepseek-chat` |
| OpenRouter | `sk-or-…` | `openrouter/auto` |
| Groq | `gsk_…` | `llama-3.3-70b-versatile` |
| xAI (Grok) | `xai-…` | `grok-3-mini` |
| Mistral | 32 karakter | `mistral-small-latest` |

Kalau deteksi salah (misalnya key DeepSeek berformat baru), tulis provider-nya: `['provider' => 'deepseek']`. Nama lain juga diterima: `chatgpt`, `gpt`, `claude`, `google`, `grok`.

## Contoh kode

```php
<?php
require 'DepaiAI.php';

// 1. Pertanyaan sekali jalan
$ai = new DepaiAI('sk-ant-xxxx');            // Claude, terdeteksi otomatis
echo $ai->ask('Jelaskan REST API dalam 2 kalimat');

// 2. Percakapan dengan ingatan
$ai = new DepaiAI(getenv('DEPAI_API_KEY'), ['model' => 'gpt-6.1-terra']);
$ai->remember('Nama pengguna Bos, suka jawaban singkat');
echo $ai->chat('Halo, siapa namaku?');
echo $ai->chat('Buatkan fungsi PHP untuk cek email valid');

// 3. Streaming
$ai->stream('Ceritakan sejarah Bali singkat', function (string $potongan) {
    echo $potongan; flush();
});

// 4. Simpan & muat sesi (mis. ke database/file)
$simpan = ['history' => $ai->history(), 'memory' => $ai->memory()];
$ai2 = (new DepaiAI($key))->setHistory($simpan['history'])->setMemory($simpan['memory']);

// 5. Penanganan error
try {
    echo $ai->chat('Halo');
} catch (DepaiAIException $e) {
    echo 'Gagal: ' . $e->getMessage();      // pesan bahasa Indonesia, mis. "API key salah..."
}
echo json_encode($ai->usage());              // {"prompt_tokens":..,"completion_tokens":..}
```

Opsi konstruktor: `provider`, `model`, `system`, `temperature`, `max_tokens`, `base_url`, `timeout`, `history_chars`. Riwayat dipangkas otomatis (`history_chars`, default 6000 karakter) supaya pemakaian token tetap hemat.

## REST API sendiri (`api.php`, opsional)

Kalau ingin API di hosting sendiri (bukan domain DEPAI), upload folder ini lalu panggil `api.php`:

```bash
curl -X POST https://hosting-kamu.com/php-sdk/api.php \
  -H "Content-Type: application/json" \
  -H "X-DEPAI-Key: kunci-akses-kamu" \
  -d '{"message": "Halo DEPAI", "session": "user-123"}'
```

Hasil:

```json
{"ok": true, "reply": "Halo! Ada yang bisa aku bantu?", "provider": "anthropic", "model": "claude-haiku-5-5", "usage": {"prompt_tokens": 52, "completion_tokens": 11}}
```

- `session` (opsional): id bebas. Riwayat dan ingatan disimpan per sesi di folder `data/`.
- `model` (opsional): ganti model per permintaan.
- Kirim `"ingat …"` untuk menyimpan ingatan dan `"lupakan …"` untuk menghapusnya (tanpa memakai token).
- Isi `access_key` di `config.php` supaya API kamu tidak dipakai orang lain.

Contoh memanggil dari JavaScript:

```js
const r = await fetch('/depai/api.php', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'X-DEPAI-Key': 'kunci-akses-kamu' },
  body: JSON.stringify({ message: 'Halo', session: 'user-123' }),
});
console.log((await r.json()).reply);
```

## Keamanan

- Jangan taruh API key di kode JavaScript/frontend. Simpan di `config.php` atau environment variable.
- `config.php` dan `data/` sudah diabaikan Git (`.gitignore`) dan diblokir dari web (`.htaccess`). Di Nginx, tambahkan aturan `deny` untuk keduanya.
- Di `index.php`, key yang ditempel hanya disimpan di sesi PHP browser itu, tidak ditulis ke file.
