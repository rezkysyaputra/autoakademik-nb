# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Local Development (Python)
- **Install dependencies**: `pip install -r requirements.txt`
- **Train ML models**: `python scripts/train_models.py`
- **Seed custom letter template**: `python scripts/seed_surat_template.py`
- **Run dev server**: `python -m uvicorn app.main:app --reload --port 8000`
- **Run verification/tests**: `python scripts/test_app.py`

### Docker Deployment
- **Start full stack (WAHA, n8n, FastAPI, MySQL)**: `docker-compose up -d --build`
- **Stop containers**: `docker-compose down`

## Architecture & Code Structure

AutoAkademik-NB is an academic service automation system driven by WhatsApp bot interactions, a 2-Stage Naive Bayes NLP intent classifier, and a web dashboard.

### Core Components
- **`app/main.py`**: FastAPI application entry point, mounts static assets, includes routers, and handles startup table creation and database seeding.
- **`app/routers/`**:
  - `api.py`: External REST API endpoints used by n8n workflow for intent prediction (`/api/v1/predict/model-1`, `/api/v1/predict/model-2`) and PDF generation (`/api/v1/surat/generate-pdf`).
  - `auth.py`: Session-based authentication & route protection for Web UI logins.
  - `admin.py`: Administrator management dashboard routes (view/update student profiles, handle data correction requests).
  - `mahasiswa.py`: Student self-service dashboard routes.
- **`app/ml_service.py`**: Lazy-loads pre-trained Naive Bayes models (`models/*.pkl`) to perform 2-stage intent classification on student WhatsApp messages.
- **`app/pdf_generator.py`**: Generates the 4 built-in academic certificate PDFs using ReportLab saved into `app/static/surat/`.
- **`app/surat_service.py`**: Renders custom letter templates (placeholder substitution + escaping) and builds PDFs into the private `storage/surat_custom/` folder.
- **`app/surat_seed.py`**: Seeds the built-in `BEBAS_AKADEMIK` custom letter template (also called on startup).
- **`app/database.py`**: SQLAlchemy connection setup connecting directly to the MySQL database container.
- **`scripts/train_models.py`**: Trains two Multinomial Naive Bayes classifiers using datasets in `models/` and exports joblib `.pkl` model and vectorizer files.
- **`n8n_workflow.json`**: n8n workflow definition orchestrating incoming WhatsApp events from WAHA, managing state machine flow in DB, calling FastAPI endpoints, and returning automated replies/documents.
