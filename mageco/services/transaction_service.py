"""Service de gestion des opérations, ventilations (Splits), rapprochements et imports bancaires."""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from collections.abc import Sequence

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.payee_repo import PayeeRepository
from mageco.db.repositories.tag_repo import TagRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.account import Account
from mageco.models.transaction import (
    ReviewStatus,
    Transaction,
    TransactionSplit,
    TransactionStatus,
    TransactionType,
)
from mageco.providers import AbstractProvider, detect_provider
from mageco.services.categorization_service import CategorizationService
from mageco.utils.security import validate_finite_amount


class ImportResult:
    def __init__(
        self,
        account: Account,
        provider_name: str,
        total_found: int,
        inserted_count: int,
        duplicates_count: int,
        categorized_count: int,
    ):
        self.account = account
        self.provider_name = provider_name
        self.total_found = total_found
        self.inserted_count = inserted_count
        self.duplicates_count = duplicates_count
        self.categorized_count = categorized_count


class ReconciliationResult:
    def __init__(
        self,
        reconciled_count: int,
        cleared_balance: float,
        statement_balance: float,
        difference: float,
        adjustment_transaction_id: int | None = None,
    ):
        self.reconciled_count = reconciled_count
        self.cleared_balance = cleared_balance
        self.statement_balance = statement_balance
        self.difference = difference
        self.adjustment_transaction_id = adjustment_transaction_id


class TransactionService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.payee_repo = PayeeRepository(conn)
        self.tag_repo = TagRepository(conn)
        self.categorization_service = CategorizationService(conn)

    def create_manual_transaction(
        self,
        account_id: int,
        tx_date: date,
        label: str,
        amount: float,
        category_id: int | None = None,
        payee_name: str | None = None,
        notes: str | None = None,
        status: TransactionStatus = TransactionStatus.CLEARED,
        tag_ids: Sequence[int] | None = None,
        splits: Sequence[TransactionSplit] | None = None,
    ) -> Transaction:
        """Crée manuellement une opération, gère le bénéficiaire, les tags, les splits et recalcule le solde."""
        amount = validate_finite_amount(amount)
        tx_type = TransactionType.CREDIT if amount >= 0 else TransactionType.DEBIT
        payee_id = None
        if payee_name and payee_name.strip():
            merchant = self.categorization_service.extract_clean_merchant(payee_name) or payee_name.strip()
            payee = self.payee_repo.get_or_create(merchant, default_category_id=category_id)
            payee_id = payee.id
            if category_id is None and payee.default_category_id is not None:
                category_id = payee.default_category_id

        tx = Transaction(
            account_id=account_id,
            date=tx_date,
            label_raw=label.strip(),
            label_clean=payee_name.strip() if payee_name and payee_name.strip() else label.strip(),
            amount=amount,
            type=tx_type,
            category_id=category_id,
            notes=notes,
            status=status,
            review_status=ReviewStatus.APPROVED,
            payee_id=payee_id,
            import_source="manual",
            is_split=bool(splits),
            splits=list(splits) if splits else [],
        )
        if tx.category_id is None and not tx.is_split:
            tx.category_id = self.categorization_service.categorize_transaction(tx)

        tx_id = self.tx_repo.insert(tx)
        tx.id = tx_id
        if tx_id and tag_ids:
            self.tag_repo.set_transaction_tags(tx_id, tag_ids)
            tx.tags = self.tag_repo.get_transaction_tags(tx_id)

        self.account_repo.recalculate_balance(account_id)
        return tx

    def update_transaction(
        self,
        tx: Transaction,
        payee_name: str | None = None,
        tag_ids: Sequence[int] | None = None,
        splits: Sequence[TransactionSplit] | None = None,
    ) -> None:
        """Met à jour une opération existante et recalcule le solde du compte."""
        if not tx.id:
            return
        old_tx = self.tx_repo.get_by_id(tx.id)
        old_account_id = old_tx.account_id if old_tx else tx.account_id

        if payee_name is not None:
            if payee_name.strip():
                merchant = self.categorization_service.extract_clean_merchant(payee_name) or payee_name.strip()
                payee = self.payee_repo.get_or_create(merchant, default_category_id=tx.category_id)
                tx.payee_id = payee.id
                tx.label_clean = payee.name
            else:
                tx.payee_id = None

        tx.amount = validate_finite_amount(tx.amount)
        if tx.type != TransactionType.TRANSFER:
            tx.type = TransactionType.CREDIT if tx.amount >= 0 else TransactionType.DEBIT
        if splits is not None:
            tx.splits = list(splits)
            tx.is_split = bool(splits)

        self.tx_repo.update(tx)
        if tag_ids is not None:
            self.tag_repo.set_transaction_tags(tx.id, tag_ids)

        self.account_repo.recalculate_balance(tx.account_id)
        if old_account_id != tx.account_id:
            self.account_repo.recalculate_balance(old_account_id)

    def delete_transaction(self, transaction_id: int) -> None:
        tx = self.tx_repo.get_by_id(transaction_id)
        if not tx:
            return
        acc_id = tx.account_id
        self.tx_repo.delete(transaction_id)
        self.account_repo.recalculate_balance(acc_id)

    def bulk_delete_transactions(self, transaction_ids: Sequence[int]) -> int:
        """Supprime un lot d'opérations et recalcule le solde de tous les comptes impactés."""
        if not transaction_ids:
            return 0
        ids = list(transaction_ids)
        impacted_accounts: set[int] = set()
        chunk_size = 500
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i : i + chunk_size]
            placeholders = ",".join("?" * len(chunk))
            rows = self.conn.execute(
                f"SELECT DISTINCT account_id FROM transactions WHERE id IN ({placeholders})",  # noqa: S608  # nosec B608
                chunk,
            ).fetchall()
            for r in rows:
                if r["account_id"] is not None:
                    impacted_accounts.add(int(r["account_id"]))

        deleted = self.tx_repo.bulk_delete(ids)
        for acc_id in impacted_accounts:
            self.account_repo.recalculate_balance(acc_id)
        return deleted

    def split_transaction(self, transaction_id: int, splits: Sequence[TransactionSplit]) -> None:
        """Ventile une transaction en plusieurs sous-lignes de catégories."""
        tx = self.tx_repo.get_by_id(transaction_id)
        if not tx:
            raise ValueError("Transaction introuvable.")
        total_splits = round(sum(s.amount for s in splits), 2)
        if round(abs(total_splits - tx.amount), 2) > 0.01:
            raise ValueError(
                f"La somme des sous-lignes ({total_splits:.2f} €) doit être égale au montant de l'opération ({tx.amount:.2f} €)."
            )
        self.tx_repo.set_splits(transaction_id, splits)

    def reconcile_account(
        self,
        account_id: int,
        statement_balance: float,
        statement_date: date | None = None,
        create_adjustment: bool = False,
    ) -> ReconciliationResult:
        """
        Rapproche un compte bancaire à une date donnée (style Actual Budget / YNAB).
        Verrouille (RECONCILED) toutes les opérations pointées (CLEARED) jusqu'à statement_date.
        """
        statement_balance = validate_finite_amount(statement_balance)
        cutoff = (statement_date or date.today()).isoformat()
        acc = self.account_repo.get_by_id(account_id)
        init_bal = float(acc.initial_balance or 0.0) if acc else 0.0
        row = self.conn.execute(
            """SELECT COALESCE(SUM(amount), 0.0) as cleared_sum
               FROM transactions
               WHERE account_id = ? AND date <= ? AND status IN ('CLEARED', 'RECONCILED')""",
            (account_id, cutoff),
        ).fetchone()
        cleared_balance = round(init_bal + (float(row["cleared_sum"]) if row else 0.0), 2)
        difference = round(statement_balance - cleared_balance, 2)

        cursor = self.conn.execute(
            """UPDATE transactions
               SET status = 'RECONCILED', review_status = 'APPROVED'
               WHERE account_id = ? AND date <= ? AND status = 'CLEARED'""",
            (account_id, cutoff),
        )
        reconciled_count = cursor.rowcount
        self.conn.commit()

        adj_id = None
        if create_adjustment and abs(difference) >= 0.01:
            adj_tx = self.create_manual_transaction(
                account_id=account_id,
                tx_date=statement_date or date.today(),
                label="Ajustement de rapprochement bancaire",
                amount=difference,
                notes=f"Écart constaté lors du rapprochement au {cutoff}",
                status=TransactionStatus.RECONCILED,
            )
            adj_id = adj_tx.id
            reconciled_count += 1

        self.account_repo.recalculate_balance(account_id)
        return ReconciliationResult(
            reconciled_count=reconciled_count,
            cleared_balance=cleared_balance,
            statement_balance=statement_balance,
            difference=difference,
            adjustment_transaction_id=adj_id,
        )

    def import_file(
        self,
        file_path: Path | str,
        account_id: int,
        provider: AbstractProvider | None = None,
        mark_for_review: bool = True,
    ) -> ImportResult:
        """
        Importe un fichier bancaire, dédoublonne, catégorise automatiquement,
        associe les bénéficiaires (Payees) et met à jour le solde du compte.
        """
        path = Path(file_path)
        account = self.account_repo.get_by_id(account_id)
        if not account:
            raise ValueError(f"Compte ID {account_id} introuvable.")

        chosen_provider = provider or detect_provider(path)
        if not chosen_provider:
            raise ValueError(f"Impossible de déterminer le format du fichier {path.name}.")

        transactions = chosen_provider.import_transactions(path, account)
        total_found = len(transactions)

        active_rules = self.categorization_service.category_repo.list_rules(only_active=True)
        categorized_count = 0
        for tx in transactions:
            if mark_for_review:
                tx.review_status = ReviewStatus.NEEDS_REVIEW
            cat_id = self.categorization_service.categorize_transaction(tx, rules=active_rules)
            if cat_id is not None:
                tx.category_id = cat_id
                categorized_count += 1

            # Normalisation automatique du bénéficiaire (Payee)
            clean_kw = self.categorization_service._extract_stable_keyword(tx.label_raw)
            if clean_kw and len(clean_kw) >= 3:
                payee = self.payee_repo.get_or_create(clean_kw.title(), default_category_id=tx.category_id)
                tx.payee_id = payee.id
                if not tx.label_clean:
                    tx.label_clean = payee.name

        inserted, duplicates = self.tx_repo.insert_batch(transactions)
        self.account_repo.recalculate_balance(account_id)
        account = self.account_repo.get_by_id(account_id) or account

        return ImportResult(
            account=account,
            provider_name=chosen_provider.name,
            total_found=total_found,
            inserted_count=inserted,
            duplicates_count=duplicates,
            categorized_count=categorized_count,
        )

    def set_transaction_category(
        self, transaction_id: int, category_id: int | None, learn: bool = True
    ) -> None:
        """Assigne une catégorie à une transaction et déclenche l'apprentissage."""
        tx = self.tx_repo.get_by_id(transaction_id)
        if not tx:
            return

        self.tx_repo.update_category(transaction_id, category_id)

        if learn and category_id is not None:
            self.categorization_service.learn_from_manual_assignment(
                tx.label_raw, category_id
            )

    def set_transactions_category(
        self, transaction_ids: Sequence[int], category_id: int | None, learn: bool = False
    ) -> int:
        """Assigne une catégorie à un lot de transactions et met à jour l'apprentissage."""
        if not transaction_ids:
            return 0
        updated = self.tx_repo.bulk_update_category(transaction_ids, category_id)
        if learn and category_id is not None:
            # Apprend à partir des motifs distincts des transactions modifiées
            seen_patterns: set[str] = set()
            for tx_id in transaction_ids:
                tx = self.tx_repo.get_by_id(tx_id)
                if tx:
                    pattern = self.categorization_service._extract_stable_keyword(tx.label_raw)
                    if pattern and pattern not in seen_patterns:
                        seen_patterns.add(pattern)
                        self.categorization_service.learn_from_manual_assignment(
                            tx.label_raw, category_id
                        )
        return updated

    def find_similar_uncategorized(
        self, transaction_id: int, limit: int = 100
    ) -> list[Transaction]:
        """
        Recherche les transactions non catégorisées ayant un marchand similaire.
        Utilise are_merchants_similar pour s'assurer que seuls les vrais mêmes marchands
        sont reconnus (exclut rigoureusement le bruit bancaire comme PAIEMENT, CARTE, etc.).
        """
        tx = self.tx_repo.get_by_id(transaction_id)
        if not tx:
            return []

        from mageco.services.categorization_service import (
            BLACKLIST_NOISE_WORDS,
            are_merchants_similar,
            extract_clean_merchant,
        )

        merchant = extract_clean_merchant(tx.label_clean or tx.label_raw)
        if not merchant or len(merchant) < 3:
            return []
        if merchant.upper() in BLACKLIST_NOISE_WORDS:
            return []

        uncat_all = self.tx_repo.find_uncategorized()
        similar: list[Transaction] = []
        for other in uncat_all:
            if other.id == transaction_id:
                continue
            other_merchant = extract_clean_merchant(other.label_clean or other.label_raw)
            if are_merchants_similar(merchant, other_merchant):
                similar.append(other)
                if len(similar) >= limit:
                    break

        return similar

    def propagate_category_to_similar(
        self,
        source_tx_id: int,
        category_id: int | None,
        selected_ids: list[int] | None = None,
    ) -> int:
        """Propage la catégorie choisie aux opérations similaires non catégorisées sélectionnées."""
        if selected_ids is not None:
            if not selected_ids:
                return 0
            return self.set_transactions_category(selected_ids, category_id, learn=True)

        similar = self.find_similar_uncategorized(source_tx_id)
        if not similar:
            return 0
        similar_ids = [t.id for t in similar if t.id is not None]
        return self.set_transactions_category(similar_ids, category_id, learn=True)
