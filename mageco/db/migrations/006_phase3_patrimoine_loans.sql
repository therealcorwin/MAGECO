-- mageco/db/migrations/006_phase3_patrimoine_loans.sql
-- Phase 3 : Enrichissement Portefeuille (PRU, Ticker, Dividendes) & Historique Patrimoine Net

ALTER TABLE investments ADD COLUMN ticker TEXT;
ALTER TABLE investments ADD COLUMN pru REAL DEFAULT 0.0;
ALTER TABLE investments ADD COLUMN dividends_received REAL DEFAULT 0.0;
ALTER TABLE investments ADD COLUMN currency TEXT DEFAULT 'EUR';

CREATE TABLE IF NOT EXISTS net_worth_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date TEXT NOT NULL UNIQUE,
    checking_total REAL DEFAULT 0.0,
    savings_total REAL DEFAULT 0.0,
    investments_total REAL DEFAULT 0.0,
    loans_total REAL DEFAULT 0.0,
    net_worth REAL DEFAULT 0.0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_nw_snapshots_date ON net_worth_snapshots(snapshot_date);
