-- mageco/db/migrations/005_phase2_budgets_dual_mode.sql
-- Phase 2 : Moteur Budgétaire Dual-Mode (Simple / Hybride), Report (Rollover) & Objectifs (Targets)

ALTER TABLE budget_lines ADD COLUMN rollover_enabled INTEGER DEFAULT 0;
ALTER TABLE budget_lines ADD COLUMN carried_over REAL DEFAULT 0.0;

CREATE TABLE IF NOT EXISTS category_targets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL UNIQUE REFERENCES categories(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL CHECK(target_type IN (
        'MONTHLY_SPEND', 'MONTHLY_SAVINGS', 'TARGET_BY_DATE', 'TARGET_BALANCE'
    )) DEFAULT 'MONTHLY_SPEND',
    target_amount REAL NOT NULL DEFAULT 0.0,
    target_date TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_category_targets_cat ON category_targets(category_id);
