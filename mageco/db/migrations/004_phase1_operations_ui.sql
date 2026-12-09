-- mageco/db/migrations/004_phase1_operations_ui.sql
-- Phase 1 : Payees, Tags, Splits, Rapprochement 3 états, Review Queue & Échéancier

CREATE TABLE IF NOT EXISTS payees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    default_category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    clean_pattern TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT DEFAULT '#3B82F6'
);

CREATE TABLE IF NOT EXISTS transaction_tags (
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (transaction_id, tag_id)
);

CREATE TABLE IF NOT EXISTS transaction_splits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    amount REAL NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS scheduled_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    payee_id INTEGER REFERENCES payees(id) ON DELETE SET NULL,
    label TEXT NOT NULL,
    amount REAL NOT NULL,
    type TEXT NOT NULL CHECK(type IN ('DEBIT', 'CREDIT', 'TRANSFER')) DEFAULT 'DEBIT',
    frequency TEXT NOT NULL CHECK(frequency IN ('WEEKLY', 'MONTHLY', 'QUARTERLY', 'YEARLY')) DEFAULT 'MONTHLY',
    next_date TEXT NOT NULL,
    is_auto_enter INTEGER DEFAULT 1,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

-- Nouvelles colonnes sur accounts
ALTER TABLE accounts ADD COLUMN is_on_budget INTEGER DEFAULT 1;

-- Nouvelles colonnes sur transactions
ALTER TABLE transactions ADD COLUMN status TEXT DEFAULT 'CLEARED';
ALTER TABLE transactions ADD COLUMN review_status TEXT DEFAULT 'APPROVED';
ALTER TABLE transactions ADD COLUMN payee_id INTEGER REFERENCES payees(id) ON DELETE SET NULL;
ALTER TABLE transactions ADD COLUMN is_split INTEGER DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(status);
CREATE INDEX IF NOT EXISTS idx_transactions_review ON transactions(review_status);
CREATE INDEX IF NOT EXISTS idx_transactions_payee ON transactions(payee_id);
CREATE INDEX IF NOT EXISTS idx_splits_tx ON transaction_splits(transaction_id);
CREATE INDEX IF NOT EXISTS idx_scheduled_next_date ON scheduled_transactions(next_date);

-- Tags par défaut
INSERT OR IGNORE INTO tags (name, color) VALUES
('Vacances', '#F59E0B'),
('Travaux', '#8B5CF6'),
('Remboursable', '#10B981'),
('Professionnel', '#3B82F6'),
('Famille', '#EC4899');
