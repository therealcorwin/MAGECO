-- mageco/db/migrations/001_initial.sql

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    bank_name TEXT NOT NULL,
    account_number TEXT,
    account_type TEXT NOT NULL CHECK(account_type IN (
        'CHECKING', 'SAVINGS', 'INVESTMENT', 'LOAN',
        'CREDIT_CARD', 'LIFE_INSURANCE'
    )),
    balance REAL DEFAULT 0.0,
    currency TEXT DEFAULT 'EUR',
    last_sync TEXT,
    is_active INTEGER DEFAULT 1,
    color TEXT DEFAULT '#4A90D9',
    icon TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    icon TEXT,
    color TEXT,
    type TEXT NOT NULL CHECK(type IN ('EXPENSE', 'INCOME', 'TRANSFER', 'INVESTMENT')),
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS category_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    pattern TEXT NOT NULL,
    match_type TEXT NOT NULL CHECK(match_type IN ('CONTAINS', 'EXACT', 'REGEX')),
    priority INTEGER DEFAULT 0,
    is_active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    date TEXT NOT NULL,
    value_date TEXT,
    label_raw TEXT NOT NULL,
    label_clean TEXT,
    amount REAL NOT NULL,
    currency TEXT DEFAULT 'EUR',
    type TEXT NOT NULL CHECK(type IN ('DEBIT', 'CREDIT', 'TRANSFER')),
    reference TEXT,
    notes TEXT,
    is_recurring INTEGER DEFAULT 0,
    hash TEXT UNIQUE,
    import_source TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    total_limit REAL,
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(year, month)
);

CREATE TABLE IF NOT EXISTS budget_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    budget_id INTEGER NOT NULL REFERENCES budgets(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    limit_amount REAL NOT NULL,
    UNIQUE(budget_id, category_id)
);

CREATE TABLE IF NOT EXISTS investments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    isin TEXT,
    type TEXT CHECK(type IN ('STOCK', 'ETF', 'FUND', 'BOND', 'CRYPTO', 'OTHER')),
    quantity REAL DEFAULT 0.0,
    unit_price REAL DEFAULT 0.0,
    total_value REAL DEFAULT 0.0,
    gain_loss REAL DEFAULT 0.0,
    gain_loss_percent REAL DEFAULT 0.0,
    valuation_date TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS loan_details (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    initial_amount REAL NOT NULL,
    remaining_amount REAL DEFAULT 0.0,
    interest_rate REAL DEFAULT 0.0,
    start_date TEXT,
    end_date TEXT,
    duration_months INTEGER DEFAULT 0,
    monthly_payment REAL DEFAULT 0.0,
    total_interest REAL DEFAULT 0.0,
    insurance_rate REAL DEFAULT 0.0,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_transactions_account ON transactions(account_id);
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category_id);
CREATE INDEX IF NOT EXISTS idx_transactions_hash ON transactions(hash);
CREATE INDEX IF NOT EXISTS idx_category_rules_category ON category_rules(category_id);
CREATE INDEX IF NOT EXISTS idx_investments_account ON investments(account_id);
CREATE INDEX IF NOT EXISTS idx_budget_lines_budget ON budget_lines(budget_id);

-- Catégories parentes par défaut (Dépenses)
INSERT OR IGNORE INTO categories (id, name, type, icon, color, sort_order) VALUES
(1, 'Logement', 'EXPENSE', '🏠', '#E74C3C', 10),
(2, 'Courses & Alimentation', 'EXPENSE', '🛒', '#E67E22', 20),
(3, 'Transport', 'EXPENSE', '🚗', '#F1C40F', 30),
(4, 'Santé', 'EXPENSE', '💊', '#2ECC71', 40),
(5, 'Abonnements & Services', 'EXPENSE', '📱', '#3498DB', 50),
(6, 'Loisirs & Sorties', 'EXPENSE', '🎉', '#9B59B6', 60),
(7, 'Shopping', 'EXPENSE', '🛍️', '#1ABC9C', 70),
(8, 'Impôts & Taxes', 'EXPENSE', '🏛️', '#34495E', 80),
(9, 'Autres dépenses', 'EXPENSE', '❓', '#95A5A6', 90);

-- Sous-catégories Dépenses
INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order) VALUES
('Loyer / Crédit immo', 1, 'EXPENSE', '🔑', '#E74C3C', 1),
('Charges & Copro', 1, 'EXPENSE', '🏢', '#E74C3C', 2),
('Énergie & Eau', 1, 'EXPENSE', '💡', '#E74C3C', 3),
('Assurance habitation', 1, 'EXPENSE', '🛡️', '#E74C3C', 4),
('Supermarché', 2, 'EXPENSE', '🛒', '#E67E22', 1),
('Boulangerie / Boucherie', 2, 'EXPENSE', '🥖', '#E67E22', 2),
('Restaurants & Cafés', 2, 'EXPENSE', '🍽️', '#E67E22', 3),
('Carburant', 3, 'EXPENSE', '⛽', '#F1C40F', 1),
('Transports en commun', 3, 'EXPENSE', '🚆', '#F1C40F', 2),
('Assurance auto', 3, 'EXPENSE', '🛡️', '#F1C40F', 3),
('Entretien véhicule', 3, 'EXPENSE', '🔧', '#F1C40F', 4),
('Médecin & Pharmacie', 4, 'EXPENSE', '🩺', '#2ECC71', 1),
('Mutuelle', 4, 'EXPENSE', '🏥', '#2ECC71', 2),
('Téléphone & Internet', 5, 'EXPENSE', '📡', '#3498DB', 1),
('Streaming (Netflix, Spotify...)', 5, 'EXPENSE', '🎬', '#3498DB', 2),
('Sport & Fitness', 6, 'EXPENSE', '🏋️', '#9B59B6', 1),
('Vacances & Voyages', 6, 'EXPENSE', '✈️', '#9B59B6', 2),
('Sorties culturelles', 6, 'EXPENSE', '🎭', '#9B59B6', 3),
('Vêtements', 7, 'EXPENSE', '👕', '#1ABC9C', 1),
('High-Tech & Électronique', 7, 'EXPENSE', '💻', '#1ABC9C', 2);

-- Catégories Revenus
INSERT OR IGNORE INTO categories (id, name, type, icon, color, sort_order) VALUES
(50, 'Salaire & Rémunération', 'INCOME', '💼', '#27AE60', 10),
(51, 'Primes & Bonus', 'INCOME', '🎁', '#2ECC71', 20),
(52, 'Revenus du capital', 'INCOME', '📈', '#16A085', 30),
(53, 'Remboursements', 'INCOME', '🔄', '#2980B9', 40),
(54, 'Autres revenus', 'INCOME', '💵', '#8E44AD', 50);

-- Catégories Transferts & Investissements
INSERT OR IGNORE INTO categories (id, name, type, icon, color, sort_order) VALUES
(70, 'Virement interne', 'TRANSFER', '🔁', '#7F8C8D', 10),
(71, 'Épargne versée', 'TRANSFER', '🏦', '#16A085', 20),
(72, 'Investissement versé', 'INVESTMENT', '📊', '#2980B9', 30);

