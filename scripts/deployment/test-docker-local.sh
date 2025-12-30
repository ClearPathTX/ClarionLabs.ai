#!/bin/bash
# ClearPath Docker Local Test Script

set -e  # Exit on error

echo "🚀 ClearPath Docker Local Test"
echo "=============================="
echo ""

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if Docker is running
echo "1️⃣  Checking Docker..."
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}❌ Docker is not running!${NC}"
    echo "   Please start Docker Desktop and try again."
    exit 1
fi
echo -e "${GREEN}✅ Docker is running${NC}"
echo ""

# Check .env file
echo "2️⃣  Checking .env file..."
if [ ! -f .env ]; then
    echo -e "${RED}❌ .env file not found!${NC}"
    exit 1
fi
echo -e "${GREEN}✅ .env file exists${NC}"
echo ""

# Stop any existing containers
echo "3️⃣  Stopping any existing containers..."
docker-compose down 2>/dev/null || true
echo -e "${GREEN}✅ Cleaned up${NC}"
echo ""

# Build images
echo "4️⃣  Building Docker images (this may take 3-5 minutes)..."
echo -e "${YELLOW}⏳ Building backend...${NC}"
docker-compose build backend
echo -e "${YELLOW}⏳ Building celery...${NC}"
docker-compose build celery
echo -e "${YELLOW}⏳ Building frontend...${NC}"
docker-compose build frontend
echo -e "${GREEN}✅ All images built successfully${NC}"
echo ""

# Start services
echo "5️⃣  Starting all services..."
docker-compose up -d
echo -e "${GREEN}✅ Services started${NC}"
echo ""

# Wait for services to be ready
echo "6️⃣  Waiting for services to be ready (30 seconds)..."
for i in {1..30}; do
    echo -n "."
    sleep 1
done
echo ""
echo -e "${GREEN}✅ Services should be ready${NC}"
echo ""

# Check service status
echo "7️⃣  Checking service status..."
docker-compose ps
echo ""

# Test health endpoint
echo "8️⃣  Testing health check endpoint..."
sleep 5
if curl -f http://localhost:8000/health -s > /dev/null; then
    echo -e "${GREEN}✅ Health check passed!${NC}"
    echo ""
    echo "📊 Health response:"
    curl -s http://localhost:8000/health | python3 -m json.tool
else
    echo -e "${RED}❌ Health check failed${NC}"
    echo "   Checking logs..."
    docker-compose logs --tail=50 backend
    exit 1
fi
echo ""

# Show URLs
echo "🎉 SUCCESS! ClearPath is running locally!"
echo "=========================================="
echo ""
echo "📍 Access your application:"
echo "   Backend API:    http://localhost:8000"
echo "   API Docs:       http://localhost:8000/docs"
echo "   Frontend:       http://localhost:3000"
echo "   Health Check:   http://localhost:8000/health"
echo ""
echo "📝 Useful commands:"
echo "   View logs:      docker-compose logs -f"
echo "   Stop services:  docker-compose down"
echo "   Restart:        docker-compose restart"
echo ""
echo "🔍 Check CORS configuration:"
grep "ALLOWED_ORIGINS" .env
echo ""
echo -e "${GREEN}✨ Ready to test!${NC}"
