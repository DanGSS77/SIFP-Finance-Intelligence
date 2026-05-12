import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from components.ui import PLOTLY_LAYOUT
from core.forecasting import ForecastingEngine

def render(df_f, an):
    st.markdown('<div class="section-title">Análise de Despesas e Projeções</div>', unsafe_allow_html=True)
    
    col1, col2 = st.columns(2)
    with col1:
        st.markdown('<div class="chart-card"><div class="chart-card-title">Despesas Fixas vs Variáveis</div>', unsafe_allow_html=True)
        fv = an.fixed_vs_variable()
        fig_fv = go.Figure()
        fig_fv.add_bar(x=fv["year_month"], y=fv["FIXA"], name="Fixas", marker_color="#9D8DF1", opacity=0.8)
        fig_fv.add_bar(x=fv["year_month"], y=fv["VARIÁVEL"], name="Variáveis", marker_color="#E9C46A", opacity=0.8)
        fig_fv.update_layout(**PLOTLY_LAYOUT)
        fig_fv.update_layout(height=300, barmode="stack", legend=dict(orientation="h", y=-0.22))
        st.plotly_chart(fig_fv, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)
        
    with col2:
        st.markdown('<div class="chart-card"><div class="chart-card-title">Sazonalidade Semanal</div>', unsafe_allow_html=True)
        wd = an.spending_by_weekday()
        if not wd.empty:
            fig_wd = px.bar(wd, x="day_of_week", y="avg_spending", color="avg_spending", color_continuous_scale=["#1A1D23","#4A90E2"], labels={"day_of_week":"Dia","avg_spending":"Gasto Médio (R$)"}, text="n_transactions")
            fig_wd.update_layout(**PLOTLY_LAYOUT)
            fig_wd.update_layout(height=300, showlegend=False, coloraxis_showscale=False)
            fig_wd.update_traces(texttemplate="%{text} txns", textposition="outside", textfont=dict(color="#F8F9FA", size=10))
            st.plotly_chart(fig_wd, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="chart-card"><div class="chart-card-title">Inteligência Preditiva (Forecast)</div>', unsafe_allow_html=True)
    try:
        horizon = st.session_state.get("horizon", 6)
        forecast_model = st.session_state.get("forecast_model", "auto")
        engine = ForecastingEngine(horizon_months=horizon, model=forecast_model)
        fc = engine.forecast_expenses(df_f)
        bh = an.burn_rate()
        fig_fo = go.Figure()
        fig_fo.add_scatter(x=bh["year_month"], y=bh["total_expenses"], name="Histórico", mode="lines+markers", line=dict(color="#9D8DF1", width=2), marker=dict(size=4))
        fd = fc["ds"].dt.strftime("%Y-%m")
        fig_fo.add_scatter(x=fd, y=fc["yhat"], name="Previsão", mode="lines+markers", line=dict(color="#E9C46A", width=2, dash="dot"), marker=dict(size=5, symbol="diamond"))
        fig_fo.add_scatter(x=pd.concat([fd, fd[::-1]]), y=pd.concat([fc["yhat_upper"], fc["yhat_lower"][::-1]]), fill="toself", fillcolor="rgba(233,196,106,0.05)", line=dict(color="rgba(0,0,0,0)"), name="Confiança", showlegend=True)
        fig_fo.update_layout(**PLOTLY_LAYOUT)
        fig_fo.update_layout(height=350, legend=dict(orientation="h", y=-0.18))
        st.plotly_chart(fig_fo, use_container_width=True)
    except Exception as e:
        st.warning(f"⚠ Previsão indisponível: {e}")
    st.markdown('</div>', unsafe_allow_html=True)
