# EduResolve AI

**Intelligent Student Support & Query Automation System**

EduResolve AI is a full-stack Python & Generative AI support automation platform built for EdTech operations. It classifies incoming student support queries, retrieves grounded answers from a curated Knowledge Base before generation to prevent hallucinations, automatically escalates unresolved or sensitive issues into prioritized support tickets, and exposes operational analytics in a modern SaaS dashboard.

> **Disclaimer:** This is an independent portfolio project built with synthetic data and is **not** an official PhysicsWallah product.

---

## Architecture

```
                         ┌───────────────────────────┐
                         │     Streamlit SaaS UI     │
                         │  Overview · Assistant     │
                         │  Tickets · KB · Analytics │
                         └─────────────┬─────────────┘
                                       │
                                       ▼
                         ┌───────────────────────────┐
                         │   SupportPipeline (RAG)   │
                         │   src/support_service.py  │
                         └──┬──────────┬──────────┬──┘
                            │          │          │
          1. Retrieve FAQs  │          │          │ 3. Persist & Escalate
                            ▼          │          ▼
            ┌───────────────────┐      │     ┌──────────────────────┐
            │  KnowledgeBase    │      │     │ TicketService &      │
            │  TF-IDF + Tag     │      │     │ DatabaseManager      │
            │  Cosine Retriever │      │     │ (SQLite)             │
            └───────────────────┘      │     └──────────────────────┘
                                       │
                        2. Grounded Generation
                                       ▼
                     ┌───────────────────────────────────┐
                     │        SupportAIEngine            │
                     │  • Gemini Interactions API        │
                     │    (google-genai, Structured JSON)│
                     │  • Anti-Hallucination Guardrails  │
                     │  • Rule-Based Demo Mode Fallback  │
                     └───────────────────────────────────┘
```

### Key Design Decisions
1. **Retrieve-Before-Generate (RAG) + Anti-Hallucination Guardrails:** Every query first runs through `KnowledgeBase.retrieve()` (TF-IDF cosine similarity + EdTech tag/phrase boosting over 25 synthetic FAQs). Both the LLM prompt and deterministic post-generation guardrails block unsupported answers when relevance or confidence is below threshold (`KB_MIN_RELEVANCE_SCORE = 0.16`, `AI_MIN_CONFIDENCE = 0.62`).
2. **Official `google-genai` SDK with Structured Outputs:** Uses `client.interactions.create(...)` with configurable `GEMINI_MODEL` (defaulting to `gemini-3.5-flash-lite`) and a Pydantic JSON Schema (`StructuredSupportOutput`) so category, confidence, citations, and escalation flags are strongly typed.
3. **Graceful Degradation (Demo Mode):** When `GEMINI_API_KEY` is missing or an API call fails, the engine switches automatically to a clearly labelled **Rule-Based Demo Mode** so every workflow (classification, FAQ retrieval, escalation, ticket lifecycle, analytics) remains 100% functional.
4. **Intelligent Escalation Engine:** Queries requesting human intervention, involving payment reconciliation/double charges, account suspensions, or falling outside KB coverage automatically generate unique collision-checked ticket IDs (`EDU-YYMMDD-XXXX`) with priority scoring (`Low`, `Medium`, `High`, `Urgent`).

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Language** | Python 3.14+ |
| **Frontend UI** | Streamlit (custom Light SaaS theme: Navy, White & Purple) |
| **Generative AI** | Google Gemini API via official `google-genai` SDK (`client.interactions.create`, `gemini-3.5-flash-lite`) |
| **Schema Validation** | Pydantic v2 structured JSON outputs |
| **Database** | SQLite (`data/eduresolve.db`) |
| **Analytics & Charts** | Pandas + Plotly |
| **Configuration & Testing** | `python-dotenv`, `pytest` |

---

## Core Features

- **AI Student Support Assistant:** Natural language submission, automatic 6-way classification (`Academic`, `Technical`, `Payment`, `Account`, `Course`, `Other`), cited Knowledge Base sources, confidence indicator, and instant escalation feedback.
- **Knowledge Base (25 Synthetic FAQs):** Searchable repository across all 6 support categories plus a live retrieval score tester.
- **Support Ticket Management:** Search and multi-filter queue (`Status`, `Category`, `Priority`), inline status transitions (`Open` → `In Progress` → `Resolved`) with agent resolution notes, and CSV export.
- **Analytics Dashboard:** Live KPI cards, interactive Plotly visualizations (category breakdown, daily AI-resolved vs escalated trends, priority-status matrix), filterable query history (`All`, `Live Only`, `Synthetic Demo Only`), and one-click CSV export.
- **Persistent SQLite Storage:** Relational `queries` and `tickets` tables with automatic synthetic demo seeding on first launch.

### Synthetic Demo Data vs. Live AI Activity

To ensure transparent reporting on dashboards and in exports:
- **Seeded Baseline (`is_synthetic = 1`, `engine_mode = 'synthetic_demo'`):** On first launch with an empty database, `DatabaseManager.seed_demo_data_if_empty()` inserts 12 synthetic historical queries and 5 sample tickets (`TKT-240101`–`TKT-240105`). These are clearly badged as **Synthetic Demo** on Overview and Analytics and are never labelled as Gemini AI responses.
- **Live Student Queries (`is_synthetic = 0`):** Queries submitted through the **AI Support Assistant** are tagged as **Live** with their actual execution engine (`Live Gemini AI` when `GEMINI_API_KEY` is active, or `Rule-Based Demo` if running in fallback mode).

---

## Project Structure

```text
EduResolve-AI/
├── app.py                        # Streamlit entrypoint & sidebar navigation
├── data/
│   └── faqs.json                 # 25 realistic synthetic EdTech student FAQs
├── src/
│   ├── config.py                 # Env loading, thresholds, and AppConfig
│   ├── knowledge_base.py         # Pure-Python TF-IDF + tag-boosted retriever
│   ├── ai_engine.py              # google-genai Interactions API + Demo Mode
│   ├── ticket_service.py         # Ticket ID generator, priority rules, status updates
│   ├── support_service.py        # End-to-end query orchestration pipeline
│   ├── database.py               # SQLite schema, CRUD, metrics, and demo seeding
│   └── ui/
│       ├── styles.py             # Light SaaS CSS theme (Navy, White, Purple)
│       ├── overview.py           # Overview KPIs & summary charts
│       ├── assistant.py          # AI Support Assistant page
│       ├── tickets.py            # Support Tickets triage & status management
│       ├── knowledge_base_page.py# FAQ browser & retrieval tester
│       └── analytics.py          # Analytics charts & CSV export
├── tests/
│   ├── test_knowledge_base.py
│   ├── test_ticket_service.py
│   ├── test_database.py
│   └── test_pipeline.py
├── .streamlit/config.toml        # Light theme & server configuration
├── .env.example                  # Environment variable template
├── .gitignore
├── pyproject.toml                # Pytest configuration
├── requirements.txt
└── README.md
```

---

## Local Setup & Execution

### 1. Create and activate a virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure environment variables (Optional for Demo Mode, Required for Live Gemini AI)
```bash
cp .env.example .env
```
Edit `.env` and set your Google Gemini API key:
```ini
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```
> If `GEMINI_API_KEY` is omitted or left as the placeholder, EduResolve AI runs safely in **Demo Mode (Rule-Based)**.

### 4. Run the test suite
```bash
pytest -v
```

### 5. Launch the Streamlit application
```bash
streamlit run app.py --server.port 8501
```
Open `http://localhost:8501` in your browser.

---

## Known Limitations & Future Improvements

- **Lexical Retrieval:** The current Knowledge Base uses a fast, zero-dependency TF-IDF + tag-boosted retriever; migrating to dense vector embeddings (`gemini-embedding-001`) would improve semantic recall on heavily paraphrased or multilingual (Hinglish) queries.
- **Single-Node SQLite:** Suitable for portfolio demonstrations and small teams; production scale would swap `DatabaseManager` for PostgreSQL with connection pooling.
- **Authentication & RBAC:** Student and support-agent views share one workspace for demo convenience; production deployments should enforce role-based access control.
- **Synthetic Data:** All seeded query histories and FAQs are synthetic representations created for demonstration.
