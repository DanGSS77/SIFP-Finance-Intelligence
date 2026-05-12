"""
SIFP — Tests: core/processor.py
"""
import pytest
import pandas as pd
import numpy as np
from datetime import date, datetime

from core.processor import (
    normalize_text,
    CategorizationEngine,
    Processor,
    REGEX_RULES,
    FIXED_EXPENSE_CATEGORIES,
)


# ─── normalize_text ────────────────────────────────────────────────────────────

def test_normalize_lowercase():
    assert normalize_text("IFOOD RESTAURANTE") == "ifood restaurante"

def test_normalize_removes_accents():
    result = normalize_text("Farmácia São João")
    assert "a" in result  # á → a
    assert "ã" not in result

def test_normalize_removes_special_chars():
    result = normalize_text("PIX - R$ 50,00 ***")
    assert "$" not in result
    assert "*" not in result

def test_normalize_collapses_spaces():
    result = normalize_text("  multiple   spaces   here  ")
    assert "  " not in result
    assert result == "multiple spaces here"

def test_normalize_empty_string():
    assert normalize_text("") == ""


# ─── Regex Categorization ─────────────────────────────────────────────────────

def test_regex_ifood():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("ifood pedido 12345") == "Alimentação"

def test_regex_uber():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("uber trip") == "Transporte"

def test_regex_netflix():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("netflix assinatura mensal") == "Assinaturas"

def test_regex_supermercado():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("supermercado extra") == "Supermercado"

def test_regex_farmacia():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("drogasil loja 42") == "Saúde"

def test_regex_no_match():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("xyzzy unknown merchant 99") is None

def test_regex_aluguel():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("aluguel apartamento") == "Moradia"

def test_regex_salario():
    engine = CategorizationEngine.__new__(CategorizationEngine)
    engine._pipeline = None
    assert engine._match_regex("salario mensal") == "Salário"


# ─── Fixed vs Variable Categories ─────────────────────────────────────────────

def test_fixed_categories_are_set():
    assert "Moradia" in FIXED_EXPENSE_CATEGORIES
    assert "Assinaturas" in FIXED_EXPENSE_CATEGORIES

def test_variable_categories_not_in_fixed():
    assert "Alimentação" not in FIXED_EXPENSE_CATEGORIES
    assert "Transporte" not in FIXED_EXPENSE_CATEGORIES


# ─── Processor Pipeline ───────────────────────────────────────────────────────

def _make_raw_df(n=10):
    """Helper: creates a minimal raw DataFrame simulating ingestion output."""
    import hashlib
    rows = []
    descs = [
        "IFOOD PEDIDO 123", "UBER TRIP", "NETFLIX MENSAL",
        "SUPERMERCADO EXTRA", "SALARIO MENSAL", "DROGASIL FARMACIA",
        "SPOTIFY PREMIUM", "POSTO SHELL", "ALUGUEL APT", "PIX RECEBIDO",
    ]
    for i in range(n):
        d = date(2024, 1, (i % 28) + 1)
        desc = descs[i % len(descs)]
        amt = -50.0 * (i + 1) if i != 4 and i != 9 else 3500.0
        raw = f"{d.isoformat()}|{desc.strip().upper()}|{amt:.4f}"
        tid = hashlib.sha1(raw.encode()).hexdigest()
        rows.append({
            "id": tid,
            "date": pd.Timestamp(d),
            "description": desc,
            "amount": amt,
            "currency": "BRL",
            "source_file": "test.csv",
            "raw_type": "DEBIT" if amt < 0 else "CREDIT",
        })
    return pd.DataFrame(rows)


def test_processor_adds_required_columns():
    df_raw = _make_raw_df()
    processor = Processor(model_path="/tmp/sifp_test_model.joblib")
    result = processor.run(df_raw)
    expected_cols = {"category", "category_source", "expense_type",
                     "is_anomaly", "year_month", "description_clean"}
    assert expected_cols.issubset(set(result.columns))

def test_processor_categorizes_known_merchants():
    df_raw = _make_raw_df()
    processor = Processor(model_path="/tmp/sifp_test_model.joblib")
    result = processor.run(df_raw)
    ifood_row = result[result["description"].str.contains("IFOOD")].iloc[0]
    assert ifood_row["category"] == "Alimentação"
    assert ifood_row["category_source"] == "regex"

def test_processor_deduplicates():
    df1 = _make_raw_df(5)
    df2 = pd.concat([df1, df1]).reset_index(drop=True)  # duplicate all
    processor = Processor(model_path="/tmp/sifp_test_model.joblib")
    result = processor.run(df2)
    assert len(result) == 5

def test_processor_adds_date_columns():
    df_raw = _make_raw_df()
    processor = Processor(model_path="/tmp/sifp_test_model.joblib")
    result = processor.run(df_raw)
    assert "year" in result.columns
    assert "month" in result.columns
    assert "day_of_week" in result.columns

def test_processor_validates_schema():
    bad_df = pd.DataFrame({"wrong_col": [1, 2, 3]})
    processor = Processor(model_path="/tmp/sifp_test_model.joblib")
    with pytest.raises(ValueError, match="Colunas ausentes"):
        processor.run(bad_df)

def test_processor_expense_type_assignment():
    df_raw = _make_raw_df()
    processor = Processor(model_path="/tmp/sifp_test_model.joblib")
    result = processor.run(df_raw)
    netflix_row = result[result["description"].str.contains("NETFLIX")].iloc[0]
    assert netflix_row["expense_type"] == "FIXA"
    ifood_row = result[result["description"].str.contains("IFOOD")].iloc[0]
    assert ifood_row["expense_type"] == "VARIÁVEL"
