"""
SIFP — Tests: core/ingestion.py
"""
import pytest
import csv
import io
from datetime import date
from pathlib import Path
import pandas as pd

from core.ingestion import (
    IngestionHandler,
    TransactionRecord,
    CSVMapping,
    PRESET_MAPPINGS,
    _generate_id,
)

# ─── Fixtures ──────────────────────────────────────────────────────────────────

NUBANK_CSV = """date,title,amount
2024-01-05,IFOOD,"-45.90"
2024-01-10,UBER,"-22.50"
2024-01-15,SALARIO,"3500.00"
2024-01-20,NETFLIX,"-39.90"
"""

ITAU_CSV = "ignore\nignore\nignore\nData,Histórico,Débito,Crédito\n10/01/2024,SUPERMERCADO,150.00,\n15/01/2024,SALARIO,,4000.00\n20/01/2024,FARMACIA,80.50,\n"

# ─── _generate_id ──────────────────────────────────────────────────────────────

def test_generate_id_is_deterministic():
    d = date(2024, 1, 1)
    id1 = _generate_id(d, "UBER", -22.50)
    id2 = _generate_id(d, "UBER", -22.50)
    assert id1 == id2

def test_generate_id_differs_on_amount():
    d = date(2024, 1, 1)
    id1 = _generate_id(d, "UBER", -22.50)
    id2 = _generate_id(d, "UBER", -25.00)
    assert id1 != id2

def test_generate_id_length():
    d = date(2024, 1, 1)
    assert len(_generate_id(d, "TEST", 0.0)) == 40

# ─── CSV Parsing ───────────────────────────────────────────────────────────────

def test_load_nubank_csv(tmp_path):
    f = tmp_path / "nubank.csv"
    f.write_text(NUBANK_CSV, encoding="utf-8")
    handler = IngestionHandler()
    records = handler.load(f, bank_preset="nubank")
    assert len(records) == 4
    assert all(isinstance(r, TransactionRecord) for r in records)

def test_nubank_amounts_signed_correctly(tmp_path):
    f = tmp_path / "nubank.csv"
    f.write_text(NUBANK_CSV, encoding="utf-8")
    handler = IngestionHandler()
    records = handler.load(f, bank_preset="nubank")
    debits = [r for r in records if r.amount < 0]
    credits = [r for r in records if r.amount > 0]
    assert len(debits) == 3
    assert len(credits) == 1

def test_load_itau_csv(tmp_path):
    f = tmp_path / "itau.csv"
    f.write_text(ITAU_CSV, encoding="latin-1")
    handler = IngestionHandler()
    records = handler.load(f, bank_preset="itau")
    assert len(records) == 3

def test_itau_debit_is_negative(tmp_path):
    f = tmp_path / "itau.csv"
    f.write_text(ITAU_CSV, encoding="latin-1")
    handler = IngestionHandler()
    records = handler.load(f, bank_preset="itau")
    debit = next(r for r in records if "SUPERMERCADO" in r.description)
    credit = next(r for r in records if "SALARIO" in r.description)
    assert debit.amount < 0
    assert credit.amount > 0

def test_file_not_found_raises():
    handler = IngestionHandler()
    with pytest.raises(FileNotFoundError):
        handler.load("/tmp/nonexistent_file_sifp.csv")

def test_unsupported_format_raises(tmp_path):
    f = tmp_path / "data.xlsx"
    f.write_bytes(b"fake excel")
    handler = IngestionHandler()
    with pytest.raises(ValueError, match="Formato não suportado"):
        handler.load(f)

def test_invalid_preset_raises(tmp_path):
    f = tmp_path / "data.csv"
    f.write_text("date,title,amount\n2024-01-01,TEST,10.00\n")
    handler = IngestionHandler()
    with pytest.raises(ValueError, match="Preset"):
        handler.load(f, bank_preset="banco_inexistente")

# ─── to_dataframe ──────────────────────────────────────────────────────────────

def test_to_dataframe_types(tmp_path):
    f = tmp_path / "nubank.csv"
    f.write_text(NUBANK_CSV, encoding="utf-8")
    handler = IngestionHandler()
    records = handler.load(f, bank_preset="nubank")
    df = handler.to_dataframe(records)
    assert pd.api.types.is_datetime64_any_dtype(df["date"])
    assert pd.api.types.is_float_dtype(df["amount"])

def test_to_dataframe_empty():
    handler = IngestionHandler()
    df = handler.to_dataframe([])
    assert df.empty

def test_to_dataframe_sorted_by_date(tmp_path):
    f = tmp_path / "nubank.csv"
    f.write_text(NUBANK_CSV, encoding="utf-8")
    handler = IngestionHandler()
    records = handler.load(f, bank_preset="nubank")
    df = handler.to_dataframe(records)
    assert df["date"].is_monotonic_increasing

# ─── load_directory ────────────────────────────────────────────────────────────

def test_load_directory_multiple_files(tmp_path):
    for i in range(3):
        f = tmp_path / f"nubank_{i}.csv"
        f.write_text(NUBANK_CSV, encoding="utf-8")

    handler = IngestionHandler()
    records = handler.load_directory(tmp_path, bank_preset="nubank")
    # 4 transações × 3 arquivos = 12
    assert len(records) == 12

def test_load_directory_skips_bad_files(tmp_path):
    good = tmp_path / "nubank.csv"
    good.write_text(NUBANK_CSV, encoding="utf-8")
    bad = tmp_path / "bad.csv"
    bad.write_text("col_inexistente\nvalue\n")

    handler = IngestionHandler()
    # Não deve levantar exceção; o arquivo ruim é ignorado com warning
    records = handler.load_directory(tmp_path, bank_preset="nubank")
    assert len(records) == 4

# ─── Presets ───────────────────────────────────────────────────────────────────

def test_all_presets_exist():
    expected = {"nubank", "itau", "bradesco", "inter", "c6bank"}
    assert expected.issubset(set(PRESET_MAPPINGS.keys()))
