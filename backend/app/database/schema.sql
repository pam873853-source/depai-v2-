-- =====================================================================
--  DEPAI AI V2 & V2.0 — COMPLETE DATABASE SCHEMA (single file)
--  Target : Neon PostgreSQL (PostgreSQL 14+)
--  Usage  : psql "$DATABASE_URL" -f schema.sql
--           atau otomatis: python -m app.database.migrate
--  Sifat  : Idempotent — aman dijalankan berulang kali.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 0. EXTENSIONS & HELPER
-- ---------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS citext;     -- email case-insensitive

CREATE OR REPLACE FUNCTION depai_set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------
-- 1. SCHEMA MIGRATIONS (pencatatan versi schema)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schema_migrations (
    version      VARCHAR(64) PRIMARY KEY,
    description  TEXT        NOT NULL DEFAULT '',
    applied_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------
-- 2. USERS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    email           CITEXT       NOT NULL UNIQUE,
    password_hash   TEXT         NOT NULL,
    display_name    VARCHAR(120) NOT NULL DEFAULT '',
    avatar_url      TEXT,
    role            VARCHAR(20)  NOT NULL DEFAULT 'user'
                    CHECK (role IN ('user', 'admin')),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    email_verified  BOOLEAN      NOT NULL DEFAULT FALSE,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------
-- 3. SESSIONS (token disimpan dalam bentuk hash SHA-256)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash    CHAR(64)    NOT NULL UNIQUE,
    user_agent    TEXT,
    ip_address    VARCHAR(64),
    expires_at    TIMESTAMPTZ NOT NULL,
    revoked_at    TIMESTAMPTZ,
    last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sessions_user    ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);

-- ---------------------------------------------------------------------
-- 4. LOGIN ATTEMPTS (rate limiting brute force)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS login_attempts (
    id          BIGSERIAL   PRIMARY KEY,
    email       CITEXT      NOT NULL,
    ip_address  VARCHAR(64),
    success     BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_login_attempts_email_time ON login_attempts(email, created_at DESC);

-- ---------------------------------------------------------------------
-- 5. USER SETTINGS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_settings (
    user_id               UUID        PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    theme                 VARCHAR(10) NOT NULL DEFAULT 'system'
                          CHECK (theme IN ('light', 'dark', 'system')),
    language              VARCHAR(10) NOT NULL DEFAULT 'id',
    default_model         VARCHAR(200) NOT NULL DEFAULT 'depai-v2',
    streaming_enabled     BOOLEAN     NOT NULL DEFAULT TRUE,
    temperature           NUMERIC(3,2) NOT NULL DEFAULT 0.70
                          CHECK (temperature >= 0 AND temperature <= 2),
    max_output_tokens     INTEGER     NOT NULL DEFAULT 4096
                          CHECK (max_output_tokens BETWEEN 64 AND 200000),
    max_context_tokens    INTEGER     NOT NULL DEFAULT 24000
                          CHECK (max_context_tokens BETWEEN 1000 AND 2000000),
    auto_summarize        BOOLEAN     NOT NULL DEFAULT TRUE,
    search_results_count  INTEGER     NOT NULL DEFAULT 5
                          CHECK (search_results_count BETWEEN 1 AND 10),
    agent_max_steps       INTEGER     NOT NULL DEFAULT 15
                          CHECK (agent_max_steps BETWEEN 1 AND 50),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------
-- 6. API CONFIGURATIONS (API key terenkripsi — Fernet/AES)
--    provider: openrouter | tavily | brave | searxng
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS api_configurations (
    id                   UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id              UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider             VARCHAR(40)  NOT NULL,
    encrypted_key        TEXT         NOT NULL,
    key_hint             VARCHAR(32)  NOT NULL DEFAULT '',   -- contoh: sk-or-...a1b2
    base_url             TEXT,
    status               VARCHAR(20)  NOT NULL DEFAULT 'unknown'
                         CHECK (status IN ('unknown', 'valid', 'invalid', 'error')),
    status_message       TEXT,
    last_validated_at    TIMESTAMPTZ,
    metadata             JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, provider)
);

-- ---------------------------------------------------------------------
-- 7. MODEL PREFERENCES
--    model_key : 'depai-v2' | 'depai-v2.0' | id model OpenRouter
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_preferences (
    id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model_key           VARCHAR(200) NOT NULL,
    base_model_id       VARCHAR(200),               -- model OpenRouter yang dipakai profil DEPAI
    is_favorite         BOOLEAN      NOT NULL DEFAULT FALSE,
    temperature         NUMERIC(3,2),
    max_output_tokens   INTEGER,
    extra_params        JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, model_key)
);

-- ---------------------------------------------------------------------
-- 8. PROJECTS (workspace)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS projects (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            VARCHAR(160) NOT NULL,
    description     TEXT         NOT NULL DEFAULT '',
    source          VARCHAR(20)  NOT NULL DEFAULT 'blank'
                    CHECK (source IN ('blank', 'zip', 'agent')),
    review_mode     VARCHAR(10)  NOT NULL DEFAULT 'auto'
                    CHECK (review_mode IN ('auto', 'manual')),
    languages       JSONB        NOT NULL DEFAULT '{}'::jsonb,   -- statistik bahasa
    file_count      INTEGER      NOT NULL DEFAULT 0,
    total_bytes     BIGINT       NOT NULL DEFAULT 0,
    original_upload_id UUID,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, updated_at DESC);

-- ---------------------------------------------------------------------
-- 9. CONVERSATIONS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id                       UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                  UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id               UUID         REFERENCES projects(id) ON DELETE SET NULL,
    title                    VARCHAR(200) NOT NULL DEFAULT 'Percakapan baru',
    model_key                VARCHAR(200) NOT NULL DEFAULT 'depai-v2',
    mode                     VARCHAR(20)  NOT NULL DEFAULT 'normal'
                             CHECK (mode IN ('normal', 'search', 'computer')),
    summary                  TEXT,                     -- ringkasan percakapan lama
    summary_upto_message_id  UUID,                     -- pesan terakhir yang sudah dirangkum
    is_pinned                BOOLEAN      NOT NULL DEFAULT FALSE,
    is_archived              BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at               TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_conversations_user    ON conversations(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_project ON conversations(project_id);
CREATE INDEX IF NOT EXISTS idx_conversations_title   ON conversations USING gin (to_tsvector('simple', title));

-- ---------------------------------------------------------------------
-- 10. MESSAGES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id    UUID         NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id            UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role               VARCHAR(20)  NOT NULL
                       CHECK (role IN ('system', 'user', 'assistant', 'tool')),
    content            TEXT         NOT NULL DEFAULT '',
    model_key          VARCHAR(200),
    model_id           VARCHAR(200),                -- model OpenRouter sebenarnya
    mode               VARCHAR(20)  NOT NULL DEFAULT 'normal',
    status             VARCHAR(20)  NOT NULL DEFAULT 'complete'
                       CHECK (status IN ('streaming', 'complete', 'stopped', 'error')),
    attachments        JSONB        NOT NULL DEFAULT '[]'::jsonb,  -- [{file_id,name,mime}]
    sources            JSONB        NOT NULL DEFAULT '[]'::jsonb,  -- hasil Search Mode
    tool_events        JSONB        NOT NULL DEFAULT '[]'::jsonb,  -- jejak aktivitas tool
    error_message      TEXT,
    prompt_tokens      INTEGER,
    completion_tokens  INTEGER,
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, created_at);

-- ---------------------------------------------------------------------
-- 11. UPLOADED FILES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS uploaded_files (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id  UUID         REFERENCES conversations(id) ON DELETE SET NULL,
    project_id       UUID         REFERENCES projects(id) ON DELETE SET NULL,
    original_name    VARCHAR(255) NOT NULL,
    storage_path     TEXT         NOT NULL,           -- relatif terhadap DATA_DIR
    mime_type        VARCHAR(160) NOT NULL DEFAULT 'application/octet-stream',
    extension        VARCHAR(20)  NOT NULL DEFAULT '',
    size_bytes       BIGINT       NOT NULL DEFAULT 0,
    sha256           CHAR(64)     NOT NULL,
    category         VARCHAR(20)  NOT NULL DEFAULT 'other'
                     CHECK (category IN ('archive', 'code', 'text', 'document', 'spreadsheet', 'image', 'other')),
    extracted_text   TEXT,                            -- teks hasil ekstraksi (PDF/DOCX/XLSX/kode)
    analysis         JSONB        NOT NULL DEFAULT '{}'::jsonb,
    status           VARCHAR(20)  NOT NULL DEFAULT 'ready'
                     CHECK (status IN ('ready', 'processing', 'error', 'rejected')),
    error_message    TEXT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_uploaded_files_user ON uploaded_files(user_id, created_at DESC);

DO $$ BEGIN
    ALTER TABLE projects
        ADD CONSTRAINT fk_projects_original_upload
        FOREIGN KEY (original_upload_id) REFERENCES uploaded_files(id) ON DELETE SET NULL;
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- ---------------------------------------------------------------------
-- 12. PROJECT FILES (indeks file di working copy; isi berada di disk)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS project_files (
    id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id    UUID         NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    path          TEXT         NOT NULL,
    size_bytes    BIGINT       NOT NULL DEFAULT 0,
    sha256        CHAR(64),
    language      VARCHAR(40),
    is_binary     BOOLEAN      NOT NULL DEFAULT FALSE,
    in_original   BOOLEAN      NOT NULL DEFAULT FALSE,   -- ada di Original Project
    is_modified   BOOLEAN      NOT NULL DEFAULT FALSE,   -- beda dari Original
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (project_id, path)
);
CREATE INDEX IF NOT EXISTS idx_project_files_project ON project_files(project_id);

-- ---------------------------------------------------------------------
-- 13. TOOL EXECUTIONS (jejak nyata setiap tool yang dijalankan)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tool_executions (
    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id   UUID         REFERENCES conversations(id) ON DELETE SET NULL,
    message_id        UUID         REFERENCES messages(id) ON DELETE SET NULL,
    project_id        UUID         REFERENCES projects(id) ON DELETE SET NULL,
    tool_name         VARCHAR(60)  NOT NULL,
    arguments         JSONB        NOT NULL DEFAULT '{}'::jsonb,
    status            VARCHAR(20)  NOT NULL DEFAULT 'running'
                      CHECK (status IN ('running', 'success', 'error', 'awaiting_approval', 'approved', 'rejected', 'timeout')),
    requires_approval BOOLEAN      NOT NULL DEFAULT FALSE,
    approval_reason   TEXT,
    output            TEXT,
    error_message     TEXT,
    exit_code         INTEGER,
    duration_ms       INTEGER,
    started_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    finished_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_tool_exec_user    ON tool_executions(user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_exec_conv    ON tool_executions(conversation_id);
CREATE INDEX IF NOT EXISTS idx_tool_exec_pending ON tool_executions(user_id) WHERE status = 'awaiting_approval';

-- ---------------------------------------------------------------------
-- 14. FILE CHANGES (Change Log + diff + undo)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS file_changes (
    id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id          UUID         NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id             UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tool_execution_id   UUID         REFERENCES tool_executions(id) ON DELETE SET NULL,
    path                TEXT         NOT NULL,
    change_type         VARCHAR(10)  NOT NULL CHECK (change_type IN ('create', 'modify', 'delete')),
    before_content      TEXT,
    after_content       TEXT,
    diff                TEXT         NOT NULL DEFAULT '',
    summary             TEXT         NOT NULL DEFAULT '',
    author              VARCHAR(10)  NOT NULL DEFAULT 'ai' CHECK (author IN ('ai', 'user')),
    status              VARCHAR(20)  NOT NULL DEFAULT 'applied'
                        CHECK (status IN ('pending', 'applied', 'rejected', 'reverted')),
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    resolved_at         TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_file_changes_project ON file_changes(project_id, created_at DESC);

-- ---------------------------------------------------------------------
-- 15. USAGE LOGS
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usage_logs (
    id                 BIGSERIAL     PRIMARY KEY,
    user_id            UUID          NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id    UUID          REFERENCES conversations(id) ON DELETE SET NULL,
    message_id         UUID          REFERENCES messages(id) ON DELETE SET NULL,
    provider           VARCHAR(40)   NOT NULL DEFAULT 'openrouter',
    model_key          VARCHAR(200),
    model_id           VARCHAR(200)  NOT NULL,
    mode               VARCHAR(20),
    purpose            VARCHAR(30)   NOT NULL DEFAULT 'chat',   -- chat | agent_step | summary | search | title
    prompt_tokens      INTEGER       NOT NULL DEFAULT 0,
    completion_tokens  INTEGER       NOT NULL DEFAULT 0,
    total_tokens       INTEGER       NOT NULL DEFAULT 0,
    cost_usd           NUMERIC(14,8),                           -- diisi jika OpenRouter mengirim data biaya
    latency_ms         INTEGER,
    success            BOOLEAN       NOT NULL DEFAULT TRUE,
    error_code         VARCHAR(60),
    created_at         TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_usage_user_time ON usage_logs(user_id, created_at DESC);

-- ---------------------------------------------------------------------
-- 16. SUBSCRIPTIONS (opsional — siap dipakai bila ada paket berbayar)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS subscriptions (
    id                    UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id               UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan                  VARCHAR(40)  NOT NULL DEFAULT 'free',
    status                VARCHAR(20)  NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'trialing', 'past_due', 'canceled', 'expired')),
    provider              VARCHAR(40),
    provider_customer_id  VARCHAR(200),
    provider_sub_id       VARCHAR(200),
    monthly_token_limit   BIGINT,
    current_period_start  TIMESTAMPTZ,
    current_period_end    TIMESTAMPTZ,
    created_at            TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user ON subscriptions(user_id);

-- ---------------------------------------------------------------------
-- 17. AUDIT LOGS (aksi sensitif: ganti API key, hapus project, dsb.)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    id          BIGSERIAL    PRIMARY KEY,
    user_id     UUID         REFERENCES users(id) ON DELETE SET NULL,
    action      VARCHAR(80)  NOT NULL,
    target      TEXT,
    details     JSONB        NOT NULL DEFAULT '{}'::jsonb,
    ip_address  VARCHAR(64),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id, created_at DESC);

-- ---------------------------------------------------------------------
-- 18. TRIGGERS updated_at
-- ---------------------------------------------------------------------
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'users', 'user_settings', 'api_configurations', 'model_preferences',
        'projects', 'conversations', 'messages', 'project_files', 'subscriptions'
    ] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%1$s_updated_at ON %1$s', t);
        EXECUTE format(
            'CREATE TRIGGER trg_%1$s_updated_at BEFORE UPDATE ON %1$s
             FOR EACH ROW EXECUTE FUNCTION depai_set_updated_at()', t);
    END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- 19. VIEW: ringkasan penggunaan per user per hari
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_usage_daily AS
SELECT user_id,
       date_trunc('day', created_at) AS day,
       model_id,
       COUNT(*)                      AS requests,
       SUM(prompt_tokens)            AS prompt_tokens,
       SUM(completion_tokens)        AS completion_tokens,
       SUM(total_tokens)             AS total_tokens,
       SUM(cost_usd)                 AS cost_usd
FROM usage_logs
GROUP BY user_id, date_trunc('day', created_at), model_id;

-- ---------------------------------------------------------------------
-- 20. VERSI SCHEMA
-- ---------------------------------------------------------------------
INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.001', 'DEPAI AI V2 & V2.0 initial complete schema')
ON CONFLICT (version) DO NOTHING;

-- ---------------------------------------------------------------------
-- 21. GAMBAR HASIL GENERATE (DEPAI V2 / V2.0 image generation)
--     Disimpan di database (bukan /tmp) supaya tetap ada di Vercel serverless.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS generated_images (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id  UUID         REFERENCES conversations(id) ON DELETE CASCADE,
    message_id       UUID         REFERENCES messages(id) ON DELETE SET NULL,
    prompt           TEXT         NOT NULL DEFAULT '',
    model_id         VARCHAR(200),
    mime_type        VARCHAR(50)  NOT NULL DEFAULT 'image/png',
    data             BYTEA        NOT NULL,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_generated_images_user ON generated_images(user_id, created_at DESC);

INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.002', 'generated_images untuk image generation')
ON CONFLICT (version) DO NOTHING;

-- ---------------------------------------------------------------------
-- 22. PENGATURAN APLIKASI (mode maintenance, dll.)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_settings (
    key         VARCHAR(100) PRIMARY KEY,
    value       JSONB        NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.003', 'app_settings untuk mode maintenance')
ON CONFLICT (version) DO NOTHING;

-- ---------------------------------------------------------------------
-- 23. AI PLAYGROUND (editor kode + preview langsung)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS playgrounds (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       VARCHAR(200) NOT NULL DEFAULT 'Playground baru',
    files       JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_playgrounds_user ON playgrounds(user_id, updated_at DESC);

INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.004', 'playgrounds untuk AI Playground')
ON CONFLICT (version) DO NOTHING;

-- ---------------------------------------------------------------------
-- 24. ID generation OpenRouter (statistik real-time /api/v1/generation)
-- ---------------------------------------------------------------------
ALTER TABLE usage_logs ADD COLUMN IF NOT EXISTS generation_id VARCHAR(120);
-- DEPAI Studio: jenis proyek yang dibuat (website | telegram | whatsapp | api | app)
ALTER TABLE projects ADD COLUMN IF NOT EXISTS studio_kind VARCHAR(20);
ALTER TABLE projects ADD COLUMN IF NOT EXISTS studio_stack VARCHAR(40);

INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.005', 'usage_logs.generation_id + projects.studio_kind (DEPAI Studio)')
ON CONFLICT (version) DO NOTHING;

-- ---------------------------------------------------------------------
-- 25. DEPAI MEMORY (preferensi & konteks proyek pengguna yang diingat lintas percakapan)
--     project_id NULL = memori global; terisi = khusus project tersebut.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_memories (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id       UUID         REFERENCES projects(id) ON DELETE CASCADE,
    conversation_id  UUID         REFERENCES conversations(id) ON DELETE SET NULL,
    kind             VARCHAR(20)  NOT NULL DEFAULT 'fact'
                     CHECK (kind IN ('preference', 'fact', 'project', 'instruction')),
    content          TEXT         NOT NULL CHECK (char_length(content) BETWEEN 1 AND 500),
    source           VARCHAR(20)  NOT NULL DEFAULT 'auto' CHECK (source IN ('auto', 'manual', 'explicit')),
    pinned           BOOLEAN      NOT NULL DEFAULT FALSE,
    use_count        INTEGER      NOT NULL DEFAULT 0,
    last_used_at     TIMESTAMPTZ,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_user_memories_user ON user_memories(user_id, project_id, updated_at DESC);
ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS memory_enabled BOOLEAN NOT NULL DEFAULT TRUE;

INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.006', 'DEPAI Memory: user_memories + user_settings.memory_enabled')
ON CONFLICT (version) DO NOTHING;


-- 2026.12.007 — DEPAI Public API v1: sesi & ingatan per (hash API key + session)
CREATE TABLE IF NOT EXISTS api_sessions (
    id          CHAR(64)     PRIMARY KEY,
    history     JSONB        NOT NULL DEFAULT '[]'::jsonb,
    memory      JSONB        NOT NULL DEFAULT '[]'::jsonb,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_api_sessions_updated ON api_sessions(updated_at);

INSERT INTO schema_migrations (version, description)
VALUES ('2026.12.007', 'Public API v1: api_sessions')
ON CONFLICT (version) DO NOTHING;

COMMIT;
