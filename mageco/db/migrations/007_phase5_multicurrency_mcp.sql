-- mageco/db/migrations/007_phase5_multicurrency_mcp.sql
-- Phase 5 : Multi-devises (Taux de change) & Profils d'import CSV personnalisés

CREATE TABLE IF NOT EXISTS exchange_rates (
    currency_from TEXT NOT NULL,
    currency_to TEXT NOT NULL DEFAULT 'EUR',
    rate REAL NOT NULL,
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (currency_from, currency_to)
);

CREATE TABLE IF NOT EXISTS csv_import_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    delimiter TEXT DEFAULT ';',
    date_col INTEGER DEFAULT 0,
    label_col INTEGER DEFAULT 1,
    amount_col INTEGER DEFAULT 2,
    debit_col INTEGER DEFAULT -1,
    credit_col INTEGER DEFAULT -1,
    date_format TEXT DEFAULT '%d/%m/%Y',
    skip_rows INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

-- Taux de change de référence par défaut vers EUR
INSERT OR IGNORE INTO exchange_rates (currency_from, currency_to, rate) VALUES
('EUR', 'EUR', 1.0),
('USD', 'EUR', 0.92),
('GBP', 'EUR', 1.17),
('CHF', 'EUR', 1.06),
('CAD', 'EUR', 0.67),
('JPY', 'EUR', 0.0061);
