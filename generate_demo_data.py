#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  SIFP — generate_demo_data.py                                               ║
║  Gerador de dados sintéticos realistas para demonstração e testes           ║
╚══════════════════════════════════════════════════════════════════════════════╝

Gera um CSV simulando 12 meses de extrato bancário no formato Nubank,
com distribuições realistas de gastos por categoria e sazonalidade.

Uso:
    python generate_demo_data.py
    → Cria data/raw/demo_extrato_nubank.csv
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np

random.seed(42)
np.random.seed(42)

OUTPUT_DIR = Path(__file__).parent / "data" / "raw"

# ─── Configuração de Categorias ─────────────────────────────────────────────

EXPENSE_TEMPLATES = [
    # (description_pattern, base_amount, std_dev, frequency_per_month)
    # Alimentação
    ("IFOOD *RESTAURANTE", -45, 25, 8),
    ("RAPPI *DELIVERY", -38, 15, 4),
    ("UBER EATS *PEDIDO", -52, 20, 3),
    ("PADARIA SANTA MARIA", -18, 8, 10),
    ("RESTAURANTE BOA MESA", -65, 30, 3),
    # Supermercado
    ("SUPERMERCADO EXTRA", -220, 80, 4),
    ("CARREFOUR HIPER", -350, 120, 2),
    ("ATACADAO ATACADISTA", -280, 100, 1),
    ("HORTIFRUTI NATURAL", -45, 15, 3),
    # Transporte
    ("UBER *TRIP", -22, 10, 12),
    ("99 POP CORRIDA", -18, 8, 6),
    ("POSTO SHELL COMBUSTIVEL", -180, 40, 3),
    ("POSTO IPIRANGA", -160, 35, 2),
    ("SEM PARAR PEDAGIO", -15, 5, 4),
    ("ESTACIONAMENTO CENTRO", -12, 5, 5),
    # Moradia (fixas)
    ("ALUGUEL APARTAMENTO", -2200, 0, 1),
    ("CONDOMINIO EDIFICIO", -580, 20, 1),
    ("ENEL ENERGIA ELETRICA", -165, 45, 1),
    ("SABESP AGUA ESGOTO", -85, 25, 1),
    ("CLARO INTERNET FIBRA", -119, 0, 1),
    ("VIVO CELULAR", -79, 0, 1),
    # Assinaturas (fixas)
    ("NETFLIX MENSAL", -39.9, 0, 1),
    ("SPOTIFY PREMIUM", -21.9, 0, 1),
    ("AMAZON PRIME", -14.9, 0, 1),
    ("ADOBE CREATIVE CLOUD", -114, 0, 1),
    ("GOOGLE ONE 200GB", -10.9, 0, 1),
    # Saúde
    ("DROGASIL FARMACIA", -68, 40, 2),
    ("DROGA RAIA MEDICAMENTO", -55, 30, 1),
    ("CLINICA SAO LUCAS CONSULTA", -250, 100, 0.3),
    ("LABORATORIO FLEURY EXAME", -180, 80, 0.2),
    # Educação
    ("UDEMY CURSO ONLINE", -29.9, 10, 0.5),
    ("ALURA ASSINATURA", -89, 0, 1),
    ("LIVRARIA CULTURA", -65, 40, 0.5),
    # Lazer
    ("CINEMA CINEMARK INGRESSO", -42, 15, 1),
    ("INGRESSO SHOW EVENTO", -150, 80, 0.3),
    # Compras
    ("MAGAZINE LUIZA ELETRO", -350, 200, 0.4),
    ("AMAZON BR COMPRA", -120, 80, 1),
    ("MERCADO LIVRE MARKETPLACE", -85, 60, 0.7),
    ("SHOPEE PEDIDO", -55, 35, 1.5),
    # Pet
    ("PET SHOP ANIMAL PLANET", -95, 30, 1),
    ("VETERINARIO DR BICHANO", -180, 60, 0.3),
    # Seguros
    ("PORTO SEGURO AUTO", -285, 0, 1),
    # Tarifas
    ("TARIFA BANCARIA MANUTENCAO", -28, 0, 1),
]

INCOME_TEMPLATES = [
    ("SALARIO EMPRESA XYZ LTDA", 8500, 200, 1),
    ("FREELANCE PROJETO WEB", 1500, 800, 0.4),
    ("PIX RECEBIDO REEMBOLSO", 120, 80, 0.5),
]


def generate_demo_csv(
    output_path: Path,
    start_year: int = 2024,
    start_month: int = 1,
    n_months: int = 12,
) -> int:
    """
    Gera CSV no formato Nubank com transações sintéticas realistas.

    Parameters
    ----------
    output_path : Path
        Caminho do CSV de saída.
    start_year : int
        Ano inicial dos dados.
    start_month : int
        Mês inicial.
    n_months : int
        Número de meses a gerar.

    Returns
    -------
    int
        Número total de transações geradas.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    transactions = []

    for m_offset in range(n_months):
        month = (start_month - 1 + m_offset) % 12 + 1
        year = start_year + (start_month - 1 + m_offset) // 12

        # Sazonalidade: dezembro e janeiro gastam mais (+20%)
        seasonal_mult = 1.2 if month in (12, 1) else 1.0
        # Fevereiro é mais curto
        max_day = 28 if month == 2 else 30

        # Despesas
        for desc_pattern, base_amt, std, freq in EXPENSE_TEMPLATES:
            # Determina quantas vezes essa despesa aparece no mês
            n_occurrences = int(freq)
            if freq < 1:
                n_occurrences = 1 if random.random() < freq else 0
            elif freq != int(freq):
                n_occurrences = int(freq) + (1 if random.random() < (freq - int(freq)) else 0)

            for _ in range(n_occurrences):
                day = random.randint(1, max_day)
                d = date(year, month, day)

                if std > 0:
                    amount = round(base_amt * seasonal_mult + random.gauss(0, std), 2)
                    amount = min(amount, -1.0)  # garante negativo
                else:
                    amount = round(base_amt * (1 if base_amt < 0 else seasonal_mult), 2)

                transactions.append({
                    "date": d.isoformat(),
                    "title": desc_pattern,
                    "amount": f"{amount:.2f}",
                })

        # Receitas
        for desc_pattern, base_amt, std, freq in INCOME_TEMPLATES:
            n_occurrences = int(freq)
            if freq < 1:
                n_occurrences = 1 if random.random() < freq else 0

            for _ in range(n_occurrences):
                day = 5 if "SALARIO" in desc_pattern else random.randint(1, max_day)
                d = date(year, month, day)
                amount = round(base_amt + random.gauss(0, std), 2)
                amount = max(amount, 1.0)

                transactions.append({
                    "date": d.isoformat(),
                    "title": desc_pattern,
                    "amount": f"{amount:.2f}",
                })

    # Ordena por data
    transactions.sort(key=lambda t: t["date"])

    # Escreve CSV
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["date", "title", "amount"])
        writer.writeheader()
        writer.writerows(transactions)

    return len(transactions)


if __name__ == "__main__":
    output = OUTPUT_DIR / "demo_extrato_nubank.csv"
    n = generate_demo_csv(output, start_year=2024, start_month=1, n_months=12)
    print(f"✅ {n} transações geradas em {output}")
    print(f"   Use no dashboard: banco = 'nubank'")
