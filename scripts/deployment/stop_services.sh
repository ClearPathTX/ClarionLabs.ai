#!/bin/bash

# ClearPath ML Analytics - Stop Services Script

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}=== Stopping ClearPath ML Analytics Services ===${NC}"

# Stop FastAPI (running on port 8000)
echo -e "${BLUE}Stopping FastAPI...${NC}"
lsof -ti:8000 | xargs kill -9 2>/dev/null
if [ $? -eq 0 ]; then
    echo -e "${GREEN}✓ FastAPI stopped${NC}"
else
    echo -e "${RED}No FastAPI process found${NC}"
fi

# Stop Celery worker
echo -e "${BLUE}Stopping Celery worker...${NC}"
pkill -f "celery.*ml_analytics"
if [ $? -eq 0 ]; then
    echo -e "${GREEN}✓ Celery worker stopped${NC}"
else
    echo -e "${RED}No Celery worker found${NC}"
fi

echo ""
echo -e "${GREEN}=== All services stopped ===${NC}"
