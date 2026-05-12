import streamlit as st
import plotly.graph_objects as go
from components.ui import kpi_html, fmt_brl, fmt_num, fmt_pct, PLOTLY_LAYOUT, COLORS, summary_card, progress_html

def render(df_f, an, k):
    # ─── KPI Row ─────────────────────────────────────────────────────────────────
    sr = k["savings_rate"]
    net = k["net_balance"]
    sr_color = "green" if sr >= 0.2 else "amber" if sr >= 0.1 else "coral"
    net_color = "green" if net >= 0 else "coral"

    st.markdown(f'''<div class="kpi-row">
    {kpi_html("Receita Total",fmt_brl(k["total_income"]),"green",f'{k["n_months"]} meses')}
    {kpi_html("Despesas Totais",fmt_brl(k["total_expenses"]),"coral",f'{k["n_transactions"]} transações')}
    {kpi_html("Saldo Líquido",fmt_brl(net),net_color,"")}
    {kpi_html("Taxa de Poupança",fmt_pct(sr),sr_color,"Meta: > 20%")}
    {kpi_html("Burn Rate",fmt_brl(k["burn_rate"]),"purple","média/mês")}
    </div>''', unsafe_allow_html=True)

    col_main, col_side = st.columns([3, 1])
    with col_main:
        st.markdown('<div class="section-title">Fluxo de Caixa Consolidado</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-card">', unsafe_allow_html=True)
        cf = an.monthly_cash_flow()
        fig_cf = go.Figure()
        
        # Receita - Muted Emerald
        fig_cf.add_scatter(
            x=cf["year_month"], y=cf["income"], name="Receita", 
            mode="lines+markers", line=dict(color="#52B788", width=2, shape="spline"),
            marker=dict(size=6, color="#0F1115", line=dict(color="#52B788", width=1.5)),
            fill="tozeroy", fillcolor="rgba(82, 183, 136, 0.05)"
        )
        
        # Despesas - Dusty Rose
        fig_cf.add_scatter(
            x=cf["year_month"], y=-cf["expenses"], name="Despesas", 
            mode="lines+markers", line=dict(color="#E56B6F", width=2, shape="spline"),
            marker=dict(size=6, color="#0F1115", line=dict(color="#E56B6F", width=1.5)),
            fill="tozeroy", fillcolor="rgba(229, 107, 111, 0.05)"
        )
        
        # Anomaly Detection Band (Mean +/- 1.5 StdDev)
        exp_mean = cf["expenses"].mean()
        exp_std = cf["expenses"].std()
        if not pd.isna(exp_std) and exp_std > 0:
            upper_band = -(exp_mean - 1.5 * exp_std)
            lower_band = -(exp_mean + 1.5 * exp_std)
            
            fig_cf.add_scatter(
                x=cf["year_month"].tolist() + cf["year_month"].tolist()[::-1],
                y=[upper_band]*len(cf) + [lower_band]*len(cf),
                fill='toself', fillcolor='rgba(229, 107, 111, 0.08)',
                line=dict(color='rgba(255,255,255,0)'),
                hoverinfo="skip", showlegend=True, name="Intervalo Esperado"
            )

        # Saldo Acumulado - Soft Blue (Glow Effect)
        # Glow outer layer
        fig_cf.add_scatter(
            x=cf["year_month"], y=cf["cumulative_balance"], name="Saldo (Glow)", 
            mode="lines", line=dict(color="#4A90E2", width=10, shape="spline"), opacity=0.15,
            hoverinfo="skip", showlegend=False
        )
        # Main line and area
        fig_cf.add_scatter(
            x=cf["year_month"], y=cf["cumulative_balance"], name="Saldo Acumulado", 
            mode="lines+markers", line=dict(color="#4A90E2", width=2.5, shape="spline"),
            marker=dict(size=8, color="#0F1115", line=dict(color="#4A90E2", width=1.5)),
            fill="tozeroy", fillcolor="rgba(74, 144, 226, 0.1)"
        )

        fig_cf.update_layout(**PLOTLY_LAYOUT)
        fig_cf.update_layout(
            height=300, 
            hovermode="x unified",
            legend=dict(orientation="h", y=-0.18, font=dict(color="#e8e8ef"))
        )
        st.plotly_chart(fig_cf, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

        d1, d2 = st.columns(2)
        with d1:
            st.markdown('<div class="chart-card"><div class="chart-card-title">∑ Receita</div>', unsafe_allow_html=True)
            inc_df = an._income.groupby("category")["amount"].sum().reset_index()
            inc_df.columns = ["category","total"]
            if not inc_df.empty:
                htemplate = "%{label}<br>R$ •••••<extra></extra>" if st.session_state.get("hide_values") else "%{label}<br>R$ %{value:,.2f}<extra></extra>"
                fig = go.Figure(go.Pie(labels=inc_df["category"], values=inc_df["total"], hole=0.55, marker=dict(colors=COLORS), textinfo="label+percent", textfont=dict(size=11, color="#e8e8ef"), hovertemplate=htemplate, textposition="auto"))
                total_inc = inc_df["total"].sum()
                total_inc_txt = f"R$ {fmt_num(total_inc, 0)}"
                fig.add_annotation(text=total_inc_txt, x=0.5, y=0.5, font=dict(size=16, color="#e8e8ef", family="Inter"), showarrow=False)
                fig.add_annotation(text="Total", x=0.5, y=0.38, font=dict(size=10, color="#8b8ba0"), showarrow=False)
                fig.update_layout(**PLOTLY_LAYOUT)
                fig.update_layout(height=380, showlegend=True, legend=dict(orientation="h", y=-0.2, font=dict(size=10)), margin=dict(l=50, r=50, t=20, b=100))
                fig.update_traces(automargin=True)
                st.plotly_chart(fig, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)

        with d2:
            st.markdown('<div class="chart-card"><div class="chart-card-title">▿ Despesa</div>', unsafe_allow_html=True)
            cat_df = an.expenses_by_category(top_n=8)
            if not cat_df.empty:
                htemplate = "%{label}<br>R$ •••••<extra></extra>" if st.session_state.get("hide_values") else "%{label}<br>R$ %{value:,.2f}<extra></extra>"
                fig = go.Figure(go.Pie(labels=cat_df["category"], values=cat_df["total"], hole=0.55, marker=dict(colors=COLORS[1:]+COLORS[:1]), textinfo="label+percent", textfont=dict(size=11, color="#e8e8ef"), hovertemplate=htemplate, textposition="auto"))
                total_exp = cat_df["total"].sum()
                total_exp_txt = f"R$ {fmt_num(total_exp, 0)}"
                fig.add_annotation(text=total_exp_txt, x=0.5, y=0.5, font=dict(size=16, color="#e8e8ef", family="Inter"), showarrow=False)
                fig.add_annotation(text="Total", x=0.5, y=0.38, font=dict(size=10, color="#8b8ba0"), showarrow=False)
                fig.update_layout(**PLOTLY_LAYOUT)
                fig.update_layout(height=380, showlegend=True, legend=dict(orientation="h", y=-0.2, font=dict(size=10)), margin=dict(l=50, r=50, t=20, b=100))
                fig.update_traces(automargin=True)
                st.plotly_chart(fig, use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)

        # ─── Budget Analysis Section ──────────────────────────────────────────────
        st.markdown('<div class="section-title">Acompanhamento de Orçamento</div>', unsafe_allow_html=True)
        st.markdown('<div class="chart-card">', unsafe_allow_html=True)
        budgets = an.budget_analysis()
        if not budgets.empty:
            for _, b in budgets.iterrows():
                p = b["percent"]
                color = "green" if p < 80 else "amber" if p < 100 else "coral"
                # Omit values if hide_values is True
                actual_txt = "•••••" if st.session_state.get("hide_values") else fmt_brl(b['actual'])
                limit_txt = fmt_brl(b['budget_limit'])
                label = f"{b['category']} ({actual_txt} / {limit_txt})"
                st.markdown(progress_html(label, f"{p:.0f}%", p, color), unsafe_allow_html=True)
        else:
            st.caption("Defina limites no config/rules.yaml para habilitar o acompanhamento de metas.")
        st.markdown('</div>', unsafe_allow_html=True)

    with col_side:
        latest = sorted(df_f["year_month"].astype(str).unique())[-1] if len(df_f) else ""
        if latest:
            m_exp = an._expenses[an._expenses["year_month"].astype(str) == latest]["amount"].sum()
            m_inc = an._income[an._income["year_month"].astype(str) == latest]["amount"].sum()
            m_net = m_inc + m_exp
            pct_used = min(100, abs(m_exp) / max(m_inc, 1) * 100)

            st.markdown(summary_card(latest, [
                ("Despesas:", fmt_brl(abs(m_exp)), "coral"),
                ("Receita:", fmt_brl(m_inc), "green"),
                ("Saldo:", fmt_brl(m_net), "green" if m_net >= 0 else "coral"),
            ]), unsafe_allow_html=True)
            st.markdown(progress_html("Orçamento usado", f"{pct_used:.0f}%", pct_used, "green" if pct_used < 80 else "amber" if pct_used < 100 else "coral"), unsafe_allow_html=True)

        top3 = an.expenses_by_category(top_n=5)
        if not top3.empty:
            rows = [(r["category"], fmt_brl(r["total"]), "") for _, r in top3.iterrows()]
            st.markdown(summary_card("Principais Gastos", rows), unsafe_allow_html=True)

        n_anom = k["anomaly_count"]
        if n_anom > 0:
            st.markdown(f'<div class="anomaly-badge">Sinalização de {n_anom} Anomalias</div>', unsafe_allow_html=True)

        total_fixa = an._expenses[an._expenses["expense_type"] == "FIXA"]["amount"].sum()
        total_var = an._expenses[an._expenses["expense_type"] == "VARIÁVEL"]["amount"].sum()
        total_all = abs(total_fixa) + abs(total_var)
        pf = abs(total_fixa) / max(total_all, 1) * 100 if total_all else 0
        st.markdown(summary_card("Estrutura de Gastos", [
            ("Fixas:", f"{pf:.0f}%", "purple"),
            ("Variáveis:", f"{100-pf:.0f}%", ""),
        ]), unsafe_allow_html=True)

        # MoM Anomalies Alert
        mom_an = an.mom_anomalies(threshold=0.3)
        if not mom_an.empty:
            rows = [(r["category"], f"+{r['change']*100:.0f}%", "coral") for _, r in mom_an.head(5).iterrows()]
            st.markdown(summary_card("Variação Mensal (MoM)", rows), unsafe_allow_html=True)
