# SIFP — Sistema de Inteligência Financeira Pessoal

> **Um ecossistema completo de inteligência financeira: da ingestão multiformato (PDF/OFX/CSV) à previsão preditiva com interface Premium Neon.**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io)
[![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)](https://sqlite.org)

---

## 🚀 Novidades da Versão 4.0

O SIFP passou por uma modernização completa de arquitetura e interface:

- **💎 Interface Premium Neon**: Novo tema Dark Mode com *Glassmorphism*, gradientes neon e layout otimizado para alta densidade de informação.
- **🗄️ Banco Relacional (SQLite)**: Migração de arquivos CSV para um motor relacional robusto, permitindo consultas complexas, tags e integridade de dados.
- **📄 Parser de PDF Avançado**: Suporte nativo para extratos bancários do **Itaú** e **Nubank (2026)**, com extração inteligente de tabelas e texto.
- **🇧🇷 Localização Brasileira**: Formatação monetária (`R$ 1.000,00`) e suporte completo a datas e feriados brasileiros.
- **🧠 Anomalias Inteligentes**: Algoritmo IQR calibrado para ignorar transferências internas e pagamentos de fatura, focando apenas em desvios reais de consumo.

---

## 🛠️ Arquitetura

O sistema opera em um pipeline de 5 estágios totalmente desacoplados:

1.  **Ingestão (`core/ingestion.py`)**: Suporta PDF (Itaú/Nubank), OFX, QFX e CSV. Gera IDs determinísticos SHA-1 para evitar duplicatas.
2.  **Persistência (`core/database.py`)**: Gerencia a conexão SQLite e o modelo relacional (Contas, Categorias, Transações).
3.  **Processamento (`core/processor.py`)**: Normalização de texto, categorização Regex + ML e detecção de anomalias estatísticas.
4.  **Análise (`core/analytics.py`)**: Motor de cálculo para KPIs (Burn Rate, Savings Rate, Cash Flow, Weekday Patterns).
5.  **Interface (`app.py`)**: Dashboard interativo em Streamlit com componentes customizados em HTML5/CSS3.

---

## 📦 Estrutura de Pastas

```
Finance/
├── core/
│   ├── ingestion.py          # Parsers PDF/OFX/CSV (Parsing inteligente)
│   ├── database.py           # Engine SQLite Relacional
│   ├── processor.py          # Categorização (Regex + ML) e Anomalias
│   ├── analytics.py          # Métricas Financeiras e KPIs
│   └── forecasting.py        # Modelos Preditivos (Holt-Winters/Prophet)
├── views/                    # Módulos da Interface Streamlit
│   ├── resumos.py            # Dashboard principal e KPIs
│   ├── cartoes.py            # Análise isolada de faturas
│   ├── despesas.py           # Detalhamento e Previsão
│   └── receitas.py           # Análise de ingressos
├── assets/
│   └── theme.css             # Design System: Neon Premium Theme
├── components/
│   └── ui.py                 # Componentes HTML customizados (KPI Cards, etc.)
├── config/
│   └── rules.yaml            # Regras de Regex, Orçamentos e Categorias
├── Extratos/                 # Repositório de arquivos originais
├── data/
│   └── sifp_database.db      # Banco de dados SQLite final
└── app.py                    # Ponto de entrada do sistema
```

---

## 🚦 Como Iniciar

1. **Instalação**:
   ```bash
   pip3 install -r requirements.txt
   ```

2. **Execução**:
   ```bash
   python3 -m streamlit run app.py
   ```

3. **Uso**:
   - Carregue seus arquivos PDF ou OFX na aba lateral.
   - O sistema detectará automaticamente o banco e aplicará as regras de limpeza.
   - Explore as abas de **Resumo**, **Cartões** e **Despesas** para obter insights.

---

## 🧪 Tecnologias

- **Frontend**: Streamlit, Plotly, HTML5, CSS3 (Vanilla).
- **Backend**: Python 3.10+, Pandas, Scikit-Learn.
- **Database**: SQLite3.
- **AI/ML**: Random Forest Classifier, Facebook Prophet, Holt-Winters.

---

*Desenvolvido com o Antigravity AI — SIFP v4.0*
*Design & Engenharia: Open Source Contributor*
