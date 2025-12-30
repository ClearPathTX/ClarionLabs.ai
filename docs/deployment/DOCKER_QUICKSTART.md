# Docker Quick Start Guide

Get ClearPath ML Analytics running with Docker in under 5 minutes.

---

## Prerequisites

- Docker installed ([Get Docker](https://docs.docker.com/get-docker/))
- Docker Compose installed (included with Docker Desktop)
- Your `.env` file configured

---

## Quick Start (Development)

### 1. Clone Repository

```bash
git clone https://github.com/YOUR_USERNAME/clearpath-ml-analytics.git
cd clearpath-ml-analytics
```

### 2. Configure Environment

```bash
# Copy example environment file
cp .env.example .env

# Edit with your values
nano .env  # or use your favorite editor
```

**Required values:**
- `POSTGRES_PASSWORD` - Your AWS RDS password
- `APP_DB_PASSWORD` - Your AWS RDS password
- `ANTHROPIC_API_KEY` - Your Claude API key

### 3. Start Services

```bash
# Build and start all services
docker-compose up -d

# View logs
docker-compose logs -f
```

### 4. Access Application

- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs
- **Frontend**: http://localhost:3000
- **Health Check**: http://localhost:8000/health

---

## Production Deployment

### 1. Configure Production Environment

```bash
# Use production docker-compose
cp .env.example .env
nano .env

# Set these for production:
ENVIRONMENT=production
ALLOWED_ORIGINS=https://yourdomain.com
SECRET_KEY=$(openssl rand -hex 32)
```

### 2. Start Production Services

```bash
# Build and start with production config
docker-compose -f docker-compose.prod.yml up -d --build

# Run database migrations
docker-compose -f docker-compose.prod.yml exec backend alembic upgrade head

# Check status
docker-compose -f docker-compose.prod.yml ps
```

---

## Docker Commands Cheat Sheet

### Service Management

```bash
# Start all services
docker-compose up -d

# Stop all services
docker-compose down

# Restart a service
docker-compose restart backend

# Rebuild and restart
docker-compose up -d --build

# View running containers
docker-compose ps
```

### Logs

```bash
# View all logs
docker-compose logs -f

# View specific service logs
docker-compose logs -f backend

# View last 100 lines
docker-compose logs --tail=100 backend
```

### Execute Commands

```bash
# Run command in container
docker-compose exec backend python scripts/create_test_user.py

# Open bash shell in container
docker-compose exec backend bash

# Run database migrations
docker-compose exec backend alembic upgrade head

# Check Python version
docker-compose exec backend python --version
```

### Cleanup

```bash
# Stop and remove containers
docker-compose down

# Remove volumes (WARNING: deletes data)
docker-compose down -v

# Remove all unused images
docker image prune -a

# Remove all unused volumes
docker volume prune
```

---

## Service Architecture

```
┌─────────────────────────────────────────┐
│         Nginx Reverse Proxy             │
│         (Port 80/443)                   │
└─────────────────┬───────────────────────┘
                  │
    ┌─────────────┼─────────────┐
    │             │             │
    ▼             ▼             ▼
┌────────┐  ┌──────────┐  ┌──────────┐
│Frontend│  │ Backend  │  │  Redis   │
│ :3000  │  │  :8000   │  │  :6379   │
│ React  │  │ FastAPI  │  │          │
└────────┘  └─────┬────┘  └────┬─────┘
                  │            │
                  └────────────┤
                               │
                          ┌────▼─────┐
                          │  Celery  │
                          │  Worker  │
                          └──────────┘
                               │
                          ┌────▼─────┐
                          │   AWS    │
                          │   RDS    │
                          │PostgreSQL│
                          └──────────┘
```

---

## Environment Variables

### Required

| Variable | Description | Example |
|----------|-------------|---------|
| `POSTGRES_PASSWORD` | Marketing DB password | `your-password` |
| `APP_DB_PASSWORD` | Application DB password | `your-password` |
| `ANTHROPIC_API_KEY` | Claude API key | `sk-ant-...` |

### Optional

| Variable | Description | Default |
|----------|-------------|---------|
| `ALLOWED_ORIGINS` | CORS allowed origins | `http://localhost:3000` |
| `SECRET_KEY` | JWT secret key | Generate new for prod |
| `ENVIRONMENT` | Environment name | `development` |

---

## Troubleshooting

### Port Already in Use

```bash
# Find process using port 8000
lsof -i :8000

# Kill process
kill -9 <PID>

# Or use different port
docker-compose up -d --scale backend=0
docker-compose run -p 8001:8000 backend
```

### Database Connection Failed

```bash
# Check if containers can reach AWS RDS
docker-compose exec backend ping clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com

# Test database connection
docker-compose exec backend python -c "
from app.db.session import get_marketing_db
db = next(get_marketing_db())
print('Connected!')
"
```

### Container Keeps Restarting

```bash
# View logs
docker-compose logs backend

# Check health
docker-compose ps

# Inspect container
docker inspect clearpath-backend
```

### Out of Memory

```bash
# Check memory usage
docker stats

# Restart services
docker-compose restart

# Increase Docker memory
# Docker Desktop → Settings → Resources → Memory → 4GB+
```

---

## Development Tips

### Live Code Reloading

For development with live reloading:

```bash
# Override docker-compose for development
docker-compose up -d
docker-compose stop backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Database Migrations

```bash
# Create new migration
docker-compose exec backend alembic revision --autogenerate -m "Add new table"

# Apply migrations
docker-compose exec backend alembic upgrade head

# Rollback last migration
docker-compose exec backend alembic downgrade -1
```

### Testing

```bash
# Run tests in container
docker-compose exec backend pytest Test/ -v

# Run with coverage
docker-compose exec backend pytest Test/ --cov=app --cov-report=html

# Open coverage report
open htmlcov/index.html
```

---

## Production Checklist

Before deploying to production:

- [ ] Update `SECRET_KEY` (generate new)
- [ ] Set `ENVIRONMENT=production`
- [ ] Configure `ALLOWED_ORIGINS` to your domain
- [ ] Use strong passwords for Redis
- [ ] Enable HTTPS/SSL
- [ ] Set up automated backups
- [ ] Configure monitoring
- [ ] Test health check endpoint
- [ ] Run security scan
- [ ] Load test application

---

## Additional Resources

- [Production Deployment Guide](./PRODUCTION_DEPLOYMENT_GUIDE.md)
- [Database Setup Guide](./DATABASE_SETUP_GUIDE.md)
- [API Documentation](http://localhost:8000/docs)
- [Docker Documentation](https://docs.docker.com/)

---

**Need Help?** Open an issue on GitHub or check the logs with `docker-compose logs -f`
