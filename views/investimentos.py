import streamlit as st
import plotly.graph_objects as go
from components.ui import kpi_html, fmt_brl, fmt_brl_raw, PLOTLY_LAYOUT, COLORS

def render(df_f, an):
    st.markdown('<div class="section-title">Inteligência de Investimentos e Aportes</div>', unsafe_allow_html=True)
    
    # Filtra apenas transações da categoria Investimentos
    df_inv = df_f[df_f["category"] == "Investimentos"].copy()
    
    if df_inv.empty:
        st.info("Nenhuma movimentação de investimento detectada nos dados atuais.")
        return

    # Separar Aplicações (negativas) de Resgates/Rendimentos (positivas)
    aplicacoes = df_inv[df_inv["amount"] < 0].copy()
    resgates = df_inv[df_inv["amount"] > 0].copy()
    
    # Classificação para os Cards
    def get_dest(row):
        d = row["description"].lower()
        t = str(row.get("tags", "")).lower()
        if "brp" in d or "brp" in t or "plural" in d: return "BRP"
        if "cofrinho" in d or "itau" in t: return "Itaú"
        return "Outros"
    
    aplicacoes["dest"] = aplicacoes.apply(get_dest, axis=1)
    
    total_apl = abs(aplicacoes["amount"].sum())
    total_itau = abs(aplicacoes[aplicacoes["dest"] == "Itaú"]["amount"].sum())
    total_brp = abs(aplicacoes[aplicacoes["dest"] == "BRP"]["amount"].sum())
    total_res = resgates["amount"].sum()
    aporte_liquido = total_apl - total_res
    
    # KPIs específicos para Investimentos com separação por Banco
    st.markdown(f'''<div class="kpi-row">
    {kpi_html("Aporte Total", fmt_brl(total_apl), "green", f'{len(aplicacoes)} ops')}
    {kpi_html("Aporte Itaú", fmt_brl(total_itau), "amber", "Cofrinhos")}
    {kpi_html("Aporte BRP", fmt_brl(total_brp), "blue", "Brasil Plural")}
    {kpi_html("Aporte Líquido", fmt_brl(aporte_liquido), "purple", "no período")}
    </div>''', unsafe_allow_html=True)
    
    c1, c2 = st.columns([2, 1])
    
    with c1:
        st.markdown('<div class="chart-card"><div class="chart-card-title">Evolução Mensal de Aportes</div>', unsafe_allow_html=True)
        evol = df_inv.groupby("year_month")["amount"].apply(lambda x: abs(x[x<0].sum())).reset_index()
        evol["year_month"] = evol["year_month"].astype(str)
        
        fig = go.Figure(go.Bar(
            x=evol["year_month"], y=evol["amount"],
            marker_color="#52B788", opacity=0.8,
            name="Aportes"
        ))
        fig.update_layout(**PLOTLY_LAYOUT)
        fig.update_layout(height=380, margin=dict(l=40, r=40, t=20, b=40))
        st.plotly_chart(fig, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

    with c2:
        st.markdown('<div class="chart-card"><div class="chart-card-title">Alocação por Instituição</div>', unsafe_allow_html=True)
        
        def classify_destination(row):
            desc = row["description"].lower()
            tags = str(row.get("tags", "")).lower()
            if "brp" in desc or "brp" in tags or "plural" in desc: return "BRP"
            if "cofrinho" in desc or "itau" in tags: return "Itaú (Cofrinhos)"
            return "Outros / Corretora"
        
        df_inv["destination"] = df_inv.apply(classify_destination, axis=1)
        dest_dist = df_inv[df_inv["amount"] < 0].groupby("destination")["amount"].apply(lambda x: abs(x.sum())).reset_index()
        
        if not dest_dist.empty:
            fig_p = go.Figure(go.Pie(
                labels=dest_dist["destination"], values=dest_dist["amount"],
                hole=0.6, marker=dict(colors=["#4A90E2", "#E9C46A", "#ADB5BD"]),
                textinfo="percent", hovertemplate="%{label}<br>R$ %{value:,.2f}<extra></extra>"
            ))
            fig_p.update_layout(**PLOTLY_LAYOUT)
            fig_p.update_layout(height=380, showlegend=True, legend=dict(orientation="h", y=-0.2, font=dict(size=10)), margin=dict(l=20, r=20, t=20, b=80))
            st.plotly_chart(fig_p, use_container_width=True)
        else:
            st.caption("Sem dados de alocação.")
        st.markdown('</div>', unsafe_allow_html=True)

    # Nova seção de composição detalhada
    st.markdown('<div class="section-title">Composição por Ativo</div>', unsafe_allow_html=True)
    st.markdown('<div class="chart-card">', unsafe_allow_html=True)
    
    def classify_inv(desc):
        desc = desc.lower()
        if "cdb" in desc: return "Renda Fixa (CDB)"
        if "cofrinho" in desc: return "Reserva de Emergência"
        if "fundo" in desc: return "Fundos de Inv."
        if "ação" in desc or "acao" in desc: return "Renda Variável"
        if "tesouro" in desc: return "Tesouro Direto"
        if "rend" in desc: return "Rendimentos"
        return "Outros"
    
    df_inv["sub_type"] = df_inv["description"].apply(classify_inv)
    type_dist = df_inv[df_inv["amount"] < 0].groupby("sub_type")["amount"].apply(lambda x: abs(x.sum())).reset_index()
    
    if not type_dist.empty:
        fig_type = go.Figure(go.Bar(
            x=type_dist["amount"], y=type_dist["sub_type"],
            orientation='h', marker_color="#9D8DF1", opacity=0.8
        ))
        fig_type.update_layout(**PLOTLY_LAYOUT)
        fig_type.update_layout(height=250, margin=dict(l=10, r=40, t=10, b=10))
        st.plotly_chart(fig_type, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="section-title">Histórico de Movimentações Financeiras</div>', unsafe_allow_html=True)
    df_show = df_inv.sort_values("date", ascending=False).head(20)[["date", "description", "amount", "owner"]]
    df_show["date"] = df_show["date"].dt.strftime("%d/%m/%Y")
    df_show["natureza"] = df_show["amount"].apply(lambda x: "Aplicação" if x < 0 else "Resgate/Rend.")
    df_show["amount"] = df_show["amount"].apply(lambda x: fmt_brl_raw(abs(x)))
    df_show.columns = ["Data", "Descrição", "Valor", "Titular", "Natureza"]
    
    st.dataframe(df_show, use_container_width=True, hide_index=True, height=400)
