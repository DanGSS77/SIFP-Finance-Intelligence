import streamlit as st
import plotly.express as px
from components.ui import PLOTLY_LAYOUT

def render(an):
    st.markdown('<div class="section-title">Matriz de Categorias</div>', unsafe_allow_html=True)
    st.markdown('<div class="chart-card">', unsafe_allow_html=True)
    matrix = an.category_monthly_matrix()
    if not matrix.empty:
        # Escala Midnight: tons de cinza para azul suave
        fig_h = px.imshow(matrix.T, aspect="auto", color_continuous_scale=["#1A1D23","#4A90E2"], labels=dict(x="Mês", y="Categoria", color="R$"))
        fig_h.update_layout(**PLOTLY_LAYOUT)
        fig_h.update_layout(height=500, coloraxis_colorbar=dict(tickfont=dict(color="#ADB5BD")))
        st.plotly_chart(fig_h, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)
