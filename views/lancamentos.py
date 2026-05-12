import streamlit as st
from components.ui import fmt_brl_raw

def render(df_f, an):
    st.markdown('<div class="section-title">Log de Lançamentos</div>', unsafe_allow_html=True)
    
    anom = an.anomaly_report()
    if not anom.empty:
        st.markdown(f'<div class="section-title">Anomalias Detectadas ({len(anom)})</div>', unsafe_allow_html=True)
        st.dataframe(anom[["date","description","amount","category","expense_type"]].assign(
            date=lambda d: d["date"].dt.strftime("%d/%m/%Y"),
            amount=lambda d: d["amount"].apply(fmt_brl_raw)
        ).rename(columns={"date":"Data","description":"Descrição","amount":"Valor","category":"Categoria","expense_type":"Tipo"}), use_container_width=True, hide_index=True)
    
    st.markdown('<div class="section-title">Consolidado de Transações</div>', unsafe_allow_html=True)
    cols = ["date","description","amount","category","expense_type","tags"]
    ds = df_f[cols].copy()
    ds["date"] = ds["date"].dt.strftime("%d/%m/%Y")
    ds["amount"] = ds["amount"].apply(fmt_brl_raw)
    ds["tags"] = ds["tags"].fillna("")
    ds.columns = ["Data","Descrição","Valor","Categoria","Tipo","Tags"]
    
    cf_col1, cf_col2, cf_col3 = st.columns(3)
    with cf_col1:
        cf2 = st.multiselect("Filtrar por Categoria:", sorted(df_f["category"].unique()), default=[])
    with cf_col2:
        all_tags = set()
        for t_str in df_f["tags"].dropna():
            for t in t_str.split(", "):
                if t: all_tags.add(t)
        sel_tags = st.multiselect("Filtrar por Tags:", sorted(list(all_tags)), default=[])
    with cf_col3:
        search_term = st.text_input("Buscar por descrição:")
        
    if cf2:
        ds = ds[df_f["category"].isin(cf2).values]
    if sel_tags:
        # Check if any of selected tags are in the tags string
        mask = df_f["tags"].apply(lambda x: any(t in str(x).split(", ") for t in sel_tags))
        ds = ds[mask.values]
    if search_term:
        ds = ds[ds["Descrição"].str.contains(search_term, case=False, na=False)]
        
    st.dataframe(ds, use_container_width=True, hide_index=True, height=600)
