<?php
// Salin file ini menjadi config.php lalu isi API key kamu.
// API key boleh dari provider mana saja — jenisnya terdeteksi otomatis:
//   ChatGPT / OpenAI  : sk-proj-...  atau sk-...
//   Claude / Anthropic: sk-ant-...
//   Gemini / Google   : AIza...
//   DeepSeek          : sk-... (32 karakter hex)
//   OpenRouter        : sk-or-...
//   Groq              : gsk_...      xAI (Grok): xai-...
// Lebih aman: isi lewat environment variable DEPAI_API_KEY (tidak perlu menulis key di file).
return [
    'api_key'    => getenv('DEPAI_API_KEY') ?: 'ISI_API_KEY_KAMU_DI_SINI',
    'provider'   => getenv('DEPAI_PROVIDER') ?: 'auto',   // auto | openai | anthropic | gemini | deepseek | openrouter | groq | mistral | xai
    'model'      => getenv('DEPAI_MODEL') ?: null,        // null = model default provider (mis. gpt-4o-mini, claude-haiku-4-5)
    'max_tokens' => 1024,
    // Kunci akses untuk api.php (opsional). Bila diisi, request wajib mengirim header: X-DEPAI-Key: <kunci ini>
    'access_key' => getenv('DEPAI_ACCESS_KEY') ?: '',
    'bot_name'   => 'DEPAI',
    // Opsional: endpoint lain yang kompatibel (proxy / self-host). Kosongkan untuk endpoint resmi provider.
    'base_url'   => getenv('DEPAI_BASE_URL') ?: '',
];
