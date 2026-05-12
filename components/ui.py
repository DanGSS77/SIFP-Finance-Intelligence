import streamlit as st

# Paleta Premium Expandida
# Paleta Midnight Executive (Muted & Professional)
COLORS = [
    "#52B788", # Muted Emerald (Receita)
    "#E56B6F", # Dusty Rose (Despesa)
    "#4A90E2", # Soft Blue (Saldo)
    "#E9C46A", # Sand (Aviso)
    "#9D8DF1", # Muted Lavender (Fixas)
    "#7678ED", # Indigo
    "#B5838D", # Rose Taupe
    "#2D6A4F", # Dark Green
    "#ADB5BD", # Steel Grey
    "#343A40"  # Gunmetal
]

PLOTLY_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Inter", color="#F8F9FA", size=12),
    margin=dict(l=40, r=40, t=40, b=40),
    xaxis=dict(showgrid=False, zeroline=False, tickfont=dict(color="#ADB5BD")),
    yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.05)", zeroline=False, tickfont=dict(color="#ADB5BD")),
    hovermode="x unified",
    hoverlabel=dict(bgcolor="#1A1D23", font_size=13, font_family="Inter", bordercolor="rgba(255,255,255,0.1)"),
    separators=',.', # Ponto para milhar, vírgula para decimal
    uniformtext=dict(minsize=10, mode='hide')
)

def fmt_num(v, decimals=2):
    if st.session_state.get("hide_values", False):
        return "•••••"
    # Formatado com padrão BR
    val = f"{v:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f'<span class="tabular-nums">{val}</span>'

def fmt_brl(v): 
    return f"R$ {fmt_num(v, 2)}"

def fmt_brl_raw(v):
    """Versão sem HTML para uso em st.dataframe."""
    if st.session_state.get("hide_values", False):
        return "•••••"
    val = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {val}"

def fmt_pct(v): 
    return "•••%" if st.session_state.get("hide_values", False) else f"{v:.1%}"

def kpi_html(label, value, color="green", delta=""):
    """KPI sem emojis, focado em tipografia e harmonia de cores."""
    return f"""<div class="kpi-card {color}">
    <div class="kpi-header">
        <div class="kpi-label">{label}</div>
    </div>
    <div class="kpi-value {color}">{value}</div>
    <div class="kpi-delta">{delta}</div></div>"""

def summary_card(title, rows):
    """Card de sumário minimalista."""
    rows_html = "".join(
        f'<div class="summary-row"><span class="summary-row-label">{r[0]}</span>'
        f'<span class="summary-row-value {r[2] if len(r)>2 else ""}">{r[1]}</span></div>'
        for r in rows)
    return f'<div class="summary-card"><div class="summary-card-title">{title}</div>{rows_html}</div>'

def progress_html(label_l, label_r, pct, color="green"):
    pct = max(0, min(100, pct))
    return f"""<div class="progress-wrap"><div class="progress-bar-bg">
    <div class="progress-bar-fill {color}" style="width:{pct}%"></div></div>
    <div class="progress-label"><span>{label_l}</span><span>{label_r}</span></div></div>"""
