<?php
/**
 * DEPAI AI — PHP SDK (satu file, tanpa Composer)
 * ------------------------------------------------------------------
 * Pakai API key AI mana saja: ChatGPT (OpenAI), Claude (Anthropic), Gemini (Google),
 * DeepSeek, OpenRouter, Groq, Mistral, atau xAI (Grok). Provider terdeteksi otomatis
 * dari bentuk API key, atau bisa dipilih manual.
 *
 *   require 'DepaiAI.php';
 *   $ai = new DepaiAI('sk-ant-...');            // Claude (otomatis)
 *   echo $ai->chat('Halo, kamu siapa?');
 *
 * Fitur: ingatan percakapan (riwayat), memori preferensi, hemat token (riwayat dipangkas),
 * streaming, ganti model, dan pesan error yang jelas dalam Bahasa Indonesia.
 * Butuh PHP 7.4+ dengan ekstensi curl & json.
 *
 * Lisensi: MIT — DEPAI AI "Your Intelligence. Your Creation. Your DEPAI."
 */

class DepaiAIException extends RuntimeException
{
    /** @var int */
    public $status;
    /** @var string */
    public $provider;

    public function __construct(string $message, int $status = 0, string $provider = '')
    {
        parent::__construct($message, $status);
        $this->status = $status;
        $this->provider = $provider;
    }
}

class DepaiAI
{
    const VERSION = '1.0.0';

    /** Provider yang didukung: [format API, base URL, model default] */
    const PROVIDERS = [
        'openai'     => ['openai',    'https://api.openai.com/v1',                       'gpt-6-luna'],
        'deepseek'   => ['openai',    'https://api.deepseek.com/v1',                     'deepseek-chat'],
        'openrouter' => ['openai',    'https://openrouter.ai/api/v1',                    'openrouter/auto'],
        'groq'       => ['openai',    'https://api.groq.com/openai/v1',                  'llama-3.3-70b-versatile'],
        'mistral'    => ['openai',    'https://api.mistral.ai/v1',                       'mistral-small-latest'],
        'xai'        => ['openai',    'https://api.x.ai/v1',                             'grok-3-mini'],
        'anthropic'  => ['anthropic', 'https://api.anthropic.com/v1',                    'claude-haiku-5-5'],
        'gemini'     => ['gemini',    'https://generativelanguage.googleapis.com/v1beta', 'gemini-3.8-flash'],
    ];

    /** Nama lain yang boleh dipakai di opsi 'provider' */
    const ALIASES = [
        'chatgpt' => 'openai', 'gpt' => 'openai', 'claude' => 'anthropic', 'google' => 'gemini',
        'grok' => 'xai', 'x' => 'xai',
    ];

    const DEFAULT_SYSTEM = 'Kamu DEPAI, asisten AI dari DEPAI AI. Pakai bahasa pengguna (default Indonesia santai-sopan). '
        . 'Jawab langsung ke inti tanpa basa-basi; obrolan ringan cukup 1-3 kalimat. '
        . 'Kalau diminta kode/detail, beri lengkap & benar. Jujur bila tidak yakin.';

    /** @var string */ private $apiKey;
    /** @var string */ private $provider;
    /** @var string */ private $format;
    /** @var string */ private $baseUrl;
    /** @var string */ public $model;
    /** @var string */ public $system;
    /** @var float */  public $temperature;
    /** @var bool */   private $temperatureSet = false;
    /** @var int */    public $maxTokens;
    /** @var int */    public $timeout;
    /** @var int */    public $historyChars;
    /** @var array */  private $history = [];
    /** @var array */  private $memory = [];
    /** @var array */  private $lastUsage = [];

    /**
     * @param string $apiKey  API key dari provider AI mana saja
     * @param array  $options provider, model, system, temperature, max_tokens, base_url, timeout, history_chars
     */
    public function __construct(string $apiKey, array $options = [])
    {
        $apiKey = trim($apiKey);
        if ($apiKey === '') {
            throw new DepaiAIException('API key kosong. Isi API key dari OpenAI, Claude, Gemini, DeepSeek, OpenRouter, dll.');
        }
        if (!function_exists('curl_init')) {
            throw new DepaiAIException('Ekstensi PHP curl belum aktif. Aktifkan extension=curl di php.ini.');
        }
        $this->apiKey = $apiKey;
        $provider = strtolower((string)($options['provider'] ?? 'auto'));
        $provider = self::ALIASES[$provider] ?? $provider;
        if ($provider === '' || $provider === 'auto') {
            $provider = self::detectProvider($apiKey);
        }
        if (!isset(self::PROVIDERS[$provider])) {
            throw new DepaiAIException("Provider '$provider' tidak dikenal. Pilih: " . implode(', ', array_keys(self::PROVIDERS)));
        }
        [$format, $base, $model] = self::PROVIDERS[$provider];
        $this->provider = $provider;
        $this->format = $format;
        $this->baseUrl = rtrim((string)($options['base_url'] ?? $base), '/');
        $this->model = (string)($options['model'] ?? $model);
        $this->system = (string)($options['system'] ?? self::DEFAULT_SYSTEM);
        $this->temperature = (float)($options['temperature'] ?? 0.7);
        $this->temperatureSet = isset($options['temperature']);
        $this->maxTokens = (int)($options['max_tokens'] ?? 1024);
        $this->timeout = (int)($options['timeout'] ?? 90);
        $this->historyChars = (int)($options['history_chars'] ?? 6000); // hemat token: riwayat lama dipangkas
    }

    /** Tebak provider dari bentuk API key. */
    public static function detectProvider(string $key): string
    {
        $key = trim($key);
        if (strpos($key, 'sk-ant-') === 0) return 'anthropic';
        if (strpos($key, 'sk-or-') === 0) return 'openrouter';
        if (strpos($key, 'AIza') === 0) return 'gemini';
        if (strpos($key, 'gsk_') === 0) return 'groq';
        if (strpos($key, 'xai-') === 0) return 'xai';
        if (preg_match('/^sk-[a-f0-9]{32}$/', $key)) return 'deepseek'; // format key DeepSeek
        if (strpos($key, 'sk-') === 0) return 'openai';
        if (preg_match('/^[A-Za-z0-9]{32}$/', $key)) return 'mistral';
        throw new DepaiAIException('Jenis API key tidak dikenali. Tambahkan opsi provider, mis. new DepaiAI($key, ["provider" => "deepseek"]).');
    }

    public function provider(): string { return $this->provider; }
    public function usage(): array { return $this->lastUsage; }
    public function history(): array { return $this->history; }
    public function setHistory(array $history): self { $this->history = array_values($history); return $this; }
    public function reset(): self { $this->history = []; return $this; }

    /** Simpan memori jangka panjang (preferensi / konteks proyek) — ikut dikirim di setiap chat. */
    public function remember(string $fact): self
    {
        $fact = trim($fact);
        if ($fact !== '' && !in_array($fact, $this->memory, true)) $this->memory[] = $fact;
        return $this;
    }
    public function forget(string $keyword): self
    {
        $this->memory = array_values(array_filter($this->memory, function ($m) use ($keyword) {
            return stripos($m, $keyword) === false;
        }));
        return $this;
    }
    public function memory(): array { return $this->memory; }
    public function setMemory(array $memory): self { $this->memory = array_values($memory); return $this; }

    /**
     * Kirim pesan dan dapatkan jawaban (riwayat percakapan diingat otomatis).
     * @param array $options model, temperature, max_tokens, system, remember (bool, default true)
     */
    public function chat(string $message, array $options = []): string
    {
        $messages = $this->buildMessages($message);
        $data = $this->request($this->payload($messages, $options, false));
        $text = $this->parseText($data);
        if ($options['remember'] ?? true) $this->push($message, $text);
        return $text;
    }

    /**
     * Streaming: $onToken dipanggil untuk setiap potongan teks. Mengembalikan jawaban lengkap.
     */
    public function stream(string $message, callable $onToken, array $options = []): string
    {
        $messages = $this->buildMessages($message);
        $full = '';
        $this->request($this->payload($messages, $options, true), function (array $ev) use (&$full, $onToken) {
            $piece = $this->parseDelta($ev);
            if ($piece !== '') {
                $full .= $piece;
                $onToken($piece);
            }
        });
        if ($options['remember'] ?? true) $this->push($message, $full);
        return $full;
    }

    /** Pertanyaan sekali jalan tanpa mengubah riwayat. */
    public function ask(string $message, array $options = []): string
    {
        return $this->chat($message, ['remember' => false] + $options);
    }

    // ------------------------------------------------------------------ internal
    private function systemText(array $options): string
    {
        $s = (string)($options['system'] ?? $this->system);
        if ($this->memory) {
            $s .= "\nINGATAN tentang pengguna (pakai bila relevan):\n- " . implode("\n- ", $this->memory);
        }
        return $s;
    }

    private function buildMessages(string $message): array
    {
        // hemat token: kirim riwayat terbaru saja (maks history_chars karakter)
        $out = [];
        $used = strlen($message);
        for ($i = count($this->history) - 1; $i >= 0; $i--) {
            $len = strlen($this->history[$i]['content']);
            if ($used + $len > $this->historyChars) break;
            $used += $len;
            array_unshift($out, $this->history[$i]);
        }
        if ($out && $out[0]['role'] === 'assistant') array_shift($out);
        $out[] = ['role' => 'user', 'content' => $message];
        return $out;
    }

    private function push(string $user, string $assistant): void
    {
        $this->history[] = ['role' => 'user', 'content' => $user];
        $this->history[] = ['role' => 'assistant', 'content' => $assistant];
        if (count($this->history) > 60) $this->history = array_slice($this->history, -60);
    }

    private function payload(array $messages, array $options, bool $stream): array
    {
        $model = (string)($options['model'] ?? $this->model);
        $temp = (float)($options['temperature'] ?? $this->temperature);
        $max = (int)($options['max_tokens'] ?? $this->maxTokens);
        $system = $this->systemText($options);

        if ($this->format === 'anthropic') {
            $body = ['model' => $model, 'system' => $system, 'messages' => $messages, 'max_tokens' => $max, 'temperature' => $temp];
            if ($stream) $body['stream'] = true;
            return ['url' => $this->baseUrl . '/messages', 'body' => $body, 'headers' => [
                'x-api-key: ' . $this->apiKey, 'anthropic-version: 2023-06-01']];
        }
        if ($this->format === 'gemini') {
            $contents = [];
            foreach ($messages as $m) {
                $contents[] = ['role' => $m['role'] === 'assistant' ? 'model' : 'user', 'parts' => [['text' => $m['content']]]];
            }
            $body = ['contents' => $contents, 'systemInstruction' => ['parts' => [['text' => $system]]],
                'generationConfig' => ['temperature' => $temp, 'maxOutputTokens' => $max]];
            $action = $stream ? ':streamGenerateContent?alt=sse' : ':generateContent';
            return ['url' => $this->baseUrl . '/models/' . rawurlencode($model) . $action, 'body' => $body,
                'headers' => ['x-goog-api-key: ' . $this->apiKey]];
        }
        // format OpenAI (ChatGPT, DeepSeek, OpenRouter, Groq, Mistral, xAI)
        $body = ['model' => $model, 'messages' => array_merge([['role' => 'system', 'content' => $system]], $messages)];
        if ($this->provider === 'openai') {
            // model OpenAI terbaru (GPT-5/6): max_completion_tokens, temperature hanya bila diatur manual
            $body['max_completion_tokens'] = max($max, 4096);
            if (isset($options['temperature']) || $this->temperatureSet) $body['temperature'] = $temp;
        } else {
            $body['temperature'] = $temp;
            $body['max_tokens'] = $max;
        }
        if ($stream) $body['stream'] = true;
        $headers = ['Authorization: Bearer ' . $this->apiKey];
        if ($this->provider === 'openrouter') {
            $headers[] = 'HTTP-Referer: https://depai-v2.vercel.app';
            $headers[] = 'X-Title: DEPAI PHP SDK';
        }
        return ['url' => $this->baseUrl . '/chat/completions', 'body' => $body, 'headers' => $headers];
    }

    private function request(array $req, ?callable $onEvent = null): array
    {
        $ch = curl_init($req['url']);
        $headers = array_merge(['Content-Type: application/json', 'User-Agent: DEPAI-PHP/' . self::VERSION], $req['headers']);
        $buffer = '';
        $raw = '';
        $opts = [
            CURLOPT_POST => true,
            CURLOPT_HTTPHEADER => $headers,
            CURLOPT_POSTFIELDS => json_encode($req['body'], JSON_UNESCAPED_UNICODE),
            CURLOPT_TIMEOUT => $this->timeout,
            CURLOPT_CONNECTTIMEOUT => 15,
        ];
        if ($onEvent) {
            $opts[CURLOPT_WRITEFUNCTION] = function ($ch, $chunk) use (&$buffer, &$raw, $onEvent) {
                $raw .= $chunk;
                $buffer .= $chunk;
                while (($pos = strpos($buffer, "\n")) !== false) {
                    $line = trim(substr($buffer, 0, $pos));
                    $buffer = substr($buffer, $pos + 1);
                    if (strpos($line, 'data:') !== 0) continue;
                    $json = trim(substr($line, 5));
                    if ($json === '' || $json === '[DONE]') continue;
                    $ev = json_decode($json, true);
                    if (is_array($ev)) $onEvent($ev);
                }
                return strlen($chunk);
            };
        } else {
            $opts[CURLOPT_RETURNTRANSFER] = true;
        }
        curl_setopt_array($ch, $opts);
        $result = curl_exec($ch);
        $status = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
        $err = curl_error($ch);
        curl_close($ch);
        if (!$onEvent) $raw = (string)$result;
        if ($result === false) {
            throw new DepaiAIException("Gagal terhubung ke {$this->provider}: $err", 0, $this->provider);
        }
        if ($status >= 400) {
            throw new DepaiAIException($this->friendlyError($status, $raw), $status, $this->provider);
        }
        if ($onEvent) return [];
        $data = json_decode($raw, true);
        if (!is_array($data)) {
            throw new DepaiAIException("Respons {$this->provider} tidak valid.", $status, $this->provider);
        }
        return $data;
    }

    private function friendlyError(int $status, string $raw): string
    {
        $data = json_decode($raw, true);
        $msg = $data['error']['message'] ?? ($data[0]['error']['message'] ?? ($data['message'] ?? substr($raw, 0, 300)));
        $hint = [
            400 => 'Permintaan tidak valid (cek nama model).',
            401 => 'API key salah atau sudah tidak aktif.',
            402 => 'Saldo/kredit API habis.',
            403 => 'API key tidak punya izin untuk model ini.',
            404 => 'Model atau endpoint tidak ditemukan (cek nama model).',
            429 => 'Terlalu banyak permintaan / kuota habis, coba lagi sebentar.',
        ][$status] ?? ($status >= 500 ? 'Server provider sedang bermasalah, coba lagi.' : 'Terjadi kesalahan.');
        return "[{$this->provider} $status] $hint " . trim((string)$msg);
    }

    private function parseText(array $d): string
    {
        $this->lastUsage = [];
        if ($this->format === 'anthropic') {
            $u = $d['usage'] ?? [];
            $this->lastUsage = ['prompt_tokens' => $u['input_tokens'] ?? 0, 'completion_tokens' => $u['output_tokens'] ?? 0];
            $out = '';
            foreach ($d['content'] ?? [] as $c) if (($c['type'] ?? '') === 'text') $out .= $c['text'];
            return trim($out);
        }
        if ($this->format === 'gemini') {
            $u = $d['usageMetadata'] ?? [];
            $this->lastUsage = ['prompt_tokens' => $u['promptTokenCount'] ?? 0, 'completion_tokens' => $u['candidatesTokenCount'] ?? 0];
            $out = '';
            foreach ($d['candidates'][0]['content']['parts'] ?? [] as $p) $out .= $p['text'] ?? '';
            return trim($out);
        }
        $u = $d['usage'] ?? [];
        $this->lastUsage = ['prompt_tokens' => $u['prompt_tokens'] ?? 0, 'completion_tokens' => $u['completion_tokens'] ?? 0];
        return trim((string)($d['choices'][0]['message']['content'] ?? ''));
    }

    private function parseDelta(array $ev): string
    {
        if ($this->format === 'anthropic') {
            return ($ev['type'] ?? '') === 'content_block_delta' ? (string)($ev['delta']['text'] ?? '') : '';
        }
        if ($this->format === 'gemini') {
            $out = '';
            foreach ($ev['candidates'][0]['content']['parts'] ?? [] as $p) $out .= $p['text'] ?? '';
            return $out;
        }
        return (string)($ev['choices'][0]['delta']['content'] ?? '');
    }
}
