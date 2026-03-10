# ClearPath ML Analytics - Local Development Setup

Complete guide to running ClearPath ML Analytics locally on your machine.

---

## Prerequisites

### System Requirements

- **macOS** (Intel or Apple Silicon) or **Linux**
- **8GB+ RAM** (16GB recommended for ML models)
- **10GB+ disk space**

### Required Software

- **Python 3.11+**
  ```bash
  python3 --version  # Should be 3.11 or higher
  ```

- **Node.js 18+**
  ```bash
  node --version  # Should be 18+
  npm --version
  ```

- **Docker & Docker Compose** (optional, for containerized setup)
  ```bash
  docker --version
  docker-compose --version
  ```

- **PostgreSQL 14+** (for local database)
  ```bash
  brew install postgresql
  brew services start postgresql
  ```

- **Redis 7+** (for task queue)
  ```bash
  brew install redis
  brew services start redis
  ```

---

## Quick Start (Docker Recommended)

### 1. Clone Repository

```bash
git clone <your-repo-url>
cd clearpath-ml-analytics
```

### 2. Set Up Environment

```bash
# Copy environment template
cp .env.example .env

# Edit .env with your credentials
nano .env
```

**Required env variables:**
```bash
# Database (Marketing Data)
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_NAME=clarion_postgres
DATABASE_USER=postgres
DATABASE_PASSWORD=your_password

# Database (Application Data)
APP_DATABASE_HOST=localhost
APP_DATABASE_PORT=5432
APP_DATABASE_NAME=clearpath_app_db
APP_DATABASE_USER=postgres
APP_DATABASE_PASSWORD=your_password

# API Keys
ANTHROPIC_API_KEY=sk-ant-api03-...

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_PASSWORD=

# App Settings
SECRET_KEY=your-secret-key-here
ALLOWED_ORIGINS=http://localhost:3000,http://localhost:3001,http://localhost:8000
```

### 3. Start Services with Docker

```bash
# Start all services (Redis, PostgreSQL, Backend, Frontend, Celery)
docker-compose up -d

# Check status
docker-compose ps

# View logs
docker-compose logs -f
```

**Services:**
- Frontend: http://localhost:3001
- Backend: http://localhost:8000
- API Docs: http://localhost:8000/docs

### 4. Create Admin User

```bash
docker-compose exec backend python scripts/create_test_user.py
```

Or manually:
```bash
docker-compose exec backend python << 'EOF'
from app.db.session import get_app_db
from app.models.sqlalchemy_models import User
from app.core.security import get_password_hash

db = next(get_app_db())
user = User(
    email='admin@test.com',
    full_name='Admin User',
    hashed_password=get_password_hash('test123'),
    is_active=True,
    role='admin'
)
db.add(user)
db.commit()
print('✅ Admin user created!')
EOF
```

### 5. Access Application

```
Frontend: http://localhost:3001
Login: admin@test.com / test123
API Docs: http://localhost:8000/docs
```

---

## Local Development (Without Docker)

### 1. Set Up Python Environment

```bash
# Create virtual environment
python3 -m venv venv

# Activate
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Set Up Databases

**PostgreSQL Setup:**

```bash
# Create databases
createdb clarion_postgres
createdb clearpath_app_db

# Verify
psql -l | grep clearpath
```

**Run Migrations:**

```bash
# Set PYTHONPATH
export PYTHONPATH="${PYTHONPATH}:$(pwd)"

# Run migrations
alembic upgrade head
```

### 3. Start Backend

```bash
# Terminal 1: Backend API
source venv/bin/activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Output:**
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete
```

### 4. Start Frontend

```bash
# Terminal 2: Frontend
cd Front_End_UI/clearpath-ui
npm install  # First time only
npm run dev
```

**Output:**
```
VITE v5.0.0  ready in 123 ms

➜  Local:   http://localhost:5173/
➜  press h to show help
```

### 5. Start Celery (Optional)

```bash
# Terminal 3: Celery Worker
source venv/bin/activate
celery -A app.core.task_manager worker --loglevel=info
```

### 6. Create Test User

```bash
# Terminal 4: Setup
source venv/bin/activate
python scripts/create_test_user.py
```

---

## Common Development Tasks

### Running Tests

```bash
# Run all tests
pytest tests/

# Run specific test file
pytest tests/test_ai_query.py -v

# Run with coverage
pytest tests/ --cov=app --cov-report=html
```

### Running Migrations

```bash
# Create new migration
alembic revision --autogenerate -m "Description of changes"

# Apply migrations
alembic upgrade head

# Check current migration
alembic current

# Rollback
alembic downgrade -1
```

### Database Exploration

```bash
# Connect to marketing database
psql -U postgres -d clarion_postgres

# Example queries
SELECT * FROM ad_group_performance LIMIT 10;
SELECT COUNT(*) FROM crm_enhancement;

# Exit
\q
```

### Debugging

**Enable Debug Logging:**

```bash
# In .env
LOG_LEVEL=DEBUG

# In code
import logging
logging.basicConfig(level=logging.DEBUG)
```

**View Backend Logs:**

```bash
# Docker
docker-compose logs -f backend

# Local
# Check console output from uvicorn
```

**VSCode Debugging:**

```json
// .vscode/launch.json
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "FastAPI",
            "type": "python",
            "request": "launch",
            "module": "uvicorn",
            "args": ["app.main:app", "--reload"],
            "jinja": true,
            "cwd": "${workspaceFolder}"
        }
    ]
}
```

---

## Troubleshooting

### Issue: "Connection refused" - PostgreSQL

**Error:**
```
psycopg2.OperationalError: could not connect to server
```

**Solution:**
```bash
# Start PostgreSQL
brew services start postgresql

# Or for manual setup
pg_ctl -D /usr/local/var/postgres start

# Test connection
psql -U postgres
```

### Issue: "Connection refused" - Redis

**Error:**
```
ConnectionError: Error 61 connecting to localhost:6379
```

**Solution:**
```bash
# Start Redis
brew services start redis

# Or manually
redis-server
```

### Issue: "Port already in use"

**Error:**
```
Address already in use
```

**Solution:**
```bash
# Find process using port
lsof -i :8000
lsof -i :5173

# Kill process
kill -9 <PID>

# Or use different port
uvicorn app.main:app --port 8001
```

### Issue: "ModuleNotFoundError"

**Error:**
```
ModuleNotFoundError: No module named 'app'
```

**Solution:**
```bash
# Set PYTHONPATH
export PYTHONPATH="${PYTHONPATH}:$(pwd)"

# Or from project root
cd /path/to/clearpath-ml-analytics
python -c "import app"
```

### Issue: Frontend won't connect to backend

**Error:**
```
CORS policy: No 'Access-Control-Allow-Origin' header
```

**Solution:**
```bash
# Check ALLOWED_ORIGINS in .env
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:3000,http://localhost:8000

# Restart backend
# Ctrl+C to stop, then restart uvicorn
```

### Issue: Migrations fail

**Error:**
```
alembic.util.exc.CommandError: Can't find database
```

**Solution:**
```bash
# Create databases first
createdb clarion_postgres
createdb clearpath_app_db

# Then run migrations
alembic upgrade head
```

---

## Development Workflow

### 1. Start Services

```bash
# Option A: Docker (Recommended)
docker-compose up -d
docker-compose logs -f

# Option B: Manual terminals
# Terminal 1: Backend
source venv/bin/activate
uvicorn app.main:app --reload

# Terminal 2: Frontend
cd Front_End_UI/clearpath-ui
npm run dev

# Terminal 3: Redis/Celery (if needed)
redis-server
celery -A app.core.task_manager worker
```

### 2. Make Code Changes

**Backend:**
```python
# Edit app/routes/llm_api.py
# Changes auto-reload with uvicorn --reload
```

**Frontend:**
```typescript
// Edit Front_End_UI/clearpath-ui/src/pages/Analyst.tsx
// Changes hot-reload with npm run dev
```

### 3. Test Changes

```bash
# Backend tests
pytest tests/test_ai_query.py -v

# Frontend (manual testing recommended for UI)
# Visit http://localhost:5173
```

### 4. Check Logs

```bash
# Docker
docker-compose logs -f backend
docker-compose logs -f frontend

# Local terminals
# Watch console output in respective terminals
```

### 5. Commit & Push

```bash
git add .
git commit -m "Description of changes"
git push origin main
```

---

## Performance Tips

1. **Use Docker for databases** - Faster than installing locally
2. **Enable incremental rebuild** - npm run dev handles this
3. **Use --reload flag** - uvicorn auto-reloads on code changes
4. **Database indexing** - Already configured in migrations
5. **Redis caching** - Improves API response times

---

## Useful Commands Summary

```bash
# Docker
docker-compose up -d              # Start all services
docker-compose down               # Stop all services
docker-compose ps                 # Check status
docker-compose logs -f backend    # View backend logs
docker-compose exec backend bash  # SSH into container

# Backend
source venv/bin/activate          # Activate Python env
pip install -r requirements.txt   # Install dependencies
alembic upgrade head              # Run migrations
pytest tests/                     # Run tests
uvicorn app.main:app --reload    # Start dev server

# Frontend
npm install                        # Install dependencies
npm run dev                        # Start dev server
npm run build                      # Build production bundle
npm run preview                    # Preview build

# Database
psql -U postgres -d clarion_postgres  # Connect to DB
\dt                                    # List tables
\d table_name                          # Show table schema
\q                                     # Exit psql

# Redis
redis-cli                          # Connect to Redis
PING                               # Test connection
KEYS *                             # List all keys
FLUSHALL                           # Clear all data
```

---

## Next Steps

1. ✅ Set up local environment (this guide)
2. ✅ Start services
3. ✅ Create test user
4. ✅ Test API endpoints at http://localhost:8000/docs
5. ✅ Test frontend at http://localhost:5173
6. 📖 Read [README.md](../README.md) for feature overview
7. 📖 Read [PROJECT_MAP.md](../PROJECT_MAP.md) for architecture
8. 🚀 Start contributing!

---

**Last Updated:** December 8, 2025
**Status:** Ready for Local Development
**Version:** 1.0

