-- mageco/db/migrations/010_initial_balance_and_csv_invert.sql
-- Ajout du solde initial sur les comptes (BUG-02) et de l'inversion de signe sur les profils CSV (BUG-06)

ALTER TABLE accounts ADD COLUMN initial_balance REAL DEFAULT 0.0;

-- Rétro-calcul du solde initial pour les comptes existants afin de préserver leur solde actuel
UPDATE accounts
SET initial_balance = ROUND(
    balance - COALESCE(
        (SELECT SUM(t.amount) FROM transactions t WHERE t.account_id = accounts.id),
        0.0
    ),
    2
)
WHERE account_type != 'LOAN';

ALTER TABLE csv_import_profiles ADD COLUMN invert_amount INTEGER DEFAULT 0;
