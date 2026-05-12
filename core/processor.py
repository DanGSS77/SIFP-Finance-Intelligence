"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  SIFP — core/processor.py                                                   ║
║  Responsabilidade: Limpeza, normalização e categorização de transações      ║
╚══════════════════════════════════════════════════════════════════════════════╝

Pipeline de dois estágios:
  1. Regex determinístico — regras por estabelecimento/padrão textual
  2. Classificador ML (Random Forest + TF-IDF) — transações não mapeadas

Saída: DataFrame enriquecido com colunas `category`, `expense_type`,
       `description_clean` e `is_anomaly`.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
import yaml
from rich.console import Console
from rich.logging import RichHandler
from rich.progress import track
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

# ─── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="[%Y-%m-%d %H:%M:%S]",
    handlers=[RichHandler(rich_tracebacks=True, markup=True)],
)
log = logging.getLogger("sifp.processor")
console = Console()

# ─── Regras de Categorização por Regex ────────────────────────────────────────

def load_rules() -> Tuple[List[Tuple[str, str]], set]:
    config_path = Path("config/rules.yaml")
    if not config_path.exists():
        log.warning(f"[yellow]Arquivo de regras não encontrado em {config_path}. Usando regras vazias.[/yellow]")
        return [], set()
    
    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
        
    regex_rules = [(r["pattern"], r["category"]) for r in data.get("regex_rules", [])]
    fixed_categories = set(data.get("fixed_expense_categories", []))
    
    return regex_rules, fixed_categories

REGEX_RULES, FIXED_EXPENSE_CATEGORIES = load_rules()

# ─── Normalização de Texto ─────────────────────────────────────────────────────


def normalize_text(text: str) -> str:
    """
    Normaliza uma descrição de transação para uso em Regex e ML.

    Operações aplicadas:
      1. Converte para minúsculas
      2. Remove acentos (NFD → ASCII)
      3. Remove caracteres especiais (mantém alfanuméricos e espaços)
      4. Colapsa múltiplos espaços

    Parameters
    ----------
    text : str
        Texto bruto da descrição da transação.

    Returns
    -------
    str
        Texto normalizado e limpo.
    """
    text = text.lower().strip()
    # Remove acentos
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    # Remove caracteres especiais
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    # Colapsa espaços múltiplos
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ─── Motor de Categorização ────────────────────────────────────────────────────


class CategorizationEngine:
    """
    Motor de categorização em dois estágios: Regex → ML.

    O Estágio 1 (Regex) é determinístico e de custo zero — cobre ~80% dos casos
    em extratos brasileiros. O Estágio 2 (Random Forest) é invocado apenas para
    transações não mapeadas, usando TF-IDF sobre a descrição normalizada.

    A confiança mínima do ML pode ser configurada via `confidence_threshold`.
    Transações abaixo do limiar vão para a categoria "Outros" e são marcadas
    para revisão manual.

    Parameters
    ----------
    model_path : Path | str
        Caminho para salvar/carregar o modelo treinado (.joblib).
    confidence_threshold : float
        Limiar mínimo de confiança do classificador ML (padrão: 0.65).

    Examples
    --------
    >>> engine = CategorizationEngine(model_path="models/classifier.joblib")
    >>> df = engine.categorize(df_transactions)
    >>> engine.train(df_labeled)  # treina com dados rotulados
    """

    def __init__(
        self,
        model_path: str | Path = "models/classifier.joblib",
        confidence_threshold: float = 0.65,
    ) -> None:
        self.model_path = Path(model_path)
        self.confidence_threshold = confidence_threshold
        self._pipeline: Optional[Pipeline] = None
        self._load_model()

    # ── Public API ─────────────────────────────────────────────────────────────

    def categorize(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Categoriza todas as transações de um DataFrame (Vetorizado).

        Adiciona as seguintes colunas ao DataFrame:
          - ``description_clean``: texto normalizado da descrição
          - ``category``: categoria final atribuída
          - ``category_source``: origem da categorização ("regex" ou "ml")
          - ``ml_confidence``: confiança do ML (NaN se via regex)
          - ``expense_type``: "FIXA" ou "VARIÁVEL"
          - ``needs_review``: True se ML < limiar de confiança

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame com coluna ``description`` e ``amount``.

        Returns
        -------
        pd.DataFrame
            DataFrame enriquecido com colunas de categorização.
        """
        df = df.copy()
        df["description_clean"] = df["description"].apply(normalize_text)

        # Estágio 1: Regex (Vetorizado)
        conditions = [
            df["description_clean"].str.contains(pattern, regex=True, case=False)
            for pattern, _ in REGEX_RULES
        ]
        choices = [category for _, category in REGEX_RULES]

        df["category"] = np.select(conditions, choices, default="Outros")
        df["category_source"] = np.where(df["category"] != "Outros", "regex", "manual")
        df["ml_confidence"] = np.where(df["category"] != "Outros", 1.0, 0.0)

        # Estágio 2: ML
        outros_mask = df["category"] == "Outros"
        if outros_mask.any() and self._pipeline is not None:
            text_to_predict = df.loc[outros_mask, "description_clean"]
            probas = self._pipeline.predict_proba(text_to_predict)
            max_probas = probas.max(axis=1)
            pred_classes = self._pipeline.classes_[probas.argmax(axis=1)]

            valid_ml_mask = max_probas >= self.confidence_threshold
            final_cats = np.where(valid_ml_mask, pred_classes, "Outros")

            df.loc[outros_mask, "category"] = final_cats
            df.loc[outros_mask, "category_source"] = "ml"
            df.loc[outros_mask, "ml_confidence"] = max_probas

        df["expense_type"] = df["category"].apply(
            lambda c: "FIXA" if c in FIXED_EXPENSE_CATEGORIES else "VARIÁVEL"
        )
        df["needs_review"] = (df["category_source"] == "ml") & (
            df["ml_confidence"] < self.confidence_threshold
        )

        regex_count = (df["category_source"] == "regex").sum()
        ml_count = (df["category_source"] == "ml").sum()
        review_count = df["needs_review"].sum()

        log.info(
            f"[bold green]Categorização concluída:[/bold green] "
            f"{regex_count} via Regex | {ml_count} via ML | "
            f"[yellow]{review_count} para revisão[/yellow]"
        )
        return df

    def train(
        self,
        df_labeled: pd.DataFrame,
        description_col: str = "description",
        category_col: str = "category",
        test_size: float = 0.2,
    ) -> Dict:
        """
        Treina o classificador Random Forest com dados rotulados.

        O pipeline consiste em:
          1. TF-IDF Vectorizer (unigrams + bigrams, max 5000 features)
          2. Random Forest (200 estimadores, class_weight='balanced')

        O modelo é persistido automaticamente em ``model_path``.

        Parameters
        ----------
        df_labeled : pd.DataFrame
            DataFrame com colunas de descrição e categoria rotulada.
        description_col : str
            Nome da coluna de descrição.
        category_col : str
            Nome da coluna de categoria (label).
        test_size : float
            Proporção do conjunto de teste (padrão: 0.2).

        Returns
        -------
        Dict
            Dicionário com métricas de avaliação (accuracy, report).
        """
        log.info("[bold cyan]Iniciando treinamento do classificador...[/bold cyan]")

        df = df_labeled.dropna(subset=[description_col, category_col]).copy()
        df["text"] = df[description_col].apply(normalize_text)

        X = df["text"].values
        y = df[category_col].values

        if len(X) < 20:
            raise ValueError(
                f"Dados insuficientes para treino: {len(X)} amostras "
                f"(mínimo: 20). Rotule mais transações primeiro."
            )

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=42, stratify=y
        )

        pipeline = Pipeline([
            ("tfidf", TfidfVectorizer(
                ngram_range=(1, 2),
                max_features=5000,
                sublinear_tf=True,
                analyzer="word",
            )),
            ("clf", RandomForestClassifier(
                n_estimators=200,
                class_weight="balanced",
                random_state=42,
                n_jobs=-1,
            )),
        ])

        pipeline.fit(X_train, y_train)
        y_pred = pipeline.predict(X_test)

        accuracy = (y_pred == y_test).mean()
        report = classification_report(y_test, y_pred, output_dict=True)

        log.info(f"[green]Acurácia:[/green] {accuracy:.1%} no conjunto de teste")

        self._pipeline = pipeline
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(pipeline, self.model_path)
        log.info(f"[cyan]Modelo salvo em:[/cyan] {self.model_path}")

        return {"accuracy": accuracy, "report": report, "n_train": len(X_train)}

    def label_transaction(
        self, df: pd.DataFrame, idx: int, category: str
    ) -> pd.DataFrame:
        """
        Atualiza a categoria de uma transação específica (revisão manual).

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame de transações.
        idx : int
            Índice da linha a corrigir.
        category : str
            Categoria correta a atribuir.

        Returns
        -------
        pd.DataFrame
            DataFrame com a transação atualizada.
        """
        df = df.copy()
        df.at[idx, "category"] = category
        df.at[idx, "category_source"] = "manual"
        df.at[idx, "needs_review"] = False
        df.at[idx, "ml_confidence"] = 1.0
        return df

    # ── Private Methods ────────────────────────────────────────────────────────

    @staticmethod
    def _match_regex(text: str) -> Optional[str]:
        """Testa todas as regras Regex e retorna a primeira categoria correspondente."""
        for pattern, category in REGEX_RULES:
            if re.search(pattern, text):
                return category
        return None

    def _predict_ml(self, text: str) -> Tuple[str, float]:
        """
        Usa o pipeline ML para prever categoria e confiança.

        Returns
        -------
        Tuple[str, float]
            (categoria_prevista, probabilidade_máxima)
        """
        proba = self._pipeline.predict_proba([text])[0]
        max_proba = float(proba.max())
        category = self._pipeline.classes_[proba.argmax()]

        if max_proba < self.confidence_threshold:
            return "Outros", max_proba
        return category, max_proba

    def _load_model(self) -> None:
        """Carrega o modelo persistido, se existir."""
        if self.model_path.exists():
            try:
                self._pipeline = joblib.load(self.model_path)
                log.info(f"[cyan]Modelo carregado:[/cyan] {self.model_path}")
            except Exception as exc:
                log.warning(f"[yellow]Falha ao carregar modelo: {exc}[/yellow]")
                self._pipeline = None
        else:
            log.info(
                "[dim]Nenhum modelo ML encontrado. "
                "Apenas Regex será usado até o treino inicial.[/dim]"
            )


# ─── Processador Principal ─────────────────────────────────────────────────────


class Processor:
    """
    Orquestrador do pipeline de processamento pós-ingestão.

    Recebe um DataFrame bruto de ``IngestionHandler.to_dataframe()`` e retorna
    um DataFrame enriquecido e pronto para análise, com:
      - Limpeza e normalização de texto
      - Categorização (Regex + ML)
      - Classificação de despesa fixa vs. variável
      - Detecção de anomalias por categoria (método IQR)
      - Remoção de duplicatas por ID

    Parameters
    ----------
    model_path : str | Path
        Caminho do modelo ML de categorização.
    confidence_threshold : float
        Limiar mínimo de confiança para o classificador ML.

    Examples
    --------
    >>> processor = Processor()
    >>> df_processed = processor.run(df_raw)
    """

    def __init__(
        self,
        model_path: str | Path = "models/classifier.joblib",
        confidence_threshold: float = 0.65,
    ) -> None:
        self.engine = CategorizationEngine(
            model_path=model_path,
            confidence_threshold=confidence_threshold,
        )

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Executa o pipeline completo de processamento.

        Etapas:
          1. Validação de schema
          2. Deduplicação por ID
          3. Normalização de datas e valores
          4. Categorização (Regex + ML)
          5. Detecção de anomalias por categoria

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame de saída do ``IngestionHandler.to_dataframe()``.

        Returns
        -------
        pd.DataFrame
            DataFrame processado, enriquecido e pronto para análise.
        """
        log.info(f"[bold]Iniciando processamento:[/bold] {len(df)} transações")

        df = self._validate_schema(df)
        df = self._deduplicate(df)
        df = self._normalize_dates(df)
        df = self.engine.categorize(df)
        df = self._detect_anomalies(df)

        log.info(
            f"[bold green]Processamento concluído:[/bold green] "
            f"{len(df)} transações | "
            f"{df['is_anomaly'].sum()} anomalias detectadas"
        )
        return df

    def train_classifier(self, df_labeled: pd.DataFrame) -> Dict:
        """Delega o treino para o CategorizationEngine."""
        return self.engine.train(df_labeled)

    # ── Pipeline Steps ─────────────────────────────────────────────────────────

    @staticmethod
    def _validate_schema(df: pd.DataFrame) -> pd.DataFrame:
        """Verifica presença das colunas mínimas necessárias."""
        required = {"id", "date", "description", "amount"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Colunas ausentes no DataFrame: {missing}")
        return df

    @staticmethod
    def _deduplicate(df: pd.DataFrame) -> pd.DataFrame:
        """Remove transações duplicadas pelo campo 'id' (SHA-1)."""
        before = len(df)
        df = df.drop_duplicates(subset="id").reset_index(drop=True)
        removed = before - len(df)
        if removed:
            log.info(f"[yellow]Deduplicação:[/yellow] {removed} duplicata(s) removida(s)")
        return df

    @staticmethod
    def _normalize_dates(df: pd.DataFrame) -> pd.DataFrame:
        """Garante tipagem correta de datas e adiciona colunas auxiliares."""
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df["year_month"] = df["date"].dt.to_period("M")
        df["year"] = df["date"].dt.year
        df["month"] = df["date"].dt.month
        df["day_of_week"] = df["date"].dt.day_name()
        df["week"] = df["date"].dt.isocalendar().week.astype(int)
        return df

    @staticmethod
    def _detect_anomalies(df: pd.DataFrame) -> pd.DataFrame:
        """
        Detecta gastos atípicos usando o método IQR por categoria.

        Uma transação é marcada como anomalia se seu valor absoluto
        estiver fora do intervalo [Q1 - 1.5·IQR, Q3 + 1.5·IQR]
        dentro de sua própria categoria.

        Apenas débitos (amount < 0) são avaliados.

        Adds column ``is_anomaly`` (bool).
        """
        df = df.copy()
        df["is_anomaly"] = False

        debits = df[df["amount"] < 0].copy()
        debits["abs_amount"] = debits["amount"].abs()

        for category, group in debits.groupby("category"):
            # Ignoramos transferências na detecção de anomalias (pagamentos de fatura, etc.)
            if len(group) < 4 or category == "Transferência":
                continue
            q1 = group["abs_amount"].quantile(0.25)
            q3 = group["abs_amount"].quantile(0.75)
            iqr = q3 - q1
            upper = q3 + 1.5 * iqr

            anomaly_idx = group[group["abs_amount"] > upper].index
            if len(anomaly_idx):
                df.loc[anomaly_idx, "is_anomaly"] = True
                log.info(
                    f"[yellow]Anomalia:[/yellow] {len(anomaly_idx)} transação(ões) "
                    f"atípica(s) em '[bold]{category}[/bold]' "
                    f"(limite: R$ {upper:,.2f})"
                )

        return df


# ─── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    from core.ingestion import IngestionHandler

    if len(sys.argv) < 2:
        console.print("[bold yellow]Uso:[/bold yellow] python processor.py <arquivo> [preset]")
        sys.exit(0)

    handler = IngestionHandler()
    records = handler.load(sys.argv[1], bank_preset=sys.argv[2] if len(sys.argv) > 2 else None)
    df_raw = handler.to_dataframe(records)

    processor = Processor()
    df_out = processor.run(df_raw)

    console.print(df_out[["date", "description_clean", "amount", "category",
                            "expense_type", "is_anomaly"]].to_string())
