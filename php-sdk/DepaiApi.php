<?php
/**
 * ============================================================================
 *  DEPAI API — Class PHP resmi untuk DEPAI AI
 * ============================================================================
 *  Base URL : https://depai-v2.vercel.app/api/v1
 *  Docs     : https://depai-v2.vercel.app/docs?s=php
 *  Versi    : 1.0.0
 *
 *  API key BEBAS dari provider AI mana pun — jenisnya terdeteksi otomatis:
 *    ChatGPT / OpenAI   sk-proj-...  / sk-...
 *    Claude / Anthropic sk-ant-...
 *    Google Gemini      AIza...
 *    DeepSeek           sk- + 32 karakter hex
 *    OpenRouter         sk-or-...
 *    Groq               gsk_...
 *    xAI (Grok)         xai-...
 *    Mistral            32 karakter
 *
 *  Cara kerja: class ini mengirim permintaan ke server DEPAI (domain DEPAI),
 *  lalu server DEPAI meneruskannya ke provider AI sesuai API key kamu.
 *  API key tidak disimpan oleh server DEPAI (hanya hash-nya untuk memisahkan sesi).
 *
 *  Kebutuhan: PHP 7.4+ dengan ekstensi curl & json. Tanpa Composer.
 *
 *  Contoh singkat:
 *      require 'DepaiApi.php';
 *      $api = new DepaiApi('API_KEY_AI_KAMU');
 *      $res = $api->chat('Halo DEPAI');
 *      echo $res->reply;
 * ============================================================================
 */

class DepaiApiException extends RuntimeException
{
    /** @var string kode error dari server, mis. invalid_key, insufficient_credit, rate_limited */
    public $errorCode;
    /** @var int HTTP status */
    public $httpStatus;
    /** @var mixed respons mentah */
    public $response;

    public function __construct($message, $errorCode = 'error', $httpStatus = 0, $response = null)
    {
        parent::__construct($message, (int)$httpStatus);
        $this->errorCode = $errorCode;
        $this->httpStatus = (int)$httpStatus;
        $this->response = $response;
    }
}

class DepaiApi
{
    const VERSION = '1.0.0';

    /** URL API DEPAI (domain DEPAI) */
    public $api_url = 'https://depai-v2.vercel.app/api/v1';

    /** API key AI milikmu (ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, xAI) */
    public $api_key = '';

    /** Provider: 'auto' (deteksi otomatis) atau openai | anthropic | gemini | deepseek | openrouter | groq | mistral | xai */
    public $provider = 'auto';

    /** Model (kosong = model default provider) */
    public $model = '';

    /** Session default untuk riwayat & ingatan (kosong = tanpa riwayat) */
    public $session = '';

    /** Instruksi sistem / kepribadian bot (kosong = default DEPAI) */
    public $system = '';

    /** Batas waktu request (detik) */
    public $timeout = 120;

    /** Lempar exception saat error (true) atau kembalikan objek {ok:false, error:{...}} (false) */
    public $throw_errors = true;

    /** Jumlah percobaan ulang otomatis untuk error sementara (429/5xx/koneksi) */
    public $retries = 2;

    /** Respons terakhir (objek) & info HTTP terakhir */
    public $last_response = null;
    public $last_http_code = 0;

    public function __construct($api_key = '', array $options = [])
    {
        $this->api_key = (string)$api_key;
        foreach (['api_url', 'provider', 'model', 'session', 'system', 'timeout', 'throw_errors', 'retries'] as $opt) {
            if (array_key_exists($opt, $options)) {
                $this->$opt = $options[$opt];
            }
        }
        $this->api_url = rtrim($this->api_url, '/');
        if (!function_exists('curl_init')) {
            throw new DepaiApiException('Ekstensi PHP curl belum aktif. Aktifkan extension=curl di php.ini.', 'missing_curl');
        }
    }

    /* ------------------------------------------------------------------
     *  INFO
     * ------------------------------------------------------------------ */

    /** Info API DEPAI (tidak butuh key). */
    public function info()
    {
        return $this->connect(['action' => 'info'], false);
    }

    /** Daftar provider yang didukung + model default. */
    public function providers()
    {
        return $this->connect(['action' => 'providers'], false);
    }

    /** Deteksi jenis API key (tanpa memanggil provider). */
    public function detect($api_key = null)
    {
        return $this->connect(['action' => 'detect', 'key' => $api_key !== null ? $api_key : $this->api_key]);
    }

    /** Uji API key langsung ke provider (seperti cek saldo di panel). */
    public function check()
    {
        return $this->connect($this->base(['action' => 'check']));
    }

    /** Daftar model yang bisa dipakai API key ini. */
    public function models()
    {
        return $this->connect($this->base(['action' => 'models']));
    }

    /* ------------------------------------------------------------------
     *  CHAT
     * ------------------------------------------------------------------ */

    /**
     * Kirim pesan ke DEPAI.
     * @param string $message
     * @param array  $data  opsi: session, model, provider, system, temperature, max_tokens, memory (array)
     * @return object {ok, reply, provider, provider_name, model, session, usage{prompt_tokens, completion_tokens, total_tokens}, memory[], time_ms}
     */
    public function chat($message, array $data = [])
    {
        $post = $this->base(['action' => 'chat', 'message' => (string)$message], $data, true);
        return $this->connect($post);
    }

    /** Sama seperti chat(), tapi langsung mengembalikan teks jawaban. */
    public function ask($message, array $data = [])
    {
        $res = $this->chat($message, $data);
        return isset($res->reply) ? $res->reply : '';
    }

    /**
     * Chat dengan riwayat percakapan sendiri (format OpenAI).
     * @param array $messages [['role'=>'system|user|assistant','content'=>'...'], ...]
     */
    public function messages(array $messages, array $data = [])
    {
        $post = $this->base(['action' => 'chat', 'messages' => $messages], $data, true);
        unset($post['session']);
        return $this->connect($post, true, true);
    }

    /**
     * Streaming: teks jawaban dikirim sepotong-sepotong ke $onDelta.
     * @param callable $onDelta function(string $potongan) {}
     * @return object event 'done' {reply, usage, ...}
     */
    public function stream($message, callable $onDelta, array $data = [])
    {
        $post = $this->base(['action' => 'chat', 'message' => (string)$message, 'stream' => 1], $data, true);
        return $this->connectStream($post, $onDelta);
    }

    /* ------------------------------------------------------------------
     *  INGATAN & SESI
     * ------------------------------------------------------------------ */

    /** Lihat ingatan sesi. */
    public function memory($session = null)
    {
        return $this->connect($this->base(['action' => 'memory', 'session' => $this->sess($session)]));
    }

    /** Simpan ingatan (string atau array string). */
    public function remember($text, $session = null)
    {
        $post = $this->base(['action' => 'remember', 'session' => $this->sess($session)]);
        $post['memory'] = is_array($text) ? array_values($text) : [(string)$text];
        return $this->connect($post, true, true);
    }

    /** Hapus ingatan yang mengandung kata kunci. */
    public function forget($keyword, $session = null)
    {
        return $this->connect($this->base(['action' => 'forget', 'text' => (string)$keyword, 'session' => $this->sess($session)]));
    }

    /** Hapus semua ingatan sesi. */
    public function clearMemory($session = null)
    {
        return $this->connect($this->base(['action' => 'memory_clear', 'session' => $this->sess($session)]));
    }

    /** Lihat riwayat percakapan sesi. */
    public function history($session = null)
    {
        return $this->connect($this->base(['action' => 'history', 'session' => $this->sess($session)]));
    }

    /** Mulai percakapan baru (riwayat dihapus, ingatan tetap). */
    public function reset($session = null)
    {
        return $this->connect($this->base(['action' => 'reset', 'session' => $this->sess($session)]));
    }

    /* ------------------------------------------------------------------
     *  KONEKSI (internal)
     * ------------------------------------------------------------------ */

    private function sess($session)
    {
        $s = $session !== null ? $session : $this->session;
        return $s !== '' ? (string)$s : 'default';
    }

    private function base(array $post, array $data = [], $chat = false)
    {
        $post = array_merge(['key' => $this->api_key], $post);
        if ($this->provider && $this->provider !== 'auto') $post['provider'] = $this->provider;
        if ($chat) {
            if ($this->model !== '') $post['model'] = $this->model;
            if ($this->session !== '') $post['session'] = $this->session;
            if ($this->system !== '') $post['system'] = $this->system;
        }
        foreach ($data as $k => $v) {
            if ($v !== null && $v !== '') $post[$k] = $v;
        }
        return $post;
    }

    /**
     * Kirim POST ke API DEPAI.
     * @param bool $needKey  wajib ada API key
     * @param bool $json     kirim sebagai JSON (untuk data bertingkat), selain itu form-urlencoded seperti panel SMM
     */
    private function connect(array $post, $needKey = true, $json = false)
    {
        if ($needKey && trim((string)($post['key'] ?? '')) === '') {
            return $this->fail('API key belum diisi. Contoh: new DepaiApi("sk-ant-xxxx").', 'missing_key', 0, null);
        }
        if (isset($post['memory']) || isset($post['messages'])) $json = true;

        $attempt = 0;
        while (true) {
            $attempt++;
            $ch = curl_init($this->api_url);
            $headers = ['Accept: application/json', 'User-Agent: DepaiApi-PHP/' . self::VERSION];
            if ($json) {
                $body = json_encode($post, JSON_UNESCAPED_UNICODE);
                $headers[] = 'Content-Type: application/json';
            } else {
                $body = http_build_query($post);
                $headers[] = 'Content-Type: application/x-www-form-urlencoded';
            }
            curl_setopt_array($ch, [
                CURLOPT_POST => true,
                CURLOPT_POSTFIELDS => $body,
                CURLOPT_HTTPHEADER => $headers,
                CURLOPT_RETURNTRANSFER => true,
                CURLOPT_FOLLOWLOCATION => false,
                CURLOPT_CONNECTTIMEOUT => 20,
                CURLOPT_TIMEOUT => (int)$this->timeout,
                CURLOPT_SSL_VERIFYPEER => true,
                CURLOPT_SSL_VERIFYHOST => 2,
            ]);
            $result = curl_exec($ch);
            $errno = curl_errno($ch);
            $error = curl_error($ch);
            $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
            curl_close($ch);
            $this->last_http_code = $code;

            $temporary = $errno || $code === 429 || $code >= 500;
            if ($temporary && $attempt <= (int)$this->retries) {
                usleep((int)(400000 * $attempt));
                continue;
            }
            if ($errno) {
                return $this->fail("Gagal terhubung ke DEPAI API: $error", 'connection_error', 0, null);
            }
            $res = json_decode((string)$result);
            $this->last_response = $res;
            if (!is_object($res)) {
                return $this->fail("Respons DEPAI API tidak valid (HTTP $code).", 'invalid_response', $code, $result);
            }
            if (empty($res->ok)) {
                $msg = isset($res->error->message) ? $res->error->message : "Permintaan gagal (HTTP $code).";
                $ec = isset($res->error->code) ? $res->error->code : 'error';
                return $this->fail($msg, $ec, $code, $res);
            }
            return $res;
        }
    }

    private function connectStream(array $post, callable $onDelta)
    {
        if (trim((string)($post['key'] ?? '')) === '') {
            return $this->fail('API key belum diisi.', 'missing_key', 0, null);
        }
        $buffer = '';
        $done = null;
        $error = null;
        $ch = curl_init($this->api_url);
        curl_setopt_array($ch, [
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => json_encode($post, JSON_UNESCAPED_UNICODE),
            CURLOPT_HTTPHEADER => ['Content-Type: application/json', 'Accept: text/event-stream', 'User-Agent: DepaiApi-PHP/' . self::VERSION],
            CURLOPT_CONNECTTIMEOUT => 20,
            CURLOPT_TIMEOUT => (int)$this->timeout,
            CURLOPT_SSL_VERIFYPEER => true,
            CURLOPT_WRITEFUNCTION => function ($ch, $chunk) use (&$buffer, &$done, &$error, $onDelta) {
                $buffer .= $chunk;
                while (($pos = strpos($buffer, "\n\n")) !== false) {
                    $block = substr($buffer, 0, $pos);
                    $buffer = substr($buffer, $pos + 2);
                    foreach (explode("\n", $block) as $line) {
                        if (strpos($line, 'data:') !== 0) continue;
                        $data = trim(substr($line, 5));
                        if ($data === '' || $data === '[DONE]') continue;
                        $ev = json_decode($data);
                        if (!is_object($ev)) {
                            if (stripos($data, '"ok":false') !== false) $error = json_decode($data);
                            continue;
                        }
                        $type = isset($ev->type) ? $ev->type : '';
                        if ($type === 'delta') $onDelta($ev->delta);
                        elseif ($type === 'done') $done = $ev;
                        elseif ($type === 'error' || (isset($ev->ok) && !$ev->ok)) $error = $ev;
                    }
                }
                return strlen($chunk);
            },
        ]);
        curl_exec($ch);
        $errno = curl_errno($ch);
        $cerr = curl_error($ch);
        $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
        curl_close($ch);
        $this->last_http_code = $code;
        if ($errno) return $this->fail("Gagal terhubung ke DEPAI API: $cerr", 'connection_error', 0, null);
        if ($code >= 400 && !$error) {
            $error = json_decode($buffer);
        }
        if ($error) {
            $msg = isset($error->error->message) ? $error->error->message : 'Streaming gagal.';
            $ec = isset($error->error->code) ? $error->error->code : 'error';
            return $this->fail($msg, $ec, $code, $error);
        }
        $this->last_response = $done;
        return $done ?: $this->fail('Streaming berakhir tanpa jawaban.', 'empty_response', $code, null);
    }

    private function fail($message, $code, $http, $response)
    {
        if ($this->throw_errors) {
            throw new DepaiApiException($message, $code, $http, $response);
        }
        return (object)['ok' => false, 'error' => (object)['code' => $code, 'message' => $message, 'status' => $http]];
    }
}
