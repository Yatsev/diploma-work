-- Знадобиться на кроці 4 для пошуку схожих тендерів за векторами описів.
CREATE EXTENSION IF NOT EXISTS vector;

-- Позиція у стрічці змін Прозорро, щоб продовжити після зупинки.
CREATE TABLE feed_cursor (
    id          boolean PRIMARY KEY DEFAULT true CHECK (id),
    next_offset text        NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- Черга: тендери зі стрічки, які нам підходять.
-- Завантажити треба ті, де fetched_modified відсутнє або старіше за date_modified.
CREATE TABLE feed_item (
    tender_id        text PRIMARY KEY,
    date_modified    timestamptz NOT NULL,
    fetched_modified timestamptz,
    last_error       text
);
CREATE INDEX feed_item_pending_idx ON feed_item (date_modified)
    WHERE fetched_modified IS NULL OR fetched_modified < date_modified;

-- Повна відповідь API. Дає змогу додати нові поля, не завантажуючи все вдруге.
CREATE TABLE tender_raw (
    tender_id text PRIMARY KEY,
    data      jsonb NOT NULL
);

CREATE TABLE tender (
    id                    text PRIMARY KEY,
    public_id             text,                 -- UA-2026-01-15-000123-a
    procedure_type        text NOT NULL,        -- procurementMethodType
    status                text NOT NULL,
    title                 text,
    description           text,
    category              text,                 -- goods / services / works
    cpv                   text,                 -- найчастіший код CPV серед предметів
    value_amount          numeric,
    value_currency        text,
    value_vat_included    boolean,
    guarantee_amount      numeric,
    buyer_id              text,                 -- ЄДРПОУ замовника
    buyer_name            text,
    buyer_kind            text,
    buyer_region          text,
    date_created          timestamptz,
    date_published        timestamptz,
    enquiry_end           timestamptz,
    tender_start          timestamptz,
    tender_end            timestamptz,
    date_modified         timestamptz NOT NULL,
    features_count        integer NOT NULL,     -- нецінові критерії оцінки
    criteria_count        integer NOT NULL,     -- вимоги до учасників
    milestones_count      integer NOT NULL,     -- умови оплати і постачання
    questions_count       integer NOT NULL,
    bids_count            integer NOT NULL,     -- подані пропозиції, цільова змінна
    has_contract          boolean NOT NULL
);
CREATE INDEX tender_cpv_value_idx ON tender (cpv text_pattern_ops, value_amount);
CREATE INDEX tender_date_created_idx ON tender (date_created);

CREATE TABLE lot (
    tender_id        text NOT NULL REFERENCES tender ON DELETE CASCADE,
    id               text NOT NULL,
    title            text,
    description      text,
    status           text,
    value_amount     numeric,
    value_currency   text,
    guarantee_amount numeric,
    bids_count       integer NOT NULL,
    has_contract     boolean NOT NULL,
    PRIMARY KEY (tender_id, id)
);

CREATE TABLE item (
    tender_id       text NOT NULL REFERENCES tender ON DELETE CASCADE,
    id              text NOT NULL,
    lot_id          text,
    description     text,
    cpv             text,
    cpv_name        text,
    quantity        numeric,
    unit            text,
    delivery_region text,
    delivery_end    timestamptz,
    PRIMARY KEY (tender_id, id)
);

-- Лише метадані, самі файли не завантажуються.
CREATE TABLE document (
    tender_id      text NOT NULL REFERENCES tender ON DELETE CASCADE,
    id             text NOT NULL,
    title          text,
    document_type  text,                        -- technicalSpecifications, notice, ...
    document_of    text,                        -- tender / lot / item
    related_id     text,
    format         text,                        -- MIME-тип
    extension      text,
    is_image       boolean NOT NULL,
    is_signature   boolean NOT NULL,
    -- Для ознак беріть лише документи, опубліковані до tender_end: пізніші
    -- учасники не бачили, коли вирішували, чи подаватися.
    date_published timestamptz,
    PRIMARY KEY (tender_id, id)
);
