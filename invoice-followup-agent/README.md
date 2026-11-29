# Invoice & Overdue Payment Follow-Up Agent

An AI agent system for automating overdue invoice follow-ups using Python, FastAPI, SQLite, LangChain/LangGraph (Gemini/Groq), and a vanilla HTML/CSS/JS dashboard.

## Team Structure & Folder Ownership

| Role | Owned Folders | Responsibilities |
| :--- | :--- | :--- |
| **Core AI** | `agent/` | LLM reasoning loop, tool bindings, system prompts, business rules, and JSON trace logging. |
| **Backend / DB / Tools** | `backend/`, `data/` | FastAPI endpoints, SQLite schema, database seeding, and Pydantic-validated agent tools. |
| **Demo UI / Testing** | `frontend/`, `tests/` | 1-page demo dashboard, unit tests for tools, and agent accuracy/latency evaluation script. |
| **Architecture / Docs** | `docs/` | Problem/KPI brief, PEAS table, environment classification, edge cases, and diagrams. |

## Setup Commands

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
   cp .env.example .env
   # Add your GEMINI_API_KEY and/or GROQ_API_KEY in .env
   ```

4. **Seed the SQLite database:**
   ```bash
   python -m backend.seed_db
   ```

5. **Run the FastAPI server:**
   ```bash
   uvicorn backend.main:app --reload
   ```

6. **Run unit tests:**
   ```bash
   pytest
   ```
