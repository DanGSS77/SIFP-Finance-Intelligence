import streamlit as st
import plotly.graph_objects as go
from components.ui import fmt_brl, fmt_pct, kpi_html, PLOTLY_LAYOUT, COLORS
from core.analytics import FinancialAnalytics

def render(df_f, k):
    st.markdown('<div class="section-title">Inteligência de Cartões de Crédito</div>', unsafe_allow_html=True)
    
    all_files = sorted(df_f["source_file"].unique())
    auto_cc_files = [f for f in all_files if "nubank" in f.lower() or "cartao" in f.lower() or "fatura" in f.lower()]
    
    sel_cc = st.multiselect("Extratos de Cartão de Crédito detectados:", all_files, default=auto_cc_files, help="Selecione os arquivos que representam faturas de cartão de crédito para isolar a análise.")
    
    df_cc = df_f[df_f["source_file"].isin(sel_cc)]
    
    if df_cc.empty:
        st.info("Nenhuma fatura de cartão de crédito selecionada no período.")
    else:
        an_cc = FinancialAnalytics(df_cc)
        k_cc = an_cc.summary_kpis()
        
        total_cc = k_cc["total_expenses"]
        total_geral = k["total_expenses"]
        dep_pct = (total_cc / max(total_geral, 1))
        
        st.markdown(f'''<div class="kpi-row">
        {kpi_html("Volume de Faturas",fmt_brl(total_cc),"purple",f'{k_cc["n_transactions"]} transações')}
        {kpi_html("Comprometimento",fmt_pct(dep_pct),"amber" if dep_pct > 0.5 else "green","sobre gastos totais")}
        {kpi_html("Anomalias Detectadas",str(k_cc["anomaly_count"]),"coral" if k_cc["anomaly_count"] > 0 else "green","padrões atípicos")}
        {kpi_html("Concentração Principal",k_cc["top_category"],"","")}
        </div>''', unsafe_allow_html=True)
        
        c1, c2 = st.columns(2)
        with c1:
            st.markdown('<div class="chart-card"><div class="chart-card-title">Histórico de Gastos</div>', unsafe_allow_html=True)
            cf_cc = an_cc.monthly_cash_flow()
            if not cf_cc.empty:
                fig_cf = go.Figure(go.Bar(x=cf_cc["year_month"], y=-cf_cc["expenses"], marker_color="#9D8DF1", opacity=0.85))
                fig_cf.update_layout(**PLOTLY_LAYOUT)
                fig_cf.update_layout(height=300, showlegend=False)
                st.plotly_chart(fig_cf, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
            
        with c2:
            st.markdown('<div class="chart-card"><div class="chart-card-title">Distribuição por Categoria</div>', unsafe_allow_html=True)
            cat_cc = an_cc.expenses_by_category(top_n=6)
            if not cat_cc.empty:
                htemplate = "%{label}<br>R$ •••••<extra></extra>" if st.session_state.get("hide_values") else "%{label}<br>R$ %{value:,.2f}<extra></extra>"
                fig_cat = go.Figure(go.Pie(labels=cat_cc["category"], values=cat_cc["total"], hole=0.55, marker=dict(colors=COLORS), textinfo="label+percent", textfont=dict(size=11, color="#e8e8ef"), hovertemplate=htemplate, textposition="auto"))
                fig_cat.update_layout(**PLOTLY_LAYOUT)
                fig_cat.update_layout(height=380, showlegend=True, legend=dict(orientation="h", y=-0.2, font=dict(size=10)), margin=dict(l=50, r=50, t=20, b=100))
                fig_cat.update_traces(automargin=True)
                st.plotly_chart(fig_cat, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)
