* PostgreSQL - Store manuscript metadata, detected issues, corrections and versions
* Redis - Background audit jobs and caching
* Local file storage - Store original and revised manuscripts
* MinIO / S3 - Object storage for manuscripts
* pgvector - Semantic retrieval for AI analysis
* GROBID - Scientific manuscript parsing
* LLM API - Contextual scientific reasoning
* Payment gateway - Subscriptions and payments



#### **Commands:**

docker compose up -d

docker compose down



***RUNS THE BACKEND***

docker compose up -d --wait

.\\.venv\\Scripts\\alembic.exe upgrade head

.\\.venv\\Scripts\\uvicorn.exe manuproof.main:app --app-dir services/api --host 127.0.0.1 --port 8000 --no-access-log



***RUNS THE PARSING WORKER***

.\\.venv\\Scripts\\python.exe -m manuproof.parsing.worker



***RUNS THE WEBSITE***

cd apps/web

npm run dev



#### **Files and introductions**

* `compose.yaml` = Runs PostgreSQL and Redis containers
* `.env` = Stores actual passwords and private configuration
* `.env.example` = Shareable configuration template
* `.gitignore`	= Prevents sensitive files from entering Git
* `pyproject.toml` = Python dependencies and project configuration
* `database.py` = Database connections and sessions
* `models.py` = Database table definitions and relationships
* `alembic.ini` = Alembic configuration
* `migrations/env.py` = Connects Alembic to the database models
* `migrations/versions/` = Database schema change history
* `README.md` = Project setup instructions
* `IMPLEMENTATION\\\\\\\_PLAN.md` = Future development roadmap
* `test\\\\\\\_database\\\\\\\_integration.py` = Automated database tests

