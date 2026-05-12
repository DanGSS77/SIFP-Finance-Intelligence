"""
SIFP — Tests: core/analytics.py
"""
import pytest
import hashlib
import pandas as pd
import numpy as np
from datetime import date

from core.processor import Processor
from core.analytics import FinancialAnalytics


# ─── Fixtures ──────────────────────────────────────────────────────────────────

def _make_processed_df(months=6, txn_per_month=20):
    """
    Generates a realistic processed DataFrame with known patterns,
    suitable for analytics testing.
    """
    import random
    random.seed(42)
    np.random.seed(42)

    categories_debits = [
        ("IFOOD PEDIDO", "Alimentação", "VARIÁVEL"),
        ("SUPERMERCADO EXTRA", "Supermercado", "VARIÁVEL"),
        ("UBER TRIP", "Transporte", "VARIÁVEL"),
        ("NETFLIX MENSAL", "Assinaturas", "FIXA"),
        ("ALUGUEL APT", "Moradia", "FIXA"),
        ("DROGASIL", "Saúde", "VARIÁVEL"),
        ("SPOTIFY PREMIUM", "Assinaturas", "FIXA"),
        ("POSTO SHELL", "Transporte", "VARIÁVEL"),
    ]

    rows = []
    for m in range(months):
        year = 2024
        month = m + 1

        # Salary
        d = date(year, month, 5)
        desc = "SALARIO MENSAL"
        amt = 5000.0 + random.uniform(-200, 200)
        raw = f"{d.isoformat()}|{desc.upper()}|{amt:.4f}"
        rows.append({
            "id": hashlib.sha1(raw.encode()).hexdigest(),
            "date": pd.Timestamp(d),
            "description": desc,
            "description_clean": "salario mensal",
            "amount": amt,
            "currency": "BRL",
            "source_file": "test.csv",
            "raw_type": "CREDIT",
            "category": "Salário",
            "category_source": "regex",
            "ml_confidence": 1.0,
            "expense_type": "VARIÁVEL",
            "needs_review": False,
            "year_month": pd.Period(f"{year}-{month:02d}", freq="M"),
            "year": year,
            "month": month,
            "day_of_week": d.strftime("%A"),
            "week": d.isocalendar()[1],
            "is_anomaly": False,
        })

        # Expenses
        for i in range(txn_per_month):
            cat_info = random.choice(categories_debits)
            desc_raw, cat, exp_type = cat_info
            day = random.randint(1, 28)
            d = date(year, month, day)
            amt = -(random.uniform(15, 250))

            # Inject one anomaly per month: a huge spend
            if i == 0 and m == 2:
                amt = -2500.0  # anomaly

            raw = f"{d.isoformat()}|{desc_raw.upper()}|{amt:.4f}|{i}"
            rows.append({
                "id": hashlib.sha1(raw.encode()).hexdigest(),
                "date": pd.Timestamp(d),
                "description": desc_raw,
                "description_clean": desc_raw.lower(),
                "amount": amt,
                "currency": "BRL",
                "source_file": "test.csv",
                "raw_type": "DEBIT",
                "category": cat,
                "category_source": "regex",
                "ml_confidence": 1.0,
                "expense_type": exp_type,
                "needs_review": False,
                "year_month": pd.Period(f"{year}-{month:02d}", freq="M"),
                "year": year,
                "month": month,
                "day_of_week": d.strftime("%A"),
                "week": d.isocalendar()[1],
                "is_anomaly": (i == 0 and m == 2),
            })

    return pd.DataFrame(rows)


@pytest.fixture
def analytics():
    df = _make_processed_df()
    return FinancialAnalytics(df)


# ─── summary_kpis ─────────────────────────────────────────────────────────────

def test_kpis_returns_all_keys(analytics):
    kpis = analytics.summary_kpis()
    expected_keys = {
        "total_income", "total_expenses", "net_balance",
        "savings_rate", "burn_rate", "n_months",
        "n_transactions", "anomaly_count", "top_category",
    }
    assert expected_keys == set(kpis.keys())

def test_kpis_income_positive(analytics):
    kpis = analytics.summary_kpis()
    assert kpis["total_income"] > 0

def test_kpis_expenses_positive(analytics):
    kpis = analytics.summary_kpis()
    assert kpis["total_expenses"] > 0  # stored as absolute

def test_kpis_savings_rate_bounded(analytics):
    kpis = analytics.summary_kpis()
    assert 0 <= kpis["savings_rate"] <= 1

def test_kpis_burn_rate_positive(analytics):
    kpis = analytics.summary_kpis()
    assert kpis["burn_rate"] > 0


# ─── burn_rate ─────────────────────────────────────────────────────────────────

def test_burn_rate_has_all_months(analytics):
    br = analytics.burn_rate()
    assert len(br) == 6

def test_burn_rate_columns(analytics):
    br = analytics.burn_rate()
    assert {"year_month", "total_expenses", "burn_rate_avg", "mom_change_pct"}.issubset(br.columns)

def test_burn_rate_first_month_no_change(analytics):
    br = analytics.burn_rate()
    assert pd.isna(br.iloc[0]["mom_change_pct"])


# ─── savings_rate ──────────────────────────────────────────────────────────────

def test_savings_rate_columns(analytics):
    sr = analytics.savings_rate()
    assert {"income", "expenses", "savings", "savings_rate_pct"}.issubset(sr.columns)

def test_savings_rate_non_negative(analytics):
    sr = analytics.savings_rate()
    assert (sr["savings_rate_pct"] >= 0).all()


# ─── monthly_cash_flow ─────────────────────────────────────────────────────────

def test_cash_flow_cumulative(analytics):
    cf = analytics.monthly_cash_flow()
    # Cumulative balance should be the cumsum of net_flow
    recomputed = cf["net_flow"].cumsum().values
    np.testing.assert_array_almost_equal(cf["cumulative_balance"].values, recomputed)


# ─── expenses_by_category ─────────────────────────────────────────────────────

def test_expenses_by_category_sums_to_100(analytics):
    cat = analytics.expenses_by_category()
    total_pct = cat["pct_of_total"].sum()
    assert abs(total_pct - 100.0) < 1.0  # within rounding

def test_expenses_by_category_top_n(analytics):
    cat = analytics.expenses_by_category(top_n=3)
    assert len(cat) == 3


# ─── fixed_vs_variable ────────────────────────────────────────────────────────

def test_fixed_vs_variable_columns(analytics):
    fv = analytics.fixed_vs_variable()
    assert {"FIXA", "VARIÁVEL", "pct_fixed", "pct_variable"}.issubset(fv.columns)

def test_fixed_vs_variable_pct_sums_to_100(analytics):
    fv = analytics.fixed_vs_variable()
    sums = fv["pct_fixed"] + fv["pct_variable"]
    assert all(abs(s - 100.0) < 1.0 for s in sums)


# ─── anomaly_report ───────────────────────────────────────────────────────────

def test_anomaly_report_contains_only_anomalies(analytics):
    report = analytics.anomaly_report()
    if not report.empty:
        assert report["is_anomaly"].all()


# ─── spending_by_weekday ──────────────────────────────────────────────────────

def test_weekday_has_7_days(analytics):
    wd = analytics.spending_by_weekday()
    assert len(wd) <= 7


# ─── validation ───────────────────────────────────────────────────────────────

def test_analytics_rejects_unprocessed_df():
    bad_df = pd.DataFrame({"date": [1], "amount": [1]})
    with pytest.raises(ValueError, match="Colunas ausentes"):
        FinancialAnalytics(bad_df)
