"""
╔══════════════════════════════════════════════════════════════════════════════╗
║         SIFP — Sistema de Inteligência Financeira Pessoal                  ║
║         Module: core/ingestion.py                                           ║
║         Responsibility: Leitura e normalização de extratos financeiros       ║
║         Suporte: OFX (Open Financial Exchange) e CSV customizável           ║
╚══════════════════════════════════════════════════════════════════════════════╝

Descrição
---------
Este módulo implementa o pipeline de ingestão de dados financeiros brutos.
Ele é responsável por:

  1. Ler arquivos no formato OFX/QFX usando a biblioteca `ofxtools`.
  2. Ler arquivos CSV com mapeamento de colunas totalmente configurável,
     suportando diferentes layouts de banco (Itaú, Nubank, Inter, etc.).
  3. Normalizar todas as transações para um Schema canônico unificado
     (``TransactionRecord``), baseado em Pydantic v2 para validação rigorosa.
  4. Emitir logs estruturados e ricos via ``rich``, facilitando rastreamento
     de erros de ingestão sem interromper o pipeline.

Schema Canônico de Saída
------------------------
Cada transação produzida por este módulo segue o seguinte contrato::

    TransactionRecord:
        id          : str   — Hash SHA-1 determinístico da transação
        date        : date  — Data da transação (UTC-normalizada)
        description : str   — Descrição original do lançamento
        amount      : float — Valor (negativo = débito, positivo = crédito)
        currency    : str   — Código ISO 4217 (ex: "BRL")
        source_file : str   — Nome do arquivo de origem
        raw_type    : str   — Tipo original ("DEBIT", "CREDIT", "OFX_RAW", ...)
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
from pydantic import BaseModel, ConfigDict

import pandas as pd
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table

# ─── Configuração de Logging ───────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    datefmt="[%Y-%m-%d %H:%M:%S]",
    handlers=[RichHandler(rich_tracebacks=True, markup=True)],
)

log = logging.getLogger("sifp.ingestion")
console = Console()

# ─── Schema Canônico ───────────────────────────────────────────────────────────


class TransactionRecord(BaseModel):
    """
    Representa uma transação financeira normalizada.

    Este é o contrato de dados entre o módulo de ingestão e todos os módulos
    downstream (processor, analytics, forecasting). A imutabilidade (frozen=True)
    garante integridade durante o pipeline.

    Attributes
    ----------
    id : str
        Identificador único determinístico (SHA-1 de date+description+amount+owner).
    date : date
        Data de efetivação da transação.
    description : str
        Descrição textual original, sem qualquer normalização.
    amount : float
        Valor monetário. Débitos são representados como valores **negativos**.
    currency : str
        Código de moeda ISO 4217. Padrão: "BRL".
    source_file : str
        Caminho ou nome do arquivo de onde a transação foi extraída.
    raw_type : str
        Tipo bruto da transação conforme o arquivo de origem.
    owner : str
        Titular da transação (ex: "Titular 1", "Titular 2").
    """
    model_config = ConfigDict(frozen=True)

    id: str
    date: date
    description: str
    amount: float
    currency: str = "BRL"
    source_file: str
    raw_type: str
    owner: str = "Compartilhado"

    def to_dict(self) -> Dict[str, Any]:
        """Converte o registro para dicionário serializável."""
        return {
            "id": self.id,
            "date": self.date.isoformat(),
            "description": self.description,
            "amount": self.amount,
            "currency": self.currency,
            "source_file": self.source_file,
            "raw_type": self.raw_type,
            "owner": self.owner,
        }


def _generate_id(date_val: date, description: str, amount: float, owner: str = "") -> str:
    """
    Gera um identificador determinístico (SHA-1) para uma transação.

    O hash é baseado na concatenação de data, descrição, valor e titular,
    garantindo que transações idênticas produzam o mesmo ID.
    O owner é incluído para diferenciar lançamentos iguais de pessoas distintas.
    """
    raw = f"{date_val.isoformat()}|{description.strip().upper()}|{amount:.4f}|{owner}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


# ─── Mapeamento CSV ────────────────────────────────────────────────────────────


@dataclass
class CSVMapping:
    """
    Dicionário de mapeamento para arquivos CSV de diferentes bancos.

    Permite que o usuário especifique como as colunas do CSV de origem
    correspondem ao schema canônico. Campos opcionais assumem valores padrão
    quando ausentes no arquivo.

    Attributes
    ----------
    date_col : str
        Nome da coluna de data no CSV.
    description_col : str
        Nome da coluna de descrição/histórico.
    amount_col : str
        Nome da coluna de valor. Se o CSV tiver colunas separadas para
        débito e crédito, use ``debit_col`` e ``credit_col`` em vez disso.
    debit_col : Optional[str]
        Coluna de débito separada (ex: layout Itaú).
    credit_col : Optional[str]
        Coluna de crédito separada (ex: layout Itaú).
    date_format : str
        Formato de data para ``strptime`` (ex: "%d/%m/%Y").
    decimal_sep : str
        Separador decimal (ex: "," para arquivos BR, "." para EN).
    thousands_sep : str
        Separador de milhar (ex: "." para BR, "," para EN).
    currency : str
        Código ISO 4217 da moeda padrão.
    skip_rows : int
        Número de linhas de cabeçalho a pular antes dos dados.
    encoding : str
        Encoding do arquivo (padrão: "utf-8-sig" para arquivos BR).
    type_col : Optional[str]
        Coluna com tipo de transação (opcional).
    """

    date_col: str = "Data"
    description_col: str = "Descrição"
    amount_col: str = "Valor"
    debit_col: Optional[str] = None
    credit_col: Optional[str] = None
    date_format: str = "%d/%m/%Y"
    decimal_sep: str = ","
    thousands_sep: str = "."
    currency: str = "BRL"
    skip_rows: int = 0
    encoding: str = "utf-8-sig"
    type_col: Optional[str] = None


# Mappings pré-configurados para bancos brasileiros comuns
PRESET_MAPPINGS: Dict[str, CSVMapping] = {
    "nubank": CSVMapping(
        date_col="Data",
        description_col="Descrição",
        amount_col="Valor",
        date_format="%d/%m/%Y",
        decimal_sep=".",
        thousands_sep=",",
        currency="BRL",
        encoding="utf-8",
    ),
    "nubank_cartao": CSVMapping(
        date_col="date",
        description_col="title",
        amount_col="amount",
        date_format="%Y-%m-%d",
        decimal_sep=".",
        thousands_sep=",",
        currency="BRL",
        encoding="utf-8",
    ),
    "itau": CSVMapping(
        date_col="Data",
        description_col="Histórico",
        debit_col="Débito",
        credit_col="Crédito",
        date_format="%d/%m/%Y",
        decimal_sep=",",
        thousands_sep=".",
        currency="BRL",
        encoding="latin-1",
        skip_rows=3,
    ),
    "bradesco": CSVMapping(
        date_col="Data",
        description_col="Histórico",
        amount_col="Valor",
        date_format="%d/%m/%Y",
        decimal_sep=",",
        thousands_sep=".",
        currency="BRL",
        encoding="latin-1",
    ),
    "inter": CSVMapping(
        date_col="Data Lançamento",
        description_col="Descrição",
        amount_col="Valor",
        date_format="%d/%m/%Y",
        decimal_sep=",",
        thousands_sep=".",
        currency="BRL",
        encoding="utf-8-sig",
    ),
    "c6bank": CSVMapping(
        date_col="Data",
        description_col="Descrição",
        amount_col="Valor (R$)",
        date_format="%Y-%m-%d",
        decimal_sep=".",
        thousands_sep=",",
        currency="BRL",
        encoding="utf-8",
    ),
}

# ─── Handler Principal ─────────────────────────────────────────────────────────


class IngestionHandler:
    """
    Orquestrador de ingestão de dados financeiros.

    Esta classe é o ponto de entrada único para carregar extratos bancários.
    Suporta múltiplos formatos e retorna uma lista uniforme de
    ``TransactionRecord``, pronta para ser consumida pelo ``Processor``.

    Examples
    --------
    >>> handler = IngestionHandler()
    >>> # OFX nativo
    >>> records = handler.load("extrato.ofx")
    >>> # CSV com preset de banco
    >>> records = handler.load("extrato_nubank.csv", bank_preset="nubank")
    >>> # CSV com mapeamento customizado
    >>> mapping = CSVMapping(date_col="DT", description_col="HIST", amount_col="VL")
    >>> records = handler.load("extrato_custom.csv", csv_mapping=mapping)
    >>> # Converter para DataFrame
    >>> df = handler.to_dataframe(records)
    """

    def __init__(self) -> None:
        self._loaded_files: List[str] = []

    # ── Public API ──────────────────────────────────────────────────────────────

    def load(
        self,
        filepath: str | Path,
        bank_preset: Optional[str] = None,
        csv_mapping: Optional[CSVMapping] = None,
        owner: str = "Compartilhado",
    ) -> List[TransactionRecord]:
        """
        Carrega um arquivo de extrato bancário e retorna transações normalizadas.

        O formato é inferido automaticamente pela extensão do arquivo.
        Suporta: .ofx, .qfx, .csv e .pdf (extratos bancários).

        Parameters
        ----------
        filepath : str | Path
            Caminho para o arquivo de extrato.
        bank_preset : Optional[str]
            Nome de um preset pré-configurado (ex: "nubank", "itau").
        csv_mapping : Optional[CSVMapping]
            Mapeamento customizado de colunas CSV.
        owner : str
            Nome do titular deste extrato (ex: "Titular 1", "Titular 2").

        Returns
        -------
        List[TransactionRecord]
            Lista de transações normalizadas e validadas.
        """
        path = Path(filepath)

        if not path.exists():
            log.error(f"[bold red]Arquivo não encontrado:[/bold red] {path}")
            raise FileNotFoundError(f"Arquivo não encontrado: {path}")

        suffix = path.suffix.lower()
        log.info(
            f"[bold cyan]Iniciando ingestão:[/bold cyan] {path.name} "
            f"({suffix}) — Titular: [bold]{owner}[/bold]"
        )

        if suffix in (".ofx", ".qfx"):
            records = list(self._parse_ofx(path, owner=owner))
        elif suffix == ".csv":
            mapping = self._resolve_csv_mapping(bank_preset, csv_mapping)
            records = list(self._parse_csv(path, mapping, owner=owner))
        elif suffix == ".pdf":
            records = list(self._parse_pdf(path, bank_preset=bank_preset, owner=owner))
        else:
            raise ValueError(
                f"Formato não suportado: '{suffix}'. Use .ofx, .qfx, .csv ou .pdf."
            )

        self._loaded_files.append(str(path))
        self._log_summary(path.name, records)
        return records

    def load_directory(
        self,
        dirpath: str | Path,
        bank_preset: Optional[str] = None,
        csv_mapping: Optional[CSVMapping] = None,
    ) -> List[TransactionRecord]:
        """
        Carrega todos os arquivos de extrato de um diretório.

        Processa recursivamente todos os arquivos com extensões suportadas
        (.ofx, .qfx, .csv) e retorna uma lista consolidada de transações.

        Parameters
        ----------
        dirpath : str | Path
            Diretório a ser varrido.
        bank_preset : Optional[str]
            Preset de banco aplicado a todos os CSVs encontrados.
        csv_mapping : Optional[CSVMapping]
            Mapeamento customizado aplicado a todos os CSVs encontrados.

        Returns
        -------
        List[TransactionRecord]
            Lista consolidada de todas as transações encontradas.
        """
        dirpath = Path(dirpath)
        all_records: List[TransactionRecord] = []
        supported = (".ofx", ".qfx", ".csv")

        files = [f for f in sorted(dirpath.rglob("*")) if f.suffix.lower() in supported]
        log.info(
            f"[bold]Diretório:[/bold] {dirpath} — "
            f"[green]{len(files)}[/green] arquivo(s) encontrado(s)"
        )

        for f in files:
            try:
                records = self.load(f, bank_preset=bank_preset, csv_mapping=csv_mapping)
                all_records.extend(records)
            except Exception as exc:
                log.warning(f"[yellow]Ignorando {f.name}:[/yellow] {exc}")

        log.info(
            f"[bold green]Ingestão concluída:[/bold green] "
            f"{len(all_records)} transações de {len(files)} arquivo(s)"
        )
        return all_records

    @staticmethod
    def to_dataframe(records: List[TransactionRecord]) -> pd.DataFrame:
        """
        Converte uma lista de ``TransactionRecord`` para um ``pd.DataFrame``.

        O DataFrame resultante tem as colunas tipadas corretamente:
        ``date`` como ``datetime64[ns]``, ``amount`` como ``float64``.
        Inclui a coluna ``owner`` para filtragem por titular.
        """
        if not records:
            log.warning("[yellow]Nenhuma transação para converter em DataFrame.[/yellow]")
            return pd.DataFrame(
                columns=["id", "date", "description", "amount",
                         "currency", "source_file", "raw_type", "owner"]
            )

        df = pd.DataFrame([r.to_dict() for r in records])
        df["date"] = pd.to_datetime(df["date"])
        df["amount"] = df["amount"].astype(float)
        df.sort_values("date", inplace=True)
        df.reset_index(drop=True, inplace=True)
        return df

    # ── OFX Parser ──────────────────────────────────────────────────────────────

    def _parse_ofx(self, path: Path, owner: str = "Compartilhado") -> Iterator[TransactionRecord]:
        """
        Lê um arquivo OFX/QFX e emite ``TransactionRecord`` por transação.

        Utiliza a biblioteca ``ofxtools`` para parsing robusto do protocolo
        OFX v1 (SGML) e v2 (XML). O campo ``TRNTYPE`` do OFX é mapeado para
        o campo ``raw_type`` do schema canônico.

        Parameters
        ----------
        path : Path
            Caminho para o arquivo OFX ou QFX.

        Yields
        ------
        TransactionRecord
            Uma transação normalizada por lançamento OFX.
        """
        try:
            from ofxtools.parser import OFXTree
        except ImportError:
            raise ImportError(
                "Biblioteca 'ofxtools' não encontrada. "
                "Execute: pip install ofxtools"
            )

        parser = OFXTree()

        try:
            parser.parse(str(path))
        except Exception as exc:
            log.error(f"[red]Erro ao parsear OFX {path.name}:[/red] {exc}")
            return

        ofx = parser.convert()
        statements = []

        # Suporte a BankStatement e CreditCardStatement
        if hasattr(ofx, "account") and ofx.account is not None:
            statements = [ofx.account]
        elif hasattr(ofx, "statements") and ofx.statements:
            statements = ofx.statements

        count = 0
        for stmt in statements:
            if not hasattr(stmt, "transactions"):
                continue
            for txn in stmt.transactions:
                try:
                    txn_date = (
                        txn.dtposted.date()
                        if hasattr(txn.dtposted, "date")
                        else txn.dtposted
                    )
                    raw_amount = float(txn.trnamt)
                    description = (
                        (txn.memo or txn.name or "").strip()
                        or getattr(txn, "name", "") or "SEM DESCRIÇÃO"
                    )
                    raw_type = str(getattr(txn, "trntype", "OFX_RAW"))

                    record = TransactionRecord(
                        id=_generate_id(txn_date, description, raw_amount, owner),
                        date=txn_date,
                        description=description,
                        amount=raw_amount,
                        currency=getattr(stmt, "curdef", "BRL") or "BRL",
                        source_file=path.name,
                        raw_type=raw_type,
                        owner=owner,
                    )
                    count += 1
                    yield record

                except Exception as exc:
                    log.warning(
                        f"[yellow]Transação OFX ignorada em {path.name}:[/yellow] {exc}"
                    )

        log.debug(f"OFX '{path.name}': {count} transações extraídas")

    # ── CSV Parser ──────────────────────────────────────────────────────────────

    def _parse_csv(
        self, path: Path, mapping: CSVMapping, owner: str = "Compartilhado"
    ) -> Iterator[TransactionRecord]:
        """
        Lê um arquivo CSV e emite ``TransactionRecord`` por linha válida.

        Suporta dois layouts de valor:
          - **Coluna única** (``amount_col``): valor pode ser negativo/positivo.
          - **Colunas separadas** (``debit_col`` + ``credit_col``): layout
            comum em extratos do Itaú, onde débito e crédito são colunas
            distintas com valores sempre positivos.

        O valor é interpretado respeitando o separador decimal e de milhar
        configurados no ``CSVMapping``, suportando formatos BR (1.000,50)
        e EN (1,000.50).

        Parameters
        ----------
        path : Path
            Caminho para o arquivo CSV.
        mapping : CSVMapping
            Configuração de mapeamento de colunas e formatação.

        Yields
        ------
        TransactionRecord
            Uma transação normalizada por linha do CSV.
        """
        try:
            df_raw = pd.read_csv(
                path,
                skiprows=mapping.skip_rows,
                encoding=mapping.encoding,
                dtype=str,
                skip_blank_lines=True,
                on_bad_lines="warn",
            )
        except UnicodeDecodeError:
            log.warning(
                f"[yellow]Encoding falhou para {path.name}. "
                f"Tentando 'latin-1'...[/yellow]"
            )
            df_raw = pd.read_csv(
                path,
                skiprows=mapping.skip_rows,
                encoding="latin-1",
                dtype=str,
                skip_blank_lines=True,
                on_bad_lines="warn",
            )

        df_raw.columns = df_raw.columns.str.strip()

        missing = self._validate_csv_columns(df_raw, mapping)
        if missing:
            raise ValueError(
                f"Colunas não encontradas em '{path.name}': {missing}. "
                f"Colunas disponíveis: {list(df_raw.columns)}"
            )

        count = 0
        for idx, row in df_raw.iterrows():
            try:
                # --- Data ---
                raw_date = str(row[mapping.date_col]).strip()
                if not raw_date or raw_date.lower() in ("nat", "nan", ""):
                    continue
                txn_date = datetime.strptime(raw_date, mapping.date_format).date()

                # --- Descrição ---
                description = str(row[mapping.description_col]).strip()
                if not description or description.lower() == "nan":
                    description = "SEM DESCRIÇÃO"

                # --- Valor ---
                amount = self._parse_amount(row, mapping)
                if amount is None:
                    log.warning(
                        f"[yellow]Linha {idx + 1} ignorada ({path.name}): "
                        f"valor inválido[/yellow]"
                    )
                    continue

                # --- Tipo ---
                raw_type = "DEBIT" if amount < 0 else "CREDIT"
                if mapping.type_col and mapping.type_col in row.index:
                    raw_type = str(row[mapping.type_col]).strip().upper()

                record = TransactionRecord(
                    id=_generate_id(txn_date, description, amount, owner),
                    date=txn_date,
                    description=description,
                    amount=amount,
                    currency=mapping.currency,
                    source_file=path.name,
                    raw_type=raw_type,
                    owner=owner,
                )
                count += 1
                yield record

            except ValueError as exc:
                log.warning(
                    f"[yellow]Linha {idx + 1} ignorada ({path.name}): {exc}[/yellow]"
                )

        log.debug(f"CSV '{path.name}': {count} transações extraídas")

    # ── PDF Parser ──────────────────────────────────────────────────────────────

    def _parse_pdf(
        self, path: Path, bank_preset: Optional[str] = None, owner: str = "Compartilhado"
    ) -> Iterator[TransactionRecord]:
        """
        Extrai transações de extratos bancários em PDF usando pdfplumber.

        Suporta dois layouts:
          - **Nubank PDF**: tabela com colunas Data, Descrição, Valor
          - **Itaú PDF**: tabela com colunas Data, Lançamento, Valor ou
            layout com Débito/Crédito separados

        O parser detecta automaticamente tabelas em todas as páginas e
        tenta inferir o layout se nenhum preset for fornecido.

        Parameters
        ----------
        path : Path
            Caminho para o arquivo PDF.
        bank_preset : Optional[str]
            "nubank" ou "itau" para parsing otimizado.
        owner : str
            Nome do titular.

        Yields
        ------
        TransactionRecord
        """
        try:
            import pdfplumber
        except ImportError:
            raise ImportError(
                "Biblioteca 'pdfplumber' não encontrada. "
                "Execute: pip install pdfplumber"
            )

        log.info(
            f"[cyan]Parsing PDF:[/cyan] {path.name} "
            f"(preset: {bank_preset or 'auto-detect'})"
        )

        total = 0
        full_text = ""
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                full_text += (page.extract_text() or "") + "\n"
        
        if not full_text:
            log.warning(f"Nenhum texto extraído de '{path.name}'")
            return

        # Tentar extrair via parser de texto unificado
        records = list(self._parse_pdf_text(full_text, path.name, bank_preset, owner))
        
        # Se não extraiu via texto, tenta via tabela (fallback)
        if not records:
            with pdfplumber.open(str(path)) as pdf:
                for page in pdf.pages:
                    tables = page.extract_tables()
                    for table in tables:
                        if not table or len(table) < 2: continue
                        header = [str(h).strip().lower() if h else f"col_{i}" for i, h in enumerate(table[0])]
                        for row in table[1:]:
                            record = self._parse_pdf_row(row, header, path.name, bank_preset, owner)
                            if record:
                                records.append(record)

        for record in records:
            total += 1
            yield record
                                
        log.info(f"[green]PDF '{path.name}': {total} transações extraídas[/green]")

    def _parse_pdf_row(
        self,
        row: list,
        header: list,
        filename: str,
        bank_preset: Optional[str],
        owner: str,
    ) -> Optional[TransactionRecord]:
        """Interpreta uma linha de tabela PDF e retorna TransactionRecord."""
        cells = {h: str(row[i]).strip() if i < len(row) and row[i] else ""
                 for i, h in enumerate(header) if h}

        # --- Detectar coluna de data ---
        date_val = None
        for key in ["data", "date", "dt", "data lançamento", "data lanc"]:
            if key in cells and cells[key]:
                date_val = self._try_parse_date(cells[key])
                if date_val:
                    break

        if not date_val:
            # Tentar primeira coluna como data
            if row and row[0]:
                date_val = self._try_parse_date(str(row[0]).strip())
        if not date_val:
            return None

        # --- Detectar descrição ---
        description = ""
        for key in ["descrição", "descricao", "lançamento", "lancamento",
                    "histórico", "historico", "title", "memo"]:
            if key in cells and cells[key]:
                description = cells[key]
                break
        if not description:
            # Segunda coluna como descrição
            if len(row) >= 2 and row[1]:
                description = str(row[1]).strip()
        if not description or description.lower() in ("nan", ""):
            return None

        # --- Detectar valor ---
        amount = None
        # Layout coluna única
        for key in ["valor", "value", "amount", "valor (r$)"]:
            if key in cells and cells[key]:
                amount = self._clean_brl_amount(cells[key])
                if amount is not None:
                    break

        # Layout débito/crédito separados (Itaú)
        if amount is None:
            debit_val = None
            credit_val = None
            for key in ["débito", "debito", "saída", "saida"]:
                if key in cells and cells[key]:
                    debit_val = self._clean_brl_amount(cells[key])
                    break
            for key in ["crédito", "credito", "entrada"]:
                if key in cells and cells[key]:
                    credit_val = self._clean_brl_amount(cells[key])
                    break
            if debit_val is not None and debit_val != 0:
                amount = -abs(debit_val)
            elif credit_val is not None and credit_val != 0:
                amount = abs(credit_val)

        # Última tentativa: última coluna numérica
        if amount is None:
            for cell in reversed(row):
                if cell:
                    amount = self._clean_brl_amount(str(cell).strip())
                    if amount is not None:
                        break

        if amount is None:
            return None

        raw_type = "DEBIT" if amount < 0 else "CREDIT"

        return TransactionRecord(
            id=_generate_id(date_val, description, amount, owner),
            date=date_val,
            description=description,
            amount=amount,
            currency="BRL",
            source_file=filename,
            raw_type=raw_type,
            owner=owner,
        )

    def _parse_pdf_text(
        self,
        text: str,
        filename: str,
        bank_preset: Optional[str],
        owner: str,
    ) -> Iterator[TransactionRecord]:
        """
        Fallback: extrai transações de texto bruto de PDF (sem tabelas).
        Procura padrões específicos de bancos, como o Nubank (Data + entradas/saídas).
        """
        import re

        # Tentar parsing específico do Nubank
        if (bank_preset and "nubank" in bank_preset.lower()) or "nubank" in text.lower():
            yield from self._parse_nubank_pdf_text(text, filename, owner)
            return

        # Tentar parsing específico do Itaú
        if (bank_preset and "itau" in bank_preset.lower()) or "itau" in text.lower():
            yield from self._parse_itau_pdf_text(text, filename, owner)
            return

        # --- Fallback genérico para outros bancos ---
        date_pattern = re.compile(
            r"(\d{2}/\d{2}/\d{4}|\d{2}/\d{2}/\d{2}|\d{4}-\d{2}-\d{2})"
        )
        amount_pattern = re.compile(
            r"(-?\s*[\d.]+,\d{2})\s*$"
        )

        for line in text.split("\n"):
            line = line.strip()
            if not line or len(line) < 15:
                continue

            date_match = date_pattern.match(line)
            if not date_match:
                continue

            amount_match = amount_pattern.search(line)
            if not amount_match:
                continue

            date_val = self._try_parse_date(date_match.group(1))
            if not date_val:
                continue

            amount = self._clean_brl_amount(amount_match.group(1))
            if amount is None:
                continue

            # Descrição = tudo entre data e valor
            desc_start = date_match.end()
            desc_end = amount_match.start()
            description = line[desc_start:desc_end].strip()
            if not description:
                continue

            raw_type = "DEBIT" if amount < 0 else "CREDIT"

            yield TransactionRecord(
                id=_generate_id(date_val, description, amount, owner),
                date=date_val,
                description=description,
                amount=amount,
                currency="BRL",
                source_file=filename,
                raw_type=raw_type,
                owner=owner,
            )

    def _parse_itau_pdf_text(self, text: str, filename: str, owner: str) -> Iterator[TransactionRecord]:
        """Parser dedicado para extratos em PDF do Itaú."""
        import re
        # Pattern: DD/MM/YYYY DESC VALOR (OPCIONAL SALDO)
        # Ex: 30/12/2025 PIX TRANSF GUILHER30/12 850,00
        # O valor pode ter um sinal de menos opcional e separadores de milhar.
        # Removemos o $ do final para ser mais tolerante a espaços ou caracteres invisíveis.
        pattern = re.compile(r"(\d{2}/\d{2}/\d{4})\s+(.*?)\s+(-?\s*[\d.]+,\d{2})")
        
        for line in text.split("\n"):
            line = line.strip()
            m = pattern.search(line)
            if m:
                dt_str, desc, amt_str = m.groups()
                dt = self._try_parse_date(dt_str)
                amt = self._clean_brl_amount(amt_str)
                if dt and amt is not None:
                    yield TransactionRecord(
                        id=_generate_id(dt, desc, amt, owner),
                        date=dt,
                        description=desc,
                        amount=amt,
                        currency="BRL",
                        source_file=filename,
                        raw_type="DEBIT" if amt < 0 else "CREDIT",
                        owner=owner
                    )

    def _parse_nubank_pdf_text(
        self, text: str, filename: str, owner: str
    ) -> Iterator[TransactionRecord]:
        """Parser dedicado para o layout em texto dos PDFs de conta corrente e cartão do Nubank."""
        import re
        from datetime import datetime

        months_map = {
            "JAN": "01", "FEV": "02", "MAR": "03", "ABR": "04",
            "MAI": "05", "JUN": "06", "JUL": "07", "AGO": "08",
            "SET": "09", "OUT": "10", "NOV": "11", "DEZ": "12"
        }
        months_int = {k: int(v) for k, v in months_map.items()}
        
        # Patterns Conta Corrente
        date_re = re.compile(r"^(\d{2}) (" + "|".join(months_map.keys()) + r") (\d{4}) Total de (entradas|saídas)")
        type_re = re.compile(r"^Total de (entradas|saídas)")
        amount_re = re.compile(r"^(.*?)\s+([\d.]*,\d{2})$")

        # Patterns Cartão de Crédito
        # Removido o dia (\d{2}) do início para manter 2 grupos (mês, ano)
        fatura_re = re.compile(r"FATURA .* (" + "|".join(months_map.keys()) + r") (\d{4})")
        
        current_date = None
        current_sign = 1
        
        fatura_year = None
        fatura_month = None

        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
                
            # --- Tenta Casar Padrões de Fatura (Cartão) ---
            m_fat = fatura_re.search(line)
            if m_fat:
                fatura_month_str, year_str = m_fat.groups()
                fatura_month = months_int[fatura_month_str]
                fatura_year = int(year_str)
                # print(f"DEBUG: Found fatura {fatura_month}/{fatura_year}")
                continue
                
            parts = line.split()
            if len(parts) >= 4 and parts[0].isdigit() and parts[1].upper() in months_map:
                # Tenta localizar o valor (pode estar em R$ ou apenas o número no final)
                amt_idx = -1
                for i in range(len(parts)-1, 1, -1):
                    if "," in parts[i] and any(c.isdigit() for c in parts[i]):
                        amt_idx = i
                        break
                
                if amt_idx != -1:
                    d = int(parts[0])
                    m = months_int[parts[1].upper()]
                    
                    y = fatura_year if fatura_year else datetime.now().year
                    if fatura_month and m > fatura_month:
                        y -= 1
                    
                    # O valor está em amt_idx. O sinal/moeda geralmente está em amt_idx-1
                    amt_str = parts[amt_idx]
                    sign_str = parts[amt_idx-1]
                    desc = " ".join(parts[2:amt_idx-1])
                    
                    amt_val = self._clean_brl_amount(amt_str)
                    if amt_val is None:
                        continue
                    
                    # No Nubank PDF, débitos são positivos no texto e créditos/estornos têm sinal de menos
                    is_credit = "-" in sign_str or "−" in sign_str or "estorno" in desc.lower()
                    amount = abs(amt_val) if is_credit else -abs(amt_val)
                        
                    if amount == 0:
                        continue
                        
                    raw_type = "DEBIT" if amount < 0 else "CREDIT"
                    dt = self._try_parse_date(f"{d:02d}/{m:02d}/{y}")
                    if dt:
                        yield TransactionRecord(
                            id=_generate_id(dt, desc, amount, owner),
                            date=dt,
                            description=desc,
                            amount=amount,
                            currency="BRL",
                            source_file=filename,
                            raw_type=raw_type,
                            owner=owner,
                        )
                    continue

            # --- Tenta Casar Padrões de Conta Corrente ---
            m_date = date_re.match(line)
            if m_date:
                d, m, y, tipo = m_date.groups()
                current_date = self._try_parse_date(f"{d}/{months_map[m]}/{y}")
                current_sign = 1 if tipo == "entradas" else -1
                continue
                
            m_type = type_re.match(line)
            if m_type:
                tipo = m_type.group(1)
                current_sign = 1 if tipo == "entradas" else -1
                continue
                
            if current_date:
                m_amt = amount_re.match(line)
                if m_amt:
                    desc, amt_str = m_amt.groups()
                    desc = desc.strip()
                    
                    if "Saldo " in desc or "Rendimento " in desc:
                        continue
                        
                    amt_val = self._clean_brl_amount(amt_str)
                    if amt_val is None:
                        continue
                        
                    amount = abs(amt_val) * current_sign
                    raw_type = "DEBIT" if amount < 0 else "CREDIT"
                    
                    if amount == 0:
                        continue

                    yield TransactionRecord(
                        id=_generate_id(current_date, desc, amount, owner),
                        date=current_date,
                        description=desc,
                        amount=amount,
                        currency="BRL",
                        source_file=filename,
                        raw_type=raw_type,
                        owner=owner,
                    )

    @staticmethod
    def _try_parse_date(text: str) -> Optional[date]:
        """Tenta parsear uma data em múltiplos formatos brasileiros."""
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(text.strip(), fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _clean_brl_amount(text: str) -> Optional[float]:
        """Limpa e converte valor monetário BR (1.234,56) para float."""
        if not text or text.strip().lower() in ("nan", "", "-"):
            return None
        cleaned = (
            text.strip()
            .replace("R$", "")
            .replace(" ", "")
            .replace(".", "")
            .replace(",", ".")
        )
        # Trata sinal negativo com espaço: "- 123,45"
        cleaned = cleaned.replace("- ", "-")
        try:
            return float(cleaned)
        except ValueError:
            return None

    # ── Helpers ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _resolve_csv_mapping(
        bank_preset: Optional[str],
        csv_mapping: Optional[CSVMapping],
    ) -> CSVMapping:
        """Resolve o mapeamento CSV com base em preset ou configuração explícita."""
        if csv_mapping is not None:
            return csv_mapping
        if bank_preset is not None:
            preset_key = bank_preset.lower()
            if preset_key not in PRESET_MAPPINGS:
                available = ", ".join(PRESET_MAPPINGS.keys())
                raise ValueError(
                    f"Preset '{bank_preset}' não encontrado. "
                    f"Disponíveis: {available}"
                )
            log.info(f"[cyan]Usando preset:[/cyan] [bold]{bank_preset}[/bold]")
            return PRESET_MAPPINGS[preset_key]
        log.info("[cyan]Usando mapeamento CSV padrão[/cyan]")
        return CSVMapping()

    @staticmethod
    def _validate_csv_columns(df: pd.DataFrame, mapping: CSVMapping) -> List[str]:
        """Verifica quais colunas obrigatórias estão ausentes no DataFrame."""
        required = [mapping.date_col, mapping.description_col]
        if mapping.debit_col and mapping.credit_col:
            required += [mapping.debit_col, mapping.credit_col]
        else:
            required.append(mapping.amount_col)
        return [c for c in required if c not in df.columns]

    @staticmethod
    def _parse_amount(row: pd.Series, mapping: CSVMapping) -> Optional[float]:
        """
        Interpreta o valor monetário de uma linha CSV.

        Suporta dois layouts:
          1. Colunas separadas de débito/crédito.
          2. Coluna única de valor (positivo/negativo).

        Remove separadores de milhar, substitui decimal e converte para float.
        Débitos são retornados como valores **negativos**.
        """

        def clean(val: str) -> Optional[float]:
            if not val or val.strip().lower() in ("nan", "", "-"):
                return None
            # Remove separador de milhar e normaliza decimal
            cleaned = (
                val.strip()
                .replace(mapping.thousands_sep, "")
                .replace(mapping.decimal_sep, ".")
                .replace("R$", "")
                .replace(" ", "")
            )
            try:
                return float(cleaned)
            except ValueError:
                return None

        # Layout com colunas separadas (débito/crédito)
        if mapping.debit_col and mapping.credit_col:
            debit_val = clean(str(row.get(mapping.debit_col, "")))
            credit_val = clean(str(row.get(mapping.credit_col, "")))
            if debit_val is not None and debit_val != 0:
                return -abs(debit_val)
            if credit_val is not None and credit_val != 0:
                return abs(credit_val)
            return 0.0

        # Layout com coluna única
        raw = str(row.get(mapping.amount_col, ""))
        return clean(raw)

    @staticmethod
    def _log_summary(filename: str, records: List[TransactionRecord]) -> None:
        """Exibe um resumo formatado da ingestão no terminal."""
        if not records:
            log.warning(f"[yellow]Nenhuma transação extraída de '{filename}'[/yellow]")
            return

        debits = [r for r in records if r.amount < 0]
        credits = [r for r in records if r.amount >= 0]
        total_debit = sum(r.amount for r in debits)
        total_credit = sum(r.amount for r in credits)
        date_min = min(r.date for r in records)
        date_max = max(r.date for r in records)

        table = Table(
            title=f"[bold cyan]Resumo — {filename}[/bold cyan]",
            show_header=True,
            header_style="bold magenta",
        )
        table.add_column("Métrica", style="dim")
        table.add_column("Valor", justify="right")

        table.add_row("Total de transações", str(len(records)))
        table.add_row("Débitos", f"{len(debits)} (R$ {total_debit:,.2f})")
        table.add_row("Créditos", f"{len(credits)} (R$ {total_credit:,.2f})")
        table.add_row("Período", f"{date_min} → {date_max}")
        table.add_row("Saldo líquido", f"R$ {total_credit + total_debit:,.2f}")

        console.print(table)


# ─── CLI de Teste Rápido ───────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        console.print(
            "[bold yellow]Uso:[/bold yellow] python ingestion.py <arquivo_ou_diretório> "
            "[bank_preset]"
        )
        console.print(
            "[dim]Presets disponíveis: "
            + ", ".join(PRESET_MAPPINGS.keys())
            + "[/dim]"
        )
        sys.exit(0)

    target = Path(sys.argv[1])
    preset = sys.argv[2] if len(sys.argv) > 2 else None

    handler = IngestionHandler()

    if target.is_dir():
        records = handler.load_directory(target, bank_preset=preset)
    else:
        records = handler.load(target, bank_preset=preset)

    df = handler.to_dataframe(records)
    console.print(df.head(20).to_string())
    console.print(f"\n[green]Total:[/green] {len(df)} transações carregadas.")
