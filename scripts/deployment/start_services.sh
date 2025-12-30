#!/bin/bash

# ClearPath ML Analytics - Start Services Script
# This script starts both FastAPI and Celery worker

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}=== ClearPath ML Analytics - Starting Services ===${NC}"

# Set PostgreSQL path
export PATH="/opt/homebrew/opt/postgresql@15/bin:$PATH"

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$SCRIPT_DIR"

cd "$PROJECT_DIR"

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo -e "${RED}Error: Virtual environment not found. Please create it first:${NC}"
    echo "  python3 -m venv venv"
    echo "  source venv/bin/activate"
    echo "  pip install -e ."
    exit 1
fi

# Check if Redis is running
if ! redis-cli ping > /dev/null 2>&1; then
    echo -e "${RED}Error: Redis is not running. Starting Redis...${NC}"
    brew services start redis
    sleep 2
fi

# Create logs directory
mkdir -p logs

# Kill any existing processes on port 8000
echo -e "${BLUE}Checking for existing processes...${NC}"
lsof -ti:8000 | xargs kill -9 2>/dev/null

# Stop any existing Celery workers
pkill -f "celery.*ml_analytics" 2>/dev/null

echo -e "${GREEN}✓ Cleaned up existing processes${NC}"

# Start FastAPI in background
echo -e "${BLUE}Starting FastAPI server...${NC}"
venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 > logs/fastapi.log 2>&1 &
FASTAPI_PID=$!
echo -e "${GREEN}✓ FastAPI started (PID: $FASTAPI_PID)${NC}"

# Wait a moment for FastAPI to start
sleep 2

# Start Celery worker in background
echo -e "${BLUE}Starting Celery worker...${NC}"
venv/bin/celery -A app.core.task_manager worker --loglevel=info --pool=solo > logs/celery.log 2>&1 &
CELERY_PID=$!
echo -e "${GREEN}✓ Celery worker started (PID: $CELERY_PID)${NC}"

echo ""
echo -e "${GREEN}=== Services Started Successfully ===${NC}"
echo -e "${BLUE}FastAPI:${NC} http://127.0.0.1:8000"
echo -e "${BLUE}API Docs:${NC} http://127.0.0.1:8000/docs"
echo -e "${BLUE}Health Check:${NC} http://127.0.0.1:8000/health"
echo ""
echo -e "${BLUE}Logs:${NC}"
echo "  FastAPI: tail -f logs/fastapi.log"
echo "  Celery: tail -f logs/celery.log"
echo ""
echo -e "${BLUE}To stop services:${NC} ./scripts/stop_services.sh"
