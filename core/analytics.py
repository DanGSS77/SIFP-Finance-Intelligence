"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  SIFP — core/analytics.py                                                   ║
║  Responsabilidade: Cálculo de KPIs financeiros e geração de relatórios      ║
╚══════════════════════════════════════════════════════════════════════════════╝

KPIs implementados:
  - Burn Rate Mensal          : média de gastos por mês
  - Savings Rate              : percentual da renda poupada
  - Cash Flow Líquido         : receita - despesas por período
  - Gastos por Categoria      : agrupamento mensal com variação %
  - Despesas Fixas vs. Variáveis: decomposição do orçamento
  - Ranking de Categorias     : top N maiores centros de custo
  - Detecção de Anomalias     : resumo de lançamentos atípicos

Fórmulas documentadas em LaTeX no arquivo docs/SIFP_Architecture.md.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table

# ─── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="[%Y-%m-%d %H:%M:%S]",
    handlers=[RichHandler(rich_tracebacks=True, markup=True)],
)
log = logging.getLogger("sifp.analytics")
console = Console()


# ─── Motor de Analytics ────────────────────────────────────────────────────────


class FinancialAnalytics:
    """
    Calculadora de KPIs e relatórios financeiros pessoais.

    Recebe o DataFrame processado pelo ``Processor`` e expõe métodos
    independentes para cada análise. Todos os métodos retornam DataFrames
    ou dicionários prontos para visualização no dashboard Streamlit.

    Parameters
    ----------
    df : pd.DataFrame
        DataFrame enriquecido com colunas: date, amount, category,
        expense_type, year_month, is_anomaly.

    Examples
    --------
    >>> analytics = FinancialAnalytics(df_processed)
    >>> kpis = analytics.summary_kpis()
    >>> burn_rate = analytics.burn_rate()
    >>> monthly_flow = analytics.monthly_cash_flow()
    """

    INCOME_CATEGORIES = {"Salário", "Renda Extra", "Investimentos"}
    TRANSFER_CATEGORIES = {"Transferência"}

    def __init__(self, df: pd.DataFrame) -> None:
        self._validate(df)
        self.df = df.copy()
        # Receitas: apenas categorias que são efetivamente entradas
        self._income = self.df[
            (self.df["amount"] > 0)
            & (self.df["category"].isin(self.INCOME_CATEGORIES))
        ].copy()
        
        # Despesas: tudo que não for receita nem transferência
        # Valores positivos aqui (como estornos de iFood/Uber) atuarão
        # como redutores matemáticos das despesas negativas
        self._expenses = self.df[
            (~self.df["category"].isin(self.TRANSFER_CATEGORIES))
            & (~self.df["category"].isin(self.INCOME_CATEGORIES))
        ].copy()

    # ── KPIs Globais ───────────────────────────────────────────────────────────

    def summary_kpis(self) -> Dict:
        """
        Calcula os KPIs globais do período completo.

        Returns
        -------
        Dict com as chaves:
            - ``total_income``      : receita total no período
            - ``total_expenses``    : despesas totais no período (positivo)
            - ``net_balance``       : saldo líquido (receita - despesas)
            - ``savings_rate``      : taxa de poupança média (0–1)
            - ``burn_rate``         : gasto médio mensal
            - ``n_months``          : número de meses no período
            - ``n_transactions``    : total de transações
            - ``anomaly_count``     : transações atípicas detectadas
            - ``top_category``      : categoria de maior gasto
        """
        total_income = self._income["amount"].sum()
        total_expenses = self._expenses["amount"].sum()  # negativo
        net = total_income + total_expenses

        n_months = self.df["year_month"].nunique()
        burn_rate = abs(total_expenses) / max(n_months, 1)

        savings_rate = 0.0
        if total_income > 0:
            savings_rate = net / total_income

        top_cat = (
            self._expenses.groupby("category")["amount"]
            .sum()
            .abs()
            .idxmax()
            if not self._expenses.empty else "N/A"
        )

        kpis = {
            "total_income": total_income,
            "total_expenses": abs(total_expenses),
            "net_balance": net,
            "savings_rate": savings_rate,
            "burn_rate": burn_rate,
            "n_months": n_months,
            "n_transactions": len(self.df),
            "anomaly_count": int(self.df["is_anomaly"].sum()),
            "top_category": top_cat,
        }

        self._print_kpis(kpis)
        return kpis

    def budget_analysis(self) -> pd.DataFrame:
        """
        Compara o gasto real com o limite de orçamento definido por categoria.
        """
        if "budget_limit" not in self.df.columns:
            return pd.DataFrame()
            
        actual = self._expenses.groupby("category")["amount"].sum().abs().reset_index()
        actual.columns = ["category", "actual"]
        
        limits = self.df.groupby("category")["budget_limit"].max().reset_index()
        
        merged = pd.merge(actual, limits, on="category")
        merged = merged[merged["budget_limit"] > 0] # Apenas categorias com orçamento
        
        merged["remaining"] = merged["budget_limit"] - merged["actual"]
        merged["percent"] = (merged["actual"] / merged["budget_limit"]) * 100
        
        return merged.sort_values("percent", ascending=False)

    def mom_anomalies(self, threshold: float = 0.3) -> pd.DataFrame:
        """
        Detecta variações bruscas de gastos Month-over-Month por categoria.
        """
        if self._expenses.empty:
            return pd.DataFrame()
            
        monthly = self._expenses.groupby(["year_month", "category"])["amount"].sum().abs().unstack(fill_value=0)
        if len(monthly) < 2:
            return pd.DataFrame()
            
        changes = monthly.pct_change().stack().reset_index()
        changes.columns = ["year_month", "category", "change"]
        
        # Filtrar mudanças infinitas (de 0 para algo) ou anomalias reais
        anomalies = changes[
            (changes["change"] > threshold) & 
            (np.isfinite(changes["change"]))
        ].sort_values("change", ascending=False)
        
        anomalies["year_month"] = anomalies["year_month"].astype(str)
        return anomalies

    def deterministic_cash_flow(self) -> pd.DataFrame:
        """
        Gera uma projeção de fluxo de caixa baseada apenas em transações planejadas.
        """
        planned = self.df[self.df["is_planned"] == True].copy()
        if planned.empty:
            return pd.DataFrame()
            
        proj = planned.groupby("year_month")["amount"].sum().reset_index()
        proj["year_month"] = proj["year_month"].astype(str)
        return proj

    # ── Burn Rate ──────────────────────────────────────────────────────────────

    def burn_rate(self) -> pd.DataFrame:
        """
        Calcula o Burn Rate (total de gastos) por mês.

        Fórmula:
            B_m = Σ |d_t|  para t ∈ T_m

        Returns
        -------
        pd.DataFrame
            Colunas: year_month, total_expenses, burn_rate_avg,
                     mom_change_pct (variação mês a mês em %)
        """
        monthly = (
            self._expenses
            .groupby("year_month")["amount"]
            .sum()
            .abs()
            .reset_index()
            .rename(columns={"amount": "total_expenses"})
            .sort_values("year_month")
        )

        monthly["burn_rate_avg"] = monthly["total_expenses"].expanding().mean()
        monthly["mom_change_pct"] = monthly["total_expenses"].pct_change() * 100
        monthly["year_month"] = monthly["year_month"].astype(str)

        return monthly

    # ── Savings Rate ───────────────────────────────────────────────────────────

    def savings_rate(self) -> pd.DataFrame:
        """
        Calcula a taxa de poupança mensal.

        Fórmula:
            S_m = 1 - |D_m| / C_m

        Onde D_m = total de débitos e C_m = total de créditos do mês m.

        Returns
        -------
        pd.DataFrame
            Colunas: year_month, income, expenses, savings, savings_rate_pct
        """
        monthly_exp = (
            self._expenses.groupby("year_month")["amount"].sum().abs()
        )
        monthly_inc = (
            self._income.groupby("year_month")["amount"].sum()
        )

        df_sr = pd.DataFrame({
            "income": monthly_inc,
            "expenses": monthly_exp,
        }).fillna(0).reset_index()

        df_sr["savings"] = df_sr["income"] - df_sr["expenses"]
        df_sr["savings_rate_pct"] = np.where(
            df_sr["income"] > 0,
            (df_sr["savings"] / df_sr["income"] * 100),
            0.0,
        )
        df_sr["year_month"] = df_sr["year_month"].astype(str)
        df_sr.sort_values("year_month", inplace=True)
        return df_sr

    # ── Cash Flow ──────────────────────────────────────────────────────────────

    def monthly_cash_flow(self) -> pd.DataFrame:
        """
        Calcula o fluxo de caixa líquido por mês.

        O saldo acumulado é calculado como saldo corrente mês a mês,
        útil para detectar tendências de endividamento ou acumulação.

        Returns
        -------
        pd.DataFrame
            Colunas: year_month, income, expenses, net_flow, cumulative_balance
        """
        sr = self.savings_rate()
        sr["net_flow"] = sr["income"] - sr["expenses"]
        sr["cumulative_balance"] = sr["net_flow"].cumsum()
        return sr[["year_month", "income", "expenses", "net_flow", "cumulative_balance"]]

    # ── Gastos por Categoria ───────────────────────────────────────────────────

    def expenses_by_category(
        self,
        period: Optional[str] = None,
        top_n: Optional[int] = None,
    ) -> pd.DataFrame:
        """
        Agrega os gastos totais por categoria.

        Parameters
        ----------
        period : Optional[str]
            Filtro de período no formato "YYYY-MM" (ex: "2024-03").
            Se None, considera o período completo.
        top_n : Optional[int]
            Retorna apenas as N maiores categorias de gasto.

        Returns
        -------
        pd.DataFrame
            Colunas: category, total, pct_of_total, expense_type
        """
        df = self._expenses.copy()

        if period:
            df = df[df["year_month"].astype(str) == period]

        agg = (
            df.groupby(["category", "expense_type"])["amount"]
            .sum()
            .abs()
            .reset_index()
            .rename(columns={"amount": "total"})
            .sort_values("total", ascending=False)
        )

        total = agg["total"].sum()
        agg["pct_of_total"] = (agg["total"] / total * 100).round(2) if total > 0 else 0

        if top_n:
            agg = agg.head(top_n)

        return agg.reset_index(drop=True)

    # ── Despesas Fixas vs. Variáveis ───────────────────────────────────────────

    def fixed_vs_variable(self) -> pd.DataFrame:
        """
        Decompõe as despesas em fixas e variáveis por mês.

        Returns
        -------
        pd.DataFrame
            Colunas: year_month, FIXA, VARIÁVEL, pct_fixed, pct_variable
        """
        pivot = (
            self._expenses
            .groupby(["year_month", "expense_type"])["amount"]
            .sum()
            .abs()
            .unstack(fill_value=0)
            .reset_index()
        )

        for col in ("FIXA", "VARIÁVEL"):
            if col not in pivot.columns:
                pivot[col] = 0.0

        pivot["total"] = pivot["FIXA"] + pivot["VARIÁVEL"]
        pivot["pct_fixed"] = (pivot["FIXA"] / pivot["total"] * 100).fillna(0).round(1)
        pivot["pct_variable"] = (pivot["VARIÁVEL"] / pivot["total"] * 100).fillna(0).round(1)
        pivot["year_month"] = pivot["year_month"].astype(str)

        return pivot.sort_values("year_month")

    # ── Monthly Category Heatmap ───────────────────────────────────────────────

    def category_monthly_matrix(self) -> pd.DataFrame:
        """
        Cria uma matriz mês × categoria com valores de gasto.

        Útil para visualização como heatmap no dashboard.

        Returns
        -------
        pd.DataFrame
            Index = year_month (str), colunas = categorias, valores = R$
        """
        pivot = (
            self._expenses
            .groupby(["year_month", "category"])["amount"]
            .sum()
            .abs()
            .unstack(fill_value=0)
        )
        pivot.index = pivot.index.astype(str)
        return pivot

    # ── Anomalias ──────────────────────────────────────────────────────────────

    def anomaly_report(self) -> pd.DataFrame:
        """
        Retorna todas as transações marcadas como anomalias.

        Returns
        -------
        pd.DataFrame
            Subconjunto do DataFrame original com apenas anomalias,
            ordenado por valor absoluto decrescente.
        """
        anomalies = self.df[self.df["is_anomaly"]].copy()
        anomalies["abs_amount"] = anomalies["amount"].abs()
        return (
            anomalies
            .sort_values("abs_amount", ascending=False)
            .drop(columns=["abs_amount"])
            .reset_index(drop=True)
        )

    # ── Weekday Pattern ────────────────────────────────────────────────────────

    def spending_by_weekday(self) -> pd.DataFrame:
        """
        Calcula o gasto médio por dia da semana.

        Útil para identificar padrões de consumo (ex: gastos maiores
        em fins de semana).

        Returns
        -------
        pd.DataFrame
            Colunas: day_of_week, avg_spending, total_spending, n_transactions
        """
        order = ["Monday", "Tuesday", "Wednesday", "Thursday",
                 "Friday", "Saturday", "Sunday"]

        agg = (
            self._expenses
            .groupby("day_of_week")["amount"]
            .agg(total_spending=lambda x: x.abs().sum(),
                 avg_spending=lambda x: x.abs().mean(),
                 n_transactions="count")
            .reset_index()
        )
        agg["day_of_week"] = pd.Categorical(
            agg["day_of_week"], categories=order, ordered=True
        )
        return agg.sort_values("day_of_week").reset_index(drop=True)

    # ── Helpers ────────────────────────────────────────────────────────────────

    @staticmethod
    def _validate(df: pd.DataFrame) -> None:
        required = {"date", "amount", "category", "year_month", "is_anomaly"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(
                f"DataFrame não processado. Colunas ausentes: {missing}. "
                "Execute Processor.run() antes de instanciar FinancialAnalytics."
            )

    @staticmethod
    def _print_kpis(kpis: Dict) -> None:
        """Exibe tabela rica de KPIs no terminal."""
        table = Table(
            title="[bold cyan]▤ KPIs do Período[/bold cyan]",
            header_style="bold magenta",
            show_lines=True,
        )
        table.add_column("Indicador", style="dim", min_width=22)
        table.add_column("Valor", justify="right", min_width=18)

        sr = kpis["savings_rate"]
        sr_color = "green" if sr >= 0.2 else "yellow" if sr >= 0.1 else "red"

        table.add_row("Receita Total", f"R$ {kpis['total_income']:,.2f}")
        table.add_row("Despesas Totais", f"[red]R$ {kpis['total_expenses']:,.2f}[/red]")
        table.add_row(
            "Saldo Líquido",
            f"[{'green' if kpis['net_balance'] >= 0 else 'red'}]"
            f"R$ {kpis['net_balance']:,.2f}[/]"
        )
        table.add_row(
            "Taxa de Poupança",
            f"[{sr_color}]{kpis['savings_rate']:.1%}[/]"
        )
        table.add_row("Burn Rate Mensal", f"R$ {kpis['burn_rate']:,.2f}/mês")
        table.add_row("Período Analisado", f"{kpis['n_months']} meses")
        table.add_row("Total de Transações", str(kpis["n_transactions"]))
        table.add_row(
            "Anomalias Detectadas",
            f"[yellow]{kpis['anomaly_count']}[/yellow]"
        )
        table.add_row("Maior Centro de Custo", f"[bold]{kpis['top_category']}[/bold]")

        console.print(table)


# ─── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    from core.ingestion import IngestionHandler
    from core.processor import Processor

    if len(sys.argv) < 2:
        console.print("[bold yellow]Uso:[/bold yellow] python analytics.py <arquivo> [preset]")
        sys.exit(0)

    handler = IngestionHandler()
    records = handler.load(sys.argv[1], bank_preset=sys.argv[2] if len(sys.argv) > 2 else None)
    df_raw = handler.to_dataframe(records)

    processor = Processor()
    df_proc = processor.run(df_raw)

    analytics = FinancialAnalytics(df_proc)
    kpis = analytics.summary_kpis()

    console.print("\n[bold]Burn Rate Mensal:[/bold]")
    console.print(analytics.burn_rate().to_string(index=False))

    console.print("\n[bold]Top Categorias:[/bold]")
    console.print(analytics.expenses_by_category(top_n=8).to_string(index=False))
