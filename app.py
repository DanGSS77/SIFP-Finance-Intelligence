"""
SIFP — Dashboard Streamlit (Tema Dark Premium)
Execução: streamlit run app.py
"""
from __future__ import annotations
import tempfile
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.ui import fmt_brl, fmt_pct, kpi_html, summary_card, progress_html, PLOTLY_LAYOUT, COLORS
import views.resumos
import views.lancamentos
import views.cartoes
import views.categorias
import views.receitas
import views.despesas
import views.relatorios

from core.analytics import FinancialAnalytics
from core.database import TransactionDB
from core.forecasting import ForecastingEngine
from core.ingestion import IngestionHandler, PRESET_MAPPINGS
from core.processor import Processor

st.set_page_config(page_title="SIFP — Midnight Executive", page_icon="♢", layout="wide", initial_sidebar_state="expanded")

# ─── Config & Init ───────────────────────────────────────────────────────────
db = TransactionDB()

# ─── Load Theme CSS ──────────────────────────────────────────────────────────
css_path = Path(__file__).parent / "assets" / "theme.css"
if css_path.exists():
    st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)

# ─── Plotly Template ─────────────────────────────────────────────────────────
PLOTLY_LAYOUT = dict(
    template="plotly_dark",
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Inter, -apple-system, sans-serif", color="#8b8ba0", size=10),
    margin=dict(l=8, r=8, t=8, b=8),
    legend=dict(font=dict(size=9, color="#8b8ba0")),
    xaxis=dict(gridcolor="rgba(255,255,255,0.02)", zerolinecolor="rgba(255,255,255,0.02)"),
    yaxis=dict(gridcolor="rgba(255,255,255,0.02)", zerolinecolor="rgba(255,255,255,0.02)"),
)
COLORS = ["#4a9d6e","#b8705e","#7d73a8","#b89a52","#5d8ab4","#a06d96","#5ea8a0","#9c8a60"]

# ─── Session ─────────────────────────────────────────────────────────────────
@st.cache_data(ttl=3600)
def load_and_process_data():
    df = db.get_all_transactions_denormalized()
    if df is not None:
        # Garante que todas as colunas auxiliares de tempo existam (year_month, day_of_week, etc.)
        from core.processor import Processor
        df = Processor._normalize_dates(df)
        return df
    return None

if "app_initialized" not in st.session_state:
    st.session_state.df_processed = load_and_process_data()
    st.session_state.analytics = FinancialAnalytics(st.session_state.df_processed) if st.session_state.df_processed is not None else None
    st.session_state.hide_values = False
    st.session_state.app_initialized = True

# UI Helpers movidos para components/ui.py

# ─── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("""<div class="sidebar-menu-title">
        <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="1.5">
            <line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/>
        </svg>MENU</div>""", unsafe_allow_html=True)

    page = st.radio("nav", [
        "Resumos", "Lançamentos", "Cartões", "Investimentos", "Categorias",
        "Receitas", "Despesas", "Relatórios"
    ], label_visibility="collapsed")

    st.markdown("---")
    st.markdown('<div class="shortcuts-label">Operações</div>', unsafe_allow_html=True)
    st.markdown("""<div class="shortcut-mint">
        <svg viewBox="0 0 24 24"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>
        Registrar Lançamento</div>""", unsafe_allow_html=True)
    st.markdown("""<div class="shortcut-coral">
        <svg viewBox="0 0 24 24"><path d="M23 4v6h-6"/><path d="M1 20v-6h6"/><path d="M3.51 9a9 9 0 0114.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0020.49 15"/></svg>
        Revisar Classificação</div>""", unsafe_allow_html=True)

    st.markdown("---")
    st.session_state.hide_values = st.toggle("Ocultar Valores Sensíveis", value=st.session_state.get("hide_values", False))

    with st.expander("Importar Dados", expanded=False):
        owner = st.selectbox("Titular", ["Titular 1", "Titular 2", "Compartilhado"], index=0)
        uploaded_files = st.file_uploader(
            "Arquivos", type=["csv", "ofx", "qfx", "pdf"],
            accept_multiple_files=True,
            help="Suporta OFX, QFX, CSV e PDF (Nubank/Itaú)"
        )
        bank_preset = st.selectbox("Banco", ["(Auto)"] + list(PRESET_MAPPINGS.keys()))
        process_btn = st.button("Executar Importação", use_container_width=True, type="primary")

    with st.expander("Parâmetros de Análise", expanded=False):
        horizon = st.slider("Horizonte previsão (meses)", 1, 12, 6)
        forecast_model = st.radio("Modelo", ["auto","holt_winters","prophet"], index=0)
        confidence_th = st.slider("Confiança mín.", 0.4, 0.95, 0.65, 0.05)

    st.markdown("---")
    db_count = 0
    db_df = db.get_all_transactions_denormalized()
    if db_df is not None:
        db_count = len(db_df)
    st.markdown(f'<div class="db-status">Status: <span class="count">{db_count}</span> registros</div>', unsafe_allow_html=True)
    clear_btn = st.button("Limpar Dados", use_container_width=True)
    st.markdown("---")
    st.caption("SIFP v4.0 · Inteligência Financeira")

# ─── Clear Data ──────────────────────────────────────────────────────────────
if clear_btn:
    db.clear_database()
    st.session_state.df_processed = None
    st.session_state.analytics = None
    st.rerun()

# ─── Processing ──────────────────────────────────────────────────────────────
if process_btn and uploaded_files:
    all_records = []
    handler = IngestionHandler()
    preset = None if bank_preset.startswith("(") else bank_preset

    for uploaded in uploaded_files:
        with st.spinner(f"Processando {uploaded.name}..."):
            suffix = Path(uploaded.name).suffix.lower()
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(uploaded.read()); tmp_path = Path(tmp.name)
            try:
                records = handler.load(tmp_path, bank_preset=preset, owner=owner)
                all_records.extend(records)
                st.toast(f"✅ {uploaded.name}: {len(records)} transações", icon="📄")
            except Exception as e:
                st.error(f"❌ {uploaded.name}: {e}")
            finally:
                tmp_path.unlink(missing_ok=True)

    if all_records:
        df_new_raw = handler.to_dataframe(all_records)

        # Roda o processador ANTES de salvar, para gravar as tags, categorias e anomalias
        processor = Processor(confidence_threshold=confidence_th)
        df_new_processed = processor.run(df_new_raw)

        # Salvar no banco de dados normalizado e obter contagem
        inserted = db.insert_processed_transactions(df_new_processed)
        
        # Recuperar todas as transações processadas do banco
        df_proc = db.get_all_transactions_denormalized()
        st.session_state.df_processed = df_proc
        st.session_state.analytics = FinancialAnalytics(df_proc)
        
        if inserted > 0:
            st.success(f"✓ {inserted} novas transações adicionadas ao banco de dados!")
        else:
            st.info("◦ Nenhuma transação nova. Todas já existiam no banco.")
            
        st.rerun()

# ─── Header ──────────────────────────────────────────────────────────────────
st.markdown("""<div class="dash-header">
<div class="dash-logo"><svg viewBox="0 0 64 64">
    <polygon points="32,4 58,20 58,24 6,24 6,20" stroke="#8b8ba0" fill="none" stroke-width="1.5"/>
    <line x1="14" y1="24" x2="14" y2="48" stroke="#8b8ba0" stroke-width="1.5"/>
    <line x1="26" y1="24" x2="26" y2="48" stroke="#8b8ba0" stroke-width="1.5"/>
    <line x1="38" y1="24" x2="38" y2="48" stroke="#8b8ba0" stroke-width="1.5"/>
    <line x1="50" y1="24" x2="50" y2="48" stroke="#8b8ba0" stroke-width="1.5"/>
    <rect x="6" y="48" width="52" height="4" rx="1" stroke="#8b8ba0" fill="none" stroke-width="1.5"/>
    <rect x="4" y="52" width="56" height="4" rx="1" stroke="#8b8ba0" fill="none" stroke-width="1.5"/>
</svg></div>
<div><div class="dash-title">Financial Intelligence<span class="dash-version">v4.0</span></div>
<div class="dash-subtitle">Corporate Strategy Dashboard</div></div>
<div class="header-actions">
    <div class="notif-bell"><svg viewBox="0 0 24 24"><path d="M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 01-3.46 0"/></svg><div class="notif-dot"></div></div>
    <div class="user-avatar">JD</div>
</div></div>""", unsafe_allow_html=True)



if st.session_state.analytics is None:
    st.markdown("""<div class="empty-state">
    <div class="empty-state-title">Aguardando Importação</div>
    <div class="empty-state-sub">Utilize o painel lateral para carregar seus extratos bancários (OFX, PDF, CSV)</div>
    </div>""", unsafe_allow_html=True)
    st.stop()

analytics = st.session_state.analytics
df = st.session_state.df_processed
kpis = analytics.summary_kpis()

# ─── Filters: Period + Owner ─────────────────────────────────────────────────
filt1, filt2 = st.columns([3, 1])
with filt1:
    all_months = sorted(df["year_month"].astype(str).unique())
    sel = st.multiselect("Filtrar período:", all_months, default=all_months)
with filt2:
    all_owners = sorted(df["owner"].unique())
    sel_owners = st.multiselect("Titular:", all_owners, default=all_owners)

df_f = df.copy()
if sel:
    df_f = df_f[df_f["year_month"].astype(str).isin(sel)]
if sel_owners:
    df_f = df_f[df_f["owner"].isin(sel_owners)]

@st.cache_data(show_spinner=False)
def get_analytics(df_filtered):
    an = FinancialAnalytics(df_filtered)
    k = an.summary_kpis()
    return an, k

if len(df_f) > 0:
    an, k = get_analytics(df_f)
else:
    st.warning("Nenhuma transação encontrada com os filtros selecionados.")
    st.stop()

# ─── Page Routing ────────────────────────────────────────────────────────────

if page == "Cartões":
    views.cartoes.render(df_f, k)
elif page == "Categorias":
    views.categorias.render(an)
elif page == "Despesas":
    views.despesas.render(df_f, an)
elif page == "Investimentos":
    import views.investimentos
    views.investimentos.render(df_f, an)
elif page == "Lançamentos":
    views.lancamentos.render(df_f, an)
elif page == "Receitas":
    views.receitas.render(an)
elif page == "Relatórios":
    views.relatorios.render(df_f, an)
elif page == "Resumos":
    views.resumos.render(df_f, an, k)

# ─── Watermark ───────────────────────────────────────────────────────────────
st.markdown('''<div class="watermark"><svg viewBox="0 0 64 64">
<polygon points="32,2 38,22 58,22 42,34 48,54 32,42 16,54 22,34 6,22 26,22"/>
</svg></div>''', unsafe_allow_html=True)
