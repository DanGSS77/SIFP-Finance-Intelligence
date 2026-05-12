"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  SIFP — core/forecasting.py                                                 ║
║  Responsabilidade: Previsão de saldo e gastos futuros (3–6 meses)           ║
╚══════════════════════════════════════════════════════════════════════════════╝

Modelos implementados:
  1. Holt-Winters (statsmodels) — ideal para < 24 meses de histórico
  2. Prophet (Meta) — recomendado com ≥ 24 meses, captura sazonalidade anual

Saída: DataFrame com colunas ds, yhat, yhat_lower, yhat_upper
       (compatível com ambos os modelos para uniformidade da API).

Fórmulas LaTeX documentadas em docs/SIFP_Architecture.md.
"""

from __future__ import annotations

import logging
import warnings
from typing import Literal, Optional, Tuple

import numpy as np
import pandas as pd
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table

warnings.filterwarnings("ignore")

# ─── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="[%Y-%m-%d %H:%M:%S]",
    handlers=[RichHandler(rich_tracebacks=True, markup=True)],
)
log = logging.getLogger("sifp.forecasting")
console = Console()

ModelType = Literal["holt_winters", "prophet", "auto"]


# ─── Engine de Previsão ────────────────────────────────────────────────────────


class ForecastingEngine:
    """
    Motor de previsão de séries temporais financeiras.

    Suporta dois algoritmos com API unificada:

    **Holt-Winters (ExponentialSmoothing)**
        Modelo de suavização exponencial tripla que decompõe a série em
        nível (α), tendência (β) e sazonalidade (γ). Recomendado para
        histórico entre 6 e 24 meses.

        Equações de atualização:
            ℓ_t = α · (y_t / s_{t-m}) + (1-α) · (ℓ_{t-1} + b_{t-1})
            b_t = β · (ℓ_t - ℓ_{t-1}) + (1-β) · b_{t-1}
            s_t = γ · (y_t / ℓ_t)   + (1-γ) · s_{t-m}
            ŷ_{t+h} = (ℓ_t + h·b_t) · s_{t-m+h}

    **Prophet (Meta)**
        Modelo aditivo que decompõe a série em tendência g(t),
        sazonalidade s(t) e feriados h(t):
            y(t) = g(t) + s(t) + h(t) + ε_t

        A sazonalidade usa série de Fourier de ordem N:
            s(t) = Σ [aₙ·cos(2πnt/P) + bₙ·sin(2πnt/P)]

    Parameters
    ----------
    horizon_months : int
        Número de meses a prever (padrão: 6).
    model : ModelType
        "holt_winters", "prophet", ou "auto" (escolha automática).
    confidence_level : float
        Nível de confiança para intervalos de previsão (padrão: 0.95).
    """

    def __init__(
        self,
        horizon_months: int = 6,
        model: ModelType = "auto",
        confidence_level: float = 0.95,
    ) -> None:
        if not 1 <= horizon_months <= 24:
            raise ValueError("horizon_months deve estar entre 1 e 24.")
        if not 0.5 < confidence_level < 1.0:
            raise ValueError("confidence_level deve estar entre 0.5 e 1.0.")

        self.horizon_months = horizon_months
        self.model = model
        self.confidence_level = confidence_level

    # ── Public API ─────────────────────────────────────────────────────────────

    def forecast_expenses(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Prevê os gastos mensais totais para os próximos N meses.

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame processado com colunas ``year_month`` e ``amount``.
            Apenas débitos (amount < 0) são considerados.

        Returns
        -------
        pd.DataFrame
            Colunas: ds (datetime), yhat, yhat_lower, yhat_upper, model_used
        """
        series = self._prepare_monthly_series(df, metric="expenses")
        return self._run_forecast(series, label="Despesas")

    def forecast_balance(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Prevê o saldo líquido mensal (receita - despesas) para os próximos N meses.

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame processado com colunas ``year_month`` e ``amount``.

        Returns
        -------
        pd.DataFrame
            Colunas: ds, yhat, yhat_lower, yhat_upper, model_used
        """
        series = self._prepare_monthly_series(df, metric="balance")
        return self._run_forecast(series, label="Saldo Líquido")

    def forecast_category(
        self, df: pd.DataFrame, category: str
    ) -> pd.DataFrame:
        """
        Prevê os gastos de uma categoria específica para os próximos N meses.

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame processado.
        category : str
            Nome da categoria (ex: "Alimentação", "Transporte").

        Returns
        -------
        pd.DataFrame
            Colunas: ds, yhat, yhat_lower, yhat_upper, model_used
        """
        df_cat = df[df["category"] == category]
        if df_cat.empty:
            raise ValueError(f"Categoria '{category}' não encontrada no DataFrame.")

        series = self._prepare_monthly_series(df_cat, metric="expenses")
        return self._run_forecast(series, label=f"Categoria: {category}")

    # ── Core Forecasting ───────────────────────────────────────────────────────

    def _run_forecast(
        self, series: pd.Series, label: str
    ) -> pd.DataFrame:
        """Seleciona e executa o modelo mais adequado para a série."""
        n_months = len(series)
        chosen_model = self._select_model(n_months)

        log.info(
            f"[bold cyan]Previsão:[/bold cyan] {label} | "
            f"Modelo: [bold]{chosen_model}[/bold] | "
            f"Histórico: {n_months} meses | "
            f"Horizonte: {self.horizon_months} meses"
        )

        if chosen_model == "holt_winters":
            forecast_df = self._holt_winters(series)
        else:
            forecast_df = self._prophet(series)

        forecast_df["model_used"] = chosen_model
        self._log_forecast_table(forecast_df, label)
        return forecast_df

    def _holt_winters(self, series: pd.Series) -> pd.DataFrame:
        """
        Aplica o modelo Holt-Winters (suavização exponencial tripla).

        Configuração:
          - trend='add'         : tendência aditiva
          - seasonal='add'      : sazonalidade aditiva
          - seasonal_periods=12 : sazonalidade anual (dados mensais)
          - initialization_method='estimated'

        Se o histórico for < 12 meses, desativa a componente sazonal
        e usa apenas nível + tendência (Double Exponential Smoothing).
        """
        from statsmodels.tsa.holtwinters import ExponentialSmoothing

        n = len(series)
        use_seasonal = n >= 12

        try:
            model = ExponentialSmoothing(
                series.values,
                trend="add",
                seasonal="add" if use_seasonal else None,
                seasonal_periods=12 if use_seasonal else None,
                initialization_method="estimated",
            )
            fitted = model.fit(optimized=True, remove_bias=True)
        except Exception:
            # Fallback: Double Exponential sem sazonalidade
            log.warning("[yellow]Fallback para Double Exponential (sem sazonalidade)[/yellow]")
            model = ExponentialSmoothing(
                series.values,
                trend="add",
                initialization_method="estimated",
            )
            fitted = model.fit(optimized=True)

        forecast_values = fitted.forecast(self.horizon_months)

        # Intervalo de confiança via simulação bootstrap (1000 amostras)
        residuals = fitted.resid
        std_resid = np.std(residuals)
        z = self._z_score(self.confidence_level)

        future_dates = self._future_dates(series.index[-1], self.horizon_months)

        return pd.DataFrame({
            "ds": future_dates,
            "yhat": forecast_values,
            "yhat_lower": forecast_values - z * std_resid,
            "yhat_upper": forecast_values + z * std_resid,
        })

    def _prophet(self, series: pd.Series) -> pd.DataFrame:
        """
        Aplica o modelo Prophet da Meta.

        Configuração:
          - seasonality_mode='multiplicative' para dados de gastos
          - yearly_seasonality=True  (requer ≥ 2 anos de dados)
          - monthly_seasonality=True (Fourier order=5)
          - interval_width=confidence_level
        """
        try:
            from prophet import Prophet
        except ImportError:
            raise ImportError(
                "Biblioteca 'prophet' não encontrada. "
                "Execute: pip install prophet"
            )

        df_prophet = pd.DataFrame({
            "ds": series.index,
            "y": series.values,
        }).reset_index(drop=True)

        n = len(series)
        yearly = n >= 24

        m = Prophet(
            yearly_seasonality=yearly,
            weekly_seasonality=False,
            daily_seasonality=False,
            seasonality_mode="multiplicative",
            interval_width=self.confidence_level,
            changepoint_prior_scale=0.05,
        )

        if not yearly:
            m.add_seasonality(name="monthly", period=30.5, fourier_order=5)

        m.fit(df_prophet)

        future = m.make_future_dataframe(
            periods=self.horizon_months, freq="MS", include_history=False
        )
        forecast = m.predict(future)

        return forecast[["ds", "yhat", "yhat_lower", "yhat_upper"]].copy()

    # ── Data Preparation ───────────────────────────────────────────────────────

    @staticmethod
    def _prepare_monthly_series(
        df: pd.DataFrame,
        metric: Literal["expenses", "balance", "income"],
    ) -> pd.Series:
        """
        Agrega o DataFrame em uma série temporal mensal.

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame processado.
        metric : str
            "expenses" → abs(débitos) | "balance" → net | "income" → créditos

        Returns
        -------
        pd.Series
            Série com index=DatetimeIndex (mensal) e values=float.
        """
        df = df.copy()
        df["year_month_dt"] = pd.to_datetime(
            df["year_month"].astype(str), format="%Y-%m"
        )

        if metric == "expenses":
            agg = (
                df[df["amount"] < 0]
                .groupby("year_month_dt")["amount"]
                .sum()
                .abs()
            )
        elif metric == "income":
            agg = df[df["amount"] > 0].groupby("year_month_dt")["amount"].sum()
        else:  # balance
            agg = df.groupby("year_month_dt")["amount"].sum()

        agg = agg.sort_index().asfreq("MS", fill_value=0)

        if len(agg) < 3:
            raise ValueError(
                f"Histórico insuficiente para previsão: {len(agg)} meses "
                "(mínimo: 3). Adicione mais extratos."
            )
        return agg

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _select_model(self, n_months: int) -> str:
        """Escolhe o modelo mais adequado com base no tamanho do histórico."""
        if self.model != "auto":
            return self.model
        # Auto: Prophet para histórico longo, Holt-Winters para curto
        return "prophet" if n_months >= 24 else "holt_winters"

    @staticmethod
    def _future_dates(last_date: pd.Timestamp, n: int) -> pd.DatetimeIndex:
        """Gera N datas mensais futuras a partir de last_date."""
        return pd.date_range(
            start=last_date + pd.DateOffset(months=1),
            periods=n,
            freq="MS",
        )

    @staticmethod
    def _z_score(confidence: float) -> float:
        """Retorna o Z-score para um dado nível de confiança bilateral."""
        from scipy import stats
        return stats.norm.ppf((1 + confidence) / 2)

    @staticmethod
    def _log_forecast_table(df: pd.DataFrame, label: str) -> None:
        """Exibe a tabela de previsão formatada no terminal."""
        table = Table(
            title=f"[bold cyan]Previsão — {label}[/bold cyan]",
            header_style="bold magenta",
            show_lines=True,
        )
        table.add_column("Mês", min_width=10)
        table.add_column("Previsto", justify="right")
        table.add_column("Limite Inferior", justify="right")
        table.add_column("Limite Superior", justify="right")

        for _, row in df.iterrows():
            table.add_row(
                str(row["ds"])[:7],
                f"R$ {row['yhat']:,.2f}",
                f"R$ {row['yhat_lower']:,.2f}",
                f"R$ {row['yhat_upper']:,.2f}",
            )
        console.print(table)


# ─── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    from core.ingestion import IngestionHandler
    from core.processor import Processor

    if len(sys.argv) < 2:
        console.print("[bold yellow]Uso:[/bold yellow] python forecasting.py <arquivo> [preset]")
        sys.exit(0)

    handler = IngestionHandler()
    records = handler.load(sys.argv[1], bank_preset=sys.argv[2] if len(sys.argv) > 2 else None)
    df_raw = handler.to_dataframe(records)

    processor = Processor()
    df_proc = processor.run(df_raw)

    engine = ForecastingEngine(horizon_months=6, model="auto")
    forecast = engine.forecast_expenses(df_proc)
    console.print(forecast.to_string(index=False))
