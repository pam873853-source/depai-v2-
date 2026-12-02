# DEPAI PHP SDK

Kode PHP khusus DEPAI. Satu file inti (`DepaiAI.php`) yang bisa memakai **API key AI dari mana saja** — ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, atau xAI (Grok). Jenis key terdeteksi otomatis, jadi cukup tempel key-nya.

- Tanpa Composer, tanpa library tambahan (cukup PHP 7.4+ dengan ekstensi `curl`).
- Chat biasa, streaming (teks muncul bertahap), riwayat percakapan, dan **ingatan** (preferensi pengguna).
- Siap pakai: halaman chat web (`index.php`), REST API (`api.php`), dan chat terminal (`cli.php`).

## Isi folder

| File | Fungsi |
|---|---|
| `DepaiAI.php` | Library inti (class `DepaiAI`) |
| `config.example.php` | Contoh konfigurasi — salin jadi `config.php` |
| `index.php` | Halaman chat web (bisa tempel API key langsung di halaman) |
| `api.php` | REST API JSON untuk aplikasi/website kamu |
| `cli.php` | Chat dari terminal dengan streaming |
| `bootstrap.php` | Helper bersama (config + perintah ingatan) |

## Cara pakai cepat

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
| ChatGPT / OpenAI | `sk-proj-…`, `sk-…` | `gpt-4o-mini` |
| Claude / Anthropic | `sk-ant-…` | `claude-haiku-4-5` |
| Gemini / Google | `AIza…` | `gemini-2.5-flash` |
| DeepSeek | `sk-` + 32 karakter hex | `deepseek-chat` |
| OpenRouter | `sk-or-…` | `openai/gpt-4o-mini` |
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
$ai = new DepaiAI(getenv('DEPAI_API_KEY'), ['model' => 'gpt-4o']);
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

## REST API (`api.php`)

```bash
curl -X POST https://domainkamu.com/depai/api.php \
  -H "Content-Type: application/json" \
  -H "X-DEPAI-Key: kunci-akses-kamu" \
  -d '{"message": "Halo DEPAI", "session": "user-123"}'
```

Hasil:

```json
{"ok": true, "reply": "Halo! Ada yang bisa aku bantu?", "provider": "anthropic", "model": "claude-haiku-4-5", "usage": {"prompt_tokens": 52, "completion_tokens": 11}}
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
