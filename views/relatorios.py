import streamlit as st
import plotly.graph_objects as go
from components.ui import PLOTLY_LAYOUT

def render(df_f, an):
    st.markdown('<div class="section-title">Central de Relatórios e Exportação</div>', unsafe_allow_html=True)
    
    st.markdown('<div class="chart-card"><div class="chart-card-title">Histórico da Taxa de Poupança</div>', unsafe_allow_html=True)
    sr_df = an.savings_rate()
    fig_sr = go.Figure()
    fig_sr.add_scatter(x=sr_df["year_month"], y=sr_df["savings_rate_pct"], fill="tozeroy", mode="lines+markers", line=dict(color="#52B788", width=2), marker=dict(size=5, color="#52B788"), fillcolor="rgba(82, 183, 136, 0.05)", name="Poupança %")
    fig_sr.add_hline(y=20, line_dash="dash", line_color="#9D8DF1", annotation_text="Meta 20%", annotation_position="top right", annotation_font_color="#ADB5BD")
    fig_sr.update_layout(**PLOTLY_LAYOUT)
    fig_sr.update_layout(height=350, showlegend=False, yaxis=dict(title="Percentual da Renda", gridcolor="rgba(255,255,255,0.05)"))
    st.plotly_chart(fig_sr, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)
    
    st.markdown('<div class="chart-card"><div class="chart-card-title">Exportação de Dados Consolidados</div>', unsafe_allow_html=True)
    st.download_button("Exportar Base de Dados (CSV)", data=df_f.to_csv(index=False).encode('utf-8'), file_name="sifp_extrato.csv", mime="text/csv")
    st.markdown('</div>', unsafe_allow_html=True)
