"""Service de gestion des crédits, tableaux d'amortissement et simulateur Loan Planner."""
from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.loan_repo import LoanRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.loan import AmortizationRow, LoanDetail, LoanSimulationResult
from mageco.models.transaction import (
    ReviewStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from mageco.services.transaction_service import TransactionService


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


class LoanService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.loan_repo = LoanRepository(conn)
        self.account_repo = AccountRepository(conn)
        self.tx_repo = TransactionRepository(conn)

    @staticmethod
    def compute_monthly_payment(
        principal: float,
        annual_interest_rate: float,
        duration_months: int,
        annual_insurance_rate: float = 0.0,
    ) -> tuple[float, float]:
        """
        Calcule (mensualité_totale_avec_assurance, mensualité_assurance)
        selon la formule d'amortissement à annuités constantes.
        """
        if duration_months <= 0 or principal <= 0:
            return 0.0, 0.0

        monthly_ins = round((principal * (annual_insurance_rate / 100.0)) / 12.0, 2)
        r = (annual_interest_rate / 100.0) / 12.0
        if r <= 0:
            base_payment = principal / duration_months
        else:
            base_payment = principal * (r / (1.0 - (1.0 + r) ** (-duration_months)))

        total_payment = round(base_payment + monthly_ins, 2)
        return total_payment, monthly_ins

    def create_or_update_loan(
        self, loan: LoanDetail, allow_zero_remaining: bool = False
    ) -> LoanDetail:
        """Enregistre un prêt, calcule sa mensualité si non fournie et synchronise le solde du compte associé."""
        if loan.remaining_amount < 0 or (
            loan.remaining_amount == 0 and not allow_zero_remaining and not loan.id
        ):
            loan.remaining_amount = loan.initial_amount

        if loan.monthly_payment <= 0 and loan.duration_months > 0:
            total_pmt, _ = self.compute_monthly_payment(
                loan.initial_amount,
                loan.interest_rate,
                loan.duration_months,
                loan.insurance_rate,
            )
            loan.monthly_payment = total_pmt

        if loan.start_date and loan.duration_months > 0 and not loan.end_date:
            loan.end_date = _add_months(loan.start_date, loan.duration_months)

        schedule = self.generate_amortization_schedule(loan)
        loan.total_interest = round(sum(r.interest_paid for r in schedule), 2)

        if loan.id:
            self.loan_repo.update(loan)
        else:
            existing = self.loan_repo.get_by_account_id(loan.account_id)
            if existing and existing.id:
                loan.id = existing.id
                self.loan_repo.update(loan)
            else:
                self.loan_repo.create(loan)

        # Synchroniser le solde négatif du compte LOAN associé
        self.account_repo.update_balance(loan.account_id, -abs(loan.remaining_amount))
        return loan

    def get_repayment_summary(self, loan: LoanDetail) -> dict:
        """Retourne un bilan détaillé du remboursement du prêt (montants remboursés, prochaine échéance, coût restant)."""
        sched = (
            self.generate_amortization_schedule(loan, extra_monthly=0.0, lump_sum=0.0)
            if loan.remaining_amount > 0
            else []
        )
        next_row = sched[0] if sched else None
        rem_int = round(sum(r.interest_paid for r in sched), 2)
        rem_ins = round(sum(r.insurance_paid for r in sched), 2)
        payoff_date = sched[-1].payment_date if sched else (loan.end_date or date.today())

        return {
            "loan_id": loan.id,
            "account_id": loan.account_id,
            "initial_amount": loan.initial_amount,
            "principal_repaid": loan.principal_repaid,
            "remaining_amount": loan.remaining_amount,
            "repaid_percentage": loan.repaid_percentage,
            "monthly_payment": loan.monthly_payment,
            "next_principal": next_row.principal_paid if next_row else 0.0,
            "next_interest": next_row.interest_paid if next_row else 0.0,
            "next_insurance": next_row.insurance_paid if next_row else 0.0,
            "remaining_interest": rem_int,
            "remaining_insurance": rem_ins,
            "remaining_cost": round(rem_int + rem_ins, 2),
            "remaining_months": len(sched),
            "payoff_date": payoff_date,
        }

    def record_payment(
        self,
        loan_id: int,
        extra_principal: float = 0.0,
        payment_date: date | None = None,
        checking_account_id: int | None = None,
        category_id: int | None = None,
        include_regular_installment: bool = True,
    ) -> dict:
        """
        Pointe une échéance mensuelle et/ou un remboursement anticipé :
        - Calcule la part de capital amorti, d'intérêts et d'assurance.
        - Déduit le capital amorti du capital restant dû (`remaining_amount`) et met à jour le solde du compte de prêt.
        - Enregistre l'historique d'amortissement sur le compte de prêt.
        - Optionnellement, enregistre le débit de la mensualité sur le compte courant indiqué.
        """
        loan = self.loan_repo.get_by_id(loan_id)
        if not loan:
            raise ValueError(f"Prêt ID {loan_id} introuvable.")

        eff_date = payment_date or date.today()
        balance = max(0.0, loan.remaining_amount)
        if balance <= 0:
            return {
                "loan": loan,
                "payment_total": 0.0,
                "principal_paid": 0.0,
                "interest_paid": 0.0,
                "insurance_paid": 0.0,
                "extra_principal": 0.0,
                "remaining_amount": 0.0,
                "principal_repaid": loan.principal_repaid,
                "repaid_percentage": loan.repaid_percentage,
                "checking_transaction_id": None,
            }

        r = (loan.interest_rate / 100.0) / 12.0
        monthly_ins = (
            round((loan.initial_amount * (loan.insurance_rate / 100.0)) / 12.0, 2)
            if include_regular_installment
            else 0.0
        )
        interest = round(balance * r, 2) if include_regular_installment else 0.0

        if include_regular_installment:
            base_total_pmt = loan.monthly_payment
            if base_total_pmt <= 0:
                months = max(1, loan.duration_months or 120)
                base_total_pmt, _ = self.compute_monthly_payment(
                    balance, loan.interest_rate, months, loan.insurance_rate
                )
            base_principal_and_interest = max(0.0, base_total_pmt - monthly_ins)
            scheduled_principal = max(0.0, round(base_principal_and_interest - interest, 2))
        else:
            scheduled_principal = 0.0

        extra = round(max(0.0, extra_principal), 2)
        total_principal = round(scheduled_principal + extra, 2)

        if total_principal >= balance:
            total_principal = round(balance, 2)
            extra = max(0.0, round(total_principal - scheduled_principal, 2))
            new_balance = 0.0
        else:
            new_balance = round(balance - total_principal, 2)

        payment_total = round(total_principal + interest + monthly_ins, 2)

        loan.remaining_amount = new_balance
        if include_regular_installment and loan.duration_months > 1 and new_balance > 0:
            loan.duration_months -= 1
        elif new_balance == 0:
            loan.duration_months = 0

        self.create_or_update_loan(loan, allow_zero_remaining=True)

        # Trace l'amortissement sur le compte du prêt (puis restaure le solde exact -remaining_amount)
        acc = self.account_repo.get_by_id(loan.account_id)
        acc_label = acc.name if acc else f"Prêt #{loan.id}"
        notes_detail = (
            f"Capital amorti: {total_principal:.2f} € | Intérêts: {interest:.2f} € | "
            f"Assurance: {monthly_ins:.2f} € | Restant dû: {new_balance:.2f} €"
        )
        loan_tx = Transaction(
            account_id=loan.account_id,
            date=eff_date,
            label_raw=f"REMBOURSEMENT CAPITAL {acc_label.upper()}",
            label_clean=f"Amortissement {acc_label}",
            amount=total_principal,
            type=TransactionType.TRANSFER,
            notes=notes_detail,
            status=TransactionStatus.CLEARED,
            review_status=ReviewStatus.APPROVED,
            import_source="loan_payment",
        )
        self.tx_repo.insert(loan_tx)
        self.account_repo.update_balance(loan.account_id, -abs(loan.remaining_amount))

        checking_tx_id = None
        if checking_account_id is not None and payment_total > 0:
            tx_service = TransactionService(self.conn)
            chk_tx = tx_service.create_manual_transaction(
                account_id=checking_account_id,
                tx_date=eff_date,
                label=f"ECHEANCE PRET IMMO {acc_label.upper()}",
                payee_name=acc.bank_name if acc else "Banque Prêt",
                amount=-payment_total,
                category_id=category_id,
                notes=notes_detail,
                status=TransactionStatus.CLEARED,
            )
            checking_tx_id = chk_tx.id

        return {
            "loan": loan,
            "payment_total": payment_total,
            "principal_paid": total_principal,
            "interest_paid": interest,
            "insurance_paid": monthly_ins,
            "extra_principal": extra,
            "remaining_amount": loan.remaining_amount,
            "principal_repaid": loan.principal_repaid,
            "repaid_percentage": loan.repaid_percentage,
            "checking_transaction_id": checking_tx_id,
        }

    def generate_amortization_schedule(
        self,
        loan: LoanDetail,
        extra_monthly: float = 0.0,
        lump_sum: float = 0.0,
        start_from_remaining: bool = True,
    ) -> list[AmortizationRow]:
        """Génère le tableau d'amortissement mois par mois (avec apport ponctuel ou mensualité augmentée)."""
        balance = loan.remaining_amount if (start_from_remaining and loan.remaining_amount > 0) else loan.initial_amount
        if balance <= 0:
            return []

        r = (loan.interest_rate / 100.0) / 12.0
        monthly_ins = round((loan.initial_amount * (loan.insurance_rate / 100.0)) / 12.0, 2)

        base_total_pmt = loan.monthly_payment
        if base_total_pmt <= 0:
            months = max(1, loan.duration_months or 120)
            base_total_pmt, _ = self.compute_monthly_payment(
                balance, loan.interest_rate, months, loan.insurance_rate
            )

        base_principal_and_interest = max(0.0, base_total_pmt - monthly_ins)
        min_interest_first_month = balance * r
        if base_principal_and_interest <= min_interest_first_month:
            # Sécurité pour éviter une boucle infinie si la mensualité saisie est trop faible
            base_principal_and_interest = min_interest_first_month + (balance / max(1, loan.duration_months or 120))

        rows: list[AmortizationRow] = []
        current_date = date.today()
        period = 0
        max_periods = 600  # Plafond 50 ans

        while balance > 0.01 and period < max_periods:
            period += 1
            pay_date = _add_months(current_date, period)
            interest = round(balance * r, 2)
            extra = max(0.0, extra_monthly) + (max(0.0, lump_sum) if period == 1 else 0.0)

            scheduled_principal = max(0.0, base_principal_and_interest - interest)
            total_principal = scheduled_principal + extra

            if total_principal >= balance:
                total_principal = balance
                extra = max(0.0, total_principal - scheduled_principal)
                balance = 0.0
            else:
                balance = round(balance - total_principal, 2)

            payment_total = round(total_principal + interest + monthly_ins, 2)
            rows.append(
                AmortizationRow(
                    period=period,
                    payment_date=pay_date,
                    payment_total=payment_total,
                    principal_paid=round(total_principal, 2),
                    interest_paid=interest,
                    insurance_paid=monthly_ins,
                    extra_payment=round(extra, 2),
                    remaining_balance=balance,
                )
            )

        return rows

    def simulate_early_payoff(
        self,
        loan: LoanDetail,
        extra_monthly: float = 0.0,
        lump_sum: float = 0.0,
    ) -> LoanSimulationResult:
        """
        Simulateur Loan Planner (style YNAB) :
        Compare l'échéancier actuel avec un scénario de remboursement accéléré.
        """
        base_sched = self.generate_amortization_schedule(loan, extra_monthly=0.0, lump_sum=0.0)
        accel_sched = self.generate_amortization_schedule(
            loan, extra_monthly=extra_monthly, lump_sum=lump_sum
        )

        base_months = len(base_sched)
        accel_months = len(accel_sched)
        months_saved = max(0, base_months - accel_months)

        base_int = round(sum(r.interest_paid for r in base_sched), 2)
        accel_int = round(sum(r.interest_paid for r in accel_sched), 2)
        int_saved = round(max(0.0, base_int - accel_int), 2)

        base_ins = round(sum(r.insurance_paid for r in base_sched), 2)
        accel_ins = round(sum(r.insurance_paid for r in accel_sched), 2)
        total_saved = round(int_saved + max(0.0, base_ins - accel_ins), 2)

        today = date.today()
        payoff_base = base_sched[-1].payment_date if base_sched else today
        payoff_accel = accel_sched[-1].payment_date if accel_sched else today

        return LoanSimulationResult(
            baseline_months=base_months,
            accelerated_months=accel_months,
            months_saved=months_saved,
            baseline_total_interest=base_int,
            accelerated_total_interest=accel_int,
            interest_saved=int_saved,
            baseline_total_insurance=base_ins,
            accelerated_total_insurance=accel_ins,
            total_cost_saved=total_saved,
            payoff_date_baseline=payoff_base,
            payoff_date_accelerated=payoff_accel,
            baseline_schedule=base_sched,
            accelerated_schedule=accel_sched,
        )
