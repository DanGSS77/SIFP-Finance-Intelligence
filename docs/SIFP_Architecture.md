# Sistema de Inteligência Financeira Pessoal (SIFP)
## Documento de Arquitetura — v4.0

> **Classificação:** Técnico-Acadêmico  
> **Status:** Fase 5 — Banco Relacional & UI Neon (Concluído)  
> **Última Revisão:** 2026-05-12

---

## 1. Visão Geral

O SIFP é um ecossistema de análise financeira que evoluiu de um pipeline de arquivos para um sistema **orientado a banco de dados relacional**. A arquitetura v4.0 foca em integridade referencial, persistência de longo prazo e uma interface de alta fidelidade visual.

```mermaid
flowchart TD
    subgraph INPUT["📥 Fontes de Dados"]
        PDF["Arquivos .PDF\n(Itaú, Nubank 2026)"]
        OFX["Arquivos .OFX / .QFX\n(Open Financial Exchange)"]
        CSV["Arquivos .CSV\n(Geral)"]
    end

    subgraph CORE["⚙️ Pipeline Core"]
        ING["core/ingestion.py\n─────────────────\n• PDF Plumber Parser\n• Regex-based Text Extraction\n• SHA-1 Deduplication"]
        DB["core/database.py\n─────────────────\n• SQLite Relacional\n• Tabelas: accounts, categories,\ntransactions, tags"]
        PROC["core/processor.py\n─────────────────\n• Normalização BR\n• Categorização Regex\n• Classificador ML\n• IQR Anomaly (Ignora Transf)"]
    end

    subgraph ANALYTICS["📊 Inteligência"]
        ANA["core/analytics.py\n─────────────────\n• KPIs em tempo real\n• Cash Flow Acumulado\n• Matriz de Despesas"]
        FORE["core/forecasting.py\n─────────────────\n• Holt-Winters\n• Prophet\n• Confidence Intervals"]
    end

    subgraph OUTPUT["💎 Interface Neon"]
        APP["app.py (Streamlit)\n─────────────────\n• Glassmorphism UI\n• Neon Glow KPI Cards\n• Brazilian Localization"]
        THEME["assets/theme.css\n─────────────────\n• CSS Grid Layout\n• Custom Components"]
    end

    PDF --> ING
    OFX --> ING
    CSV --> ING
    ING --> DB
    DB --> PROC
    PROC --> DB
    DB --> ANA
    ANA --> FORE
    FORE --> APP
    ANA --> APP
    THEME -.-> APP

    style INPUT fill:#1e293b,stroke:#38bdf8,color:#e2e8f0
    style CORE fill:#0f172a,stroke:#818cf8,color:#e2e8f0
    style ANALYTICS fill:#1e293b,stroke:#34d399,color:#e2e8f0
    style OUTPUT fill:#1e293b,stroke:#fb923c,color:#e2e8f0
```

---

## 2. Modelo de Dados (Relacional)

A partir da v4.0, o sistema utiliza **SQLite** com as seguintes tabelas principais:

- **`accounts`**: Armazena as fontes de dados (ex: `Nubank_2026.pdf`) vinculadas a um titular.
- **`categories`**: Catálogo de categorias com limites de orçamento vinculados.
- **`transactions`**: Tabela central com chaves estrangeiras para contas e categorias.
- **`tags`**: Sistema de etiquetagem N:N para transações específicas.

---

## 3. Localização e UI

### 3.1 Padrão Brasileiro
O sistema implementa a localização completa:
- **Números**: Milhar com `.` e Decimal com `,` (ex: `R$ 1.250,50`).
- **Datas**: Ordem cronológica BR e nomes de dias da semana em português.

### 3.2 Design System (Neon Premium)
- **Cores**: Paleta neon expandida (Mint, Coral, Cyan, Purple, Amber).
- **Layout**: Uso de **CSS Grid** para os KPI Cards, evitando sobreposições em diferentes resoluções.
- **Componentes**: Cards com `backdrop-filter` e sombras projetadas (glow) baseadas no status da métrica.

---

## 4. Detecção de Anomalias (IQRC)
O algoritmo **IQR Calibrado** ignora transações categorizadas como `Transferência`. Isso evita que pagamentos de fatura de cartão de crédito (geralmente valores altos) disparem alertas de anomalia, permitindo que o usuário foque em gastos de consumo atípicos.

---

*Documento gerado automaticamente pelo Antigravity — SIFP v4.0*
*Engenheiro Responsável: Contribuidor Open Source*
| **Gráficos** | Dois donut charts SVG com efeito neon glow (verde e coral) |
| **Watermark** | Estrela estilizada no canto inferior direito |
| **Tipografia** | Inter (Google Fonts), sans-serif |
| **Animações** | Fade-in do card de notificação, draw animation dos gráficos donut |
| **Responsivo** | Sidebar oculta em telas < 900px |

### Tecnologias

- **HTML5** semântico
- **CSS3** com custom properties, glassmorphism (`backdrop-filter`), SVG filters
- **JavaScript** vanilla para interatividade (nav, dismiss, animações)
- **Zero dependências externas** (exceto Google Fonts)

---

*Documento gerado automaticamente pelo Antigravity — SIFP v3.6*
