import streamlit as st
import plotly.express as px
from components.ui import PLOTLY_LAYOUT, COLORS

def render(an):
    st.markdown('<div class="section-title">Análise de Fluxo de Receitas</div>', unsafe_allow_html=True)
    inc_df = an._income.groupby(["year_month", "category"])["amount"].sum().reset_index()
    if not inc_df.empty:
        inc_df["year_month"] = inc_df["year_month"].astype(str)
        st.markdown('<div class="chart-card"><div class="chart-card-title">Evolução por Categoria de Renda</div>', unsafe_allow_html=True)
        fig_inc = px.bar(
            inc_df, x="year_month", y="amount", color="category", 
            color_discrete_sequence=COLORS,
            labels={"year_month": "Mês", "amount": "Valor (R$)", "category": "Categoria"}
        )
        fig_inc.update_layout(**PLOTLY_LAYOUT)
        fig_inc.update_layout(height=400, barmode="stack")
        st.plotly_chart(fig_inc, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)
    else:
        st.info("Não há receitas no período selecionado.")
