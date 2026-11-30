# Invoice & Overdue Payment Follow-Up Agent

An AI agent system for automating overdue invoice follow-ups using Python, FastAPI, SQLite, LangChain/LangGraph (Gemini/Groq), and a vanilla HTML/CSS/JS dashboard.

## Team Structure & Folder Ownership

| Role | Owned Folders | Responsibilities |
| :--- | :--- | :--- |
| **Core AI** | `agent/` | LLM reasoning loop, tool bindings, system prompts, business rules, and JSON trace logging. |
| **Backend / DB / Tools** | `backend/`, `data/` | FastAPI endpoints, SQLite schema, database seeding, and Pydantic-validated agent tools. |
| **Demo UI / Testing** | `frontend/`, `tests/` | 1-page demo dashboard, unit tests for tools, and agent accuracy/latency evaluation script. |
| **Architecture / Docs** | `docs/` | Problem/KPI brief, PEAS table, environment classification, edge cases, and diagrams. |

## Run the Full App

1. **Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # macOS/Linux:
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```bash
   Copy-Item .env.example .env  # Windows PowerShell
   # cp .env.example .env       # macOS/Linux
   # Add your GEMINI_API_KEY and/or GROQ_API_KEY in .env
   ```

4. **Start the API, database, agent, and dashboard together:**
   ```bash
   python -m backend.main
   ```
   Open [http://127.0.0.1:8000](http://127.0.0.1:8000). FastAPI serves the dashboard and API from one process. On first startup, an empty database is initialized and seeded with demo invoices; existing data is preserved.

   With a valid provider API key, **Run agent scan** executes the AI agent against the SQLite AR data. Without a key, it runs the built-in offline AR rules workflow. The dashboard always displays backend data; it does not simulate scans when the API is unavailable.

5. **Run tests:**
   ```bash
   python -m pytest
   ```
