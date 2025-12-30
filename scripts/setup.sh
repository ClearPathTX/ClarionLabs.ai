#!/bin/bash

# ClearPath ML Analytics - Initial Setup Script

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${BLUE}=== ClearPath ML Analytics - Setup ===${NC}\n"

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_DIR"

# Check Python version
echo -e "${BLUE}Checking Python version...${NC}"
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}' | cut -d. -f1,2)
REQUIRED_VERSION="3.11"

if (( $(echo "$PYTHON_VERSION < $REQUIRED_VERSION" | bc -l) )); then
    echo -e "${RED}✗ Python $REQUIRED_VERSION+ required (found $PYTHON_VERSION)${NC}"
    exit 1
else
    echo -e "${GREEN}✓ Python $PYTHON_VERSION${NC}"
fi

# Check if venv exists
if [ -d "venv" ]; then
    echo -e "${YELLOW}! Virtual environment already exists${NC}"
    read -p "Recreate it? (y/N): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        rm -rf venv
        echo -e "${BLUE}Creating virtual environment...${NC}"
        python3 -m venv venv
    fi
else
    echo -e "${BLUE}Creating virtual environment...${NC}"
    python3 -m venv venv
fi

echo -e "${GREEN}✓ Virtual environment ready${NC}"

# Activate venv and install dependencies
echo -e "\n${BLUE}Installing dependencies...${NC}"
source venv/bin/activate

# Upgrade pip
pip install --upgrade pip > /dev/null 2>&1

# Install project
pip install -e . 2>&1 | grep -v "already satisfied"

echo -e "${GREEN}✓ Dependencies installed${NC}"

# Check Redis
echo -e "\n${BLUE}Checking Redis...${NC}"
if redis-cli ping > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Redis is running${NC}"
else
    echo -e "${YELLOW}! Redis is not running${NC}"
    echo -e "  Start with: ${BLUE}brew services start redis${NC}"
fi

# Check PostgreSQL client
echo -e "\n${BLUE}Checking PostgreSQL client...${NC}"
if command -v psql &> /dev/null; then
    echo -e "${GREEN}✓ PostgreSQL client installed${NC}"
else
    echo -e "${YELLOW}! PostgreSQL client not found${NC}"
    echo -e "  Install with: ${BLUE}brew install postgresql@15${NC}"
fi

# Test database connection
echo -e "\n${BLUE}Testing AWS database connection...${NC}"
export PATH="/opt/homebrew/opt/postgresql@15/bin:$PATH"
if PGPASSWORD=ClearPath2025 psql -h google-ads-warehouse.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com -U ClearPathGoogleA -d google_ads_warehouse -c "SELECT 1;" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Database connection successful${NC}"
else
    echo -e "${RED}✗ Database connection failed${NC}"
    echo -e "  Check your network connection and AWS credentials"
fi

# Create logs directory
mkdir -p logs
echo -e "${GREEN}✓ Logs directory created${NC}"

# Setup complete
echo -e "\n${GREEN}=== Setup Complete! ===${NC}\n"

echo -e "${BLUE}Next steps:${NC}"
echo -e "1. Start services: ${GREEN}./scripts/start_services.sh${NC}"
echo -e "2. Open API docs: ${GREEN}http://127.0.0.1:8000/docs${NC}"
echo -e "3. Read the guide: ${GREEN}cat QUICKSTART.md${NC}\n"

echo -e "${BLUE}To activate the environment manually:${NC}"
echo -e "  ${GREEN}source venv/bin/activate${NC}\n"
