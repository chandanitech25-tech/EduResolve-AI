# EduResolve AI

**Intelligent Student Support & Query Automation Platform (Multi-User RBAC Edition)**

EduResolve AI is a full-stack Python & Generative AI support automation platform built for EdTech operations. It authenticates **Students** and **Support Employees** into separate role-based workspaces, classifies incoming student queries, retrieves grounded answers from a curated Knowledge Base before generation to prevent hallucinations, automatically escalates unresolved or sensitive issues into prioritized support tickets, and provides organization-wide analytics for support operations.

> **Disclaimer:** This is an independent portfolio project built with synthetic data and is **not** an official PhysicsWallah product.

---

## Architecture

```text
                       ┌────────────────────────────────────┐
                       │         Streamlit Web UI           │
                       │  Login · Student Portal · Employee │
                       └─────────────────┬──────────────────┘
                                         │
                 ┌───────────────────────┴───────────────────────┐
                 ▼                                               ▼
┌─────────────────────────────────┐             ┌─────────────────────────────────┐
│    Auth & RBAC Layer            │             │     SupportPipeline (RAG)       │
│  • src/auth.py (bcrypt)         │             │     src/support_service.py      │
│  • src/authorization.py         │             └──┬────────────┬──────────────┬──┘
│    (Role + Ownership Guards)    │                │            │              │
└────────────────┬────────────────┘   1. Retrieve  ▼            │   3. Persist ▼
                 │                    ┌──────────────────┐      │   ┌──────────────────────┐
                 │                    │  KnowledgeBase   │      │   │ TicketService &      │
                 │                    │  TF-IDF + Cosine │      │   │ AnalyticsService     │
                 │                    └──────────────────┘      │   └──────────┬───────────┘
                 │                                              │              │
                 │                               2. Grounded    ▼              │
                 │                               ┌─────────────────────────┐   │
                 │                               │    SupportAIEngine      │   │
                 │                               │ • Gemini Interactions   │   │
                 │                               │   API (google-genai)    │   │
                 │                               │ • Anti-Hallucination    │   │
                 │                               │ • Demo Mode Fallback    │   │
                 │                               └─────────────────────────┘   │
                 │                                                             │
                 └──────────────────────────┬──────────────────────────────────┘
                                            ▼
                          ┌──────────────────────────────────┐
                          │   SQLite (data/eduresolve.db)    │
                          │  users · queries · tickets ·     │
                          │  ticket_status_history           │
                          └──────────────────────────────────┘
```

### Key Engineering & Security Design
1. **Authentication & Backend-Enforced RBAC:** Passwords are salted and hashed with `bcrypt` (`src/auth.py`). User roles (`student` or `employee`) are always resolved from the authenticated SQLite `users` record—never trusted from UI selectors. Every backend service (`TicketService`, `AnalyticsService`, `SupportPipeline`) enforces `AuthorizationError` checks on ownership, employee-only mutations, internal agent notes, and CSV exports (`src/authorization.py`).
2. **Retrieve-Before-Generate (RAG) + Anti-Hallucination Guardrails:** Every query runs through `KnowledgeBase.retrieve()` (TF-IDF cosine similarity + EdTech tag boosting over 25 synthetic FAQs). Both the Gemini system prompt and deterministic post-generation thresholds (`KB_MIN_RELEVANCE_SCORE = 0.16`, `AI_MIN_CONFIDENCE = 0.62`) block unsupported answers or fabricated citations and auto-escalate them.
3. **Official `google-genai` SDK with Structured Outputs:** Uses `client.interactions.create(...)` with configurable `GEMINI_MODEL` (defaulting to `gemini-3.5-flash-lite`) and Pydantic JSON Schema validation (`StructuredSupportOutput`).
4. **Graceful Degradation (Demo Mode):** If `GEMINI_API_KEY` is absent or an API failure/quota limit occurs, `SupportAIEngine` safely falls back to a clearly labelled **Rule-Based Demo Mode** without leaking credentials.

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Language** | Python 3.14+ |
| **Frontend UI** | Streamlit (Light SaaS theme: Navy `#0F172A`, White `#FFFFFF`, Purple `#6D28D9`) |
| **Generative AI** | Google Gemini API via official `google-genai` SDK (`gemini-3.5-flash-lite`) |
| **Authentication & Security** | `bcrypt` password hashing + backend RBAC enforcement |
| **Schema Validation** | Pydantic v2 structured JSON outputs |
| **Database** | SQLite (`data/eduresolve.db`) with parameterized queries & safe migrations |
| **Analytics & Charts** | Pandas + Plotly |
| **Testing** | `pytest` + `streamlit.testing.v1.AppTest` |

---

## User Roles & Portal Capabilities

### 1. Student Portal (`role = "student"`)
- **My Dashboard:** Personalized KPIs (`My Total Queries`, `AI Resolved`, `My Open Tickets`, `In Progress`, `Resolved Tickets`) and personal recent activity.
- **AI Support Assistant:** Natural language support queries, 5 quick-fill samples, grounded Gemini responses with FAQ citations & relevance scores, automatic ticket escalation, and locked student identity populated from the authenticated session.
- **My Support Tickets:** Read-only personal ticket queue, ticket ID search, visual progress tracker (`Open → In Progress → Resolved`), complaint details, timestamps, and **student-visible resolution updates** (internal employee notes are strictly redacted).
- **My Query History:** Logged-in student's past queries, AI answers, confidence scores, and outcomes.
- **Knowledge Base:** Read-only FAQ browser across 25 synthetic articles and live retrieval tester.

### 2. Support Employee Portal (`role = "employee"`)
- **Overview Dashboard:** Organization-wide KPIs (Total Queries, AI-Resolved Queries, Escalated Tickets, AI Resolution Rate, Open/In Progress/Resolved/Urgent Pending Tickets), Plotly charts, and recent activity.
- **Support Tickets:** Search/filter escalated tickets, inspect audit history, transition statuses (`Open → In Progress → Resolved`), add **Internal Agent Notes** (employee-only), publish **Student-Visible Resolution Updates**, record responsible employee + timestamps, and export tickets as CSV.
- **Analytics & Reports:** Category distributions, daily query & escalation trends, ticket priority & status breakdowns, and `All / Live / Synthetic Demo` data scope toggles.
- **Query History:** Full query audit table with filters (`Category`, `Outcome`, `Data Origin`) and CSV export.
- **Knowledge Base:** Full FAQ browser and retrieval diagnostics.

---

## Database Schema

`DatabaseManager` (`src/database.py`) executes idempotent `CREATE TABLE` and `ALTER TABLE` migrations automatically:

| Table | Purpose & Key Columns |
|---|---|
| **`users`** | Authenticated accounts (`id` PK, `full_name`, `email` UNIQUE, `password_hash`, `role` CHECK `('student','employee')`, `department_or_batch`, `is_active`, `is_synthetic`, `created_at`, `updated_at`). |
| **`queries`** | Student inquiries & AI responses (`id` PK, `user_id` FK → `users.id`, `student_name`, `student_email`, `query_text`, `category`, `ai_response`, `sources_json`, `confidence`, `resolved_by_ai`, `escalated`, `escalation_reason`, `engine_mode`, `is_synthetic`, `created_at`). |
| **`tickets`** | Escalated support tickets (`ticket_id` PK, `query_id` FK → `queries.id`, `user_id` FK → `users.id`, `subject`, `description`, `category`, `priority`, `status`, `escalation_reason`, `internal_notes`, `student_update`, `assigned_employee_id` FK → `users.id`, `assigned_employee_name`, `is_synthetic`, `created_at`, `updated_at`). |
| **`ticket_status_history`** | Immutable audit trail (`id` PK, `ticket_id` FK → `tickets.ticket_id`, `old_status`, `new_status`, `changed_by_user_id` FK → `users.id`, `changed_by_name`, `changed_by_role`, `internal_note`, `student_update`, `created_at`). |

### Synthetic Demo Data vs. Live Activity
- **Seeded Baseline (`is_synthetic = 1`, `engine_mode = 'synthetic_demo'`):** On first launch, 12 synthetic queries and 5 synthetic tickets are seeded and mapped to synthetic student accounts so both Student Data Isolation and Employee Analytics work out of the box without mislabelling demo entries as Gemini AI responses.
- **Live Submissions (`is_synthetic = 0`):** Queries submitted through the AI Support Assistant are stored with `engine_mode = 'gemini'` (Live AI Mode) or `'demo'` (Rule-Based Fallback) and linked directly to the authenticated user's `user_id`.

---

## Project Structure

```text
EduResolve-AI/
├── app.py                         # Streamlit entrypoint, auth gate & role-based navigation
├── data/
│   └── faqs.json                  # 25 synthetic EdTech student FAQs
├── src/
│   ├── config.py                  # .env / env var / st.secrets loader & constants
│   ├── auth.py                    # bcrypt password hashing & DB-backed authentication
│   ├── authorization.py           # Backend RBAC checks & student data redaction
│   ├── knowledge_base.py          # TF-IDF + tag-boosted FAQ retriever
│   ├── ai_engine.py               # google-genai Interactions API + Demo Mode fallback
│   ├── ticket_service.py          # Unique ticket IDs, priority rules, RBAC ticket ops
│   ├── analytics_service.py       # Role-scoped metrics, query history, CSV export
│   ├── support_service.py         # End-to-end RAG + escalation pipeline
│   ├── database.py                # SQLite schema, migrations, CRUD & demo seeding
│   └── ui/
│       ├── styles.py              # Light SaaS CSS theme & ticket progress stepper
│       ├── login.py               # Student & Support Employee login page
│       ├── student_dashboard.py   # Student personalized dashboard
│       ├── assistant.py           # Grounded AI Support Assistant
│       ├── student_tickets.py     # Student read-only ticket tracker
│       ├── student_history.py     # Student personal query history
│       ├── overview.py            # Employee Overview Dashboard
│       ├── tickets.py             # Employee ticket triage & status updates
│       ├── employee_history.py    # Employee query history & CSV export
│       ├── knowledge_base_page.py # FAQ browser & retrieval tester
│       └── analytics.py           # Employee analytics & Plotly charts
├── tests/
│   ├── test_auth_rbac.py          # Auth, RBAC isolation, E2E workflow & DB migration tests
│   ├── test_streamlit_ui_e2e.py   # Headless Streamlit AppTest UI & portal verification
│   ├── test_knowledge_base.py
│   ├── test_ticket_service.py
│   ├── test_database.py
│   └── test_pipeline.py
├── .streamlit/config.toml         # Light theme & server configuration
├── .env.example                   # Environment & demo account variable template
├── .gitignore
├── pyproject.toml                 # Pytest configuration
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

### 3. Configure environment variables & demo accounts
```bash
cp .env.example .env
```
Edit `.env` (gitignored) and configure your Gemini key and local demo credentials:
```ini
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

STUDENT_DEMO_NAME=Aarav Sharma
STUDENT_DEMO_EMAIL=student.demo@eduresolve.edu
STUDENT_DEMO_PASSWORD=your_strong_student_demo_password

EMPLOYEE_DEMO_NAME=Anjali Verma
EMPLOYEE_DEMO_EMAIL=support.demo@eduresolve.edu
EMPLOYEE_DEMO_PASSWORD=your_strong_employee_demo_password
```
> Demo accounts are only provisioned when their email and password are set via `.env`, environment variables, or Streamlit Secrets. No default passwords are hardcoded in source code.

### 4. Run automated tests
```bash
pytest -v
```

### 5. Launch locally
```bash
streamlit run app.py --server.port 8501
```
Open `http://localhost:8501` in your browser.

---

## Streamlit Community Cloud Deployment

1. Push your chosen branch to GitHub (confirming `.env` and `data/*.db` are **not** tracked).
2. In Streamlit Community Cloud (**App Settings → Secrets**), add your configuration in TOML format:
   ```toml
   GEMINI_API_KEY = "your_actual_gemini_api_key"
   GEMINI_MODEL = "gemini-3.5-flash-lite"

   STUDENT_DEMO_NAME = "Aarav Sharma"
   STUDENT_DEMO_EMAIL = "student.demo@eduresolve.edu"
   STUDENT_DEMO_PASSWORD = "your_strong_student_demo_password"

   EMPLOYEE_DEMO_NAME = "Anjali Verma"
   EMPLOYEE_DEMO_EMAIL = "support.demo@eduresolve.edu"
   EMPLOYEE_DEMO_PASSWORD = "your_strong_employee_demo_password"
   ```
3. Redeploy or reboot the app after updating Secrets.

---

## Known Limitations (Especially on Streamlit Community Cloud)

- **Ephemeral Local SQLite Persistence on Streamlit Cloud:** On Streamlit Community Cloud, container filesystems are ephemeral—`data/eduresolve.db` persists across simple browser reloads in the same running container, **but resets to the seeded baseline whenever the app sleeps, restarts, or redeploys**. Production deployments should replace `DatabaseManager` with an external managed database (e.g., PostgreSQL / Supabase / Neon).
- **Lexical Retrieval:** The Knowledge Base uses zero-dependency TF-IDF cosine similarity + tag boosting; dense embeddings (`gemini-embedding-001`) would further improve recall on heavily paraphrased or bilingual queries.
- **Demo Authentication Scope:** Designed for portfolio demonstrations with pre-provisioned synthetic demo accounts rather than self-service email-verified registration or SSO/OAuth.
