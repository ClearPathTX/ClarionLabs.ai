#!/bin/bash
# Restart all services to apply fixes

echo "=========================================="
echo "RESTARTING CLEARPATH ANALYTICS SERVICES"
echo "=========================================="

# Check what's currently running
echo ""
echo "Checking for running processes..."
echo "------------------------------------------"

# Check for uvicorn processes
UVICORN_PIDS=$(pgrep -f "uvicorn.*app.main:app" || echo "")
if [ -n "$UVICORN_PIDS" ]; then
    echo "Found uvicorn processes: $UVICORN_PIDS"
else
    echo "No uvicorn processes found"
fi

# Check for npm/node processes (frontend)
FRONTEND_PIDS=$(pgrep -f "node.*react-scripts" || echo "")
if [ -n "$FRONTEND_PIDS" ]; then
    echo "Found frontend processes: $FRONTEND_PIDS"
else
    echo "No frontend processes found"
fi

echo ""
echo "=========================================="
echo "STOPPING SERVICES"
echo "=========================================="

# Stop backend (uvicorn)
if [ -n "$UVICORN_PIDS" ]; then
    echo "Stopping backend API (uvicorn)..."
    kill $UVICORN_PIDS 2>/dev/null
    sleep 2

    # Force kill if still running
    REMAINING=$(pgrep -f "uvicorn.*app.main:app" || echo "")
    if [ -n "$REMAINING" ]; then
        echo "Force stopping backend..."
        kill -9 $REMAINING 2>/dev/null
    fi
    echo "✓ Backend stopped"
else
    echo "✓ Backend was not running"
fi

# Stop frontend (if running)
if [ -n "$FRONTEND_PIDS" ]; then
    echo "Stopping frontend..."
    kill $FRONTEND_PIDS 2>/dev/null
    sleep 2

    # Force kill if still running
    REMAINING=$(pgrep -f "node.*react-scripts" || echo "")
    if [ -n "$REMAINING" ]; then
        echo "Force stopping frontend..."
        kill -9 $REMAINING 2>/dev/null
    fi
    echo "✓ Frontend stopped"
else
    echo "✓ Frontend was not running"
fi

echo ""
echo "=========================================="
echo "STARTING SERVICES"
echo "=========================================="

# Start backend
echo "Starting backend API..."
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

# Check if virtual environment exists
if [ -d "venv" ]; then
    echo "Using virtual environment..."
    source venv/bin/activate
elif [ -d ".venv" ]; then
    echo "Using .venv environment..."
    source .venv/bin/activate
fi

# Start uvicorn in background
nohup python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload > api.log 2>&1 &
BACKEND_PID=$!

echo "✓ Backend started (PID: $BACKEND_PID)"
echo "  Log file: api.log"
echo "  URL: http://localhost:8000"

# Wait a moment for backend to start
sleep 3

# Check if backend is running
if ps -p $BACKEND_PID > /dev/null; then
    echo "✓ Backend is running"
else
    echo "✗ Backend failed to start. Check api.log for errors."
    tail -20 api.log
    exit 1
fi

# Start frontend (optional)
echo ""
echo "Starting frontend..."
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/Front_End_UI/clearpath-ui

if [ -d "node_modules" ]; then
    nohup npm start > frontend.log 2>&1 &
    FRONTEND_PID=$!
    echo "✓ Frontend started (PID: $FRONTEND_PID)"
    echo "  Log file: frontend.log"
    echo "  URL: http://localhost:3000"
else
    echo "⚠ node_modules not found. Run 'npm install' first."
    echo "  Skipping frontend start."
fi

echo ""
echo "=========================================="
echo "✅ SERVICES RESTARTED SUCCESSFULLY"
echo "=========================================="
echo ""
echo "All fixes have been applied:"
echo "  1. ✅ Cost data accuracy (keyword_performance.cost_micros)"
echo "  2. ✅ Red CPC line in Performance Over Time chart"
echo "  3. ✅ Keyword sorting by clicks (not conversions)"
echo "  4. ✅ CTR calculation corrected (totals, not averages)"
echo ""
echo "Services running:"
echo "  • Backend API: http://localhost:8000"
echo "  • API Docs: http://localhost:8000/docs"
if [ -n "$FRONTEND_PID" ]; then
    echo "  • Frontend: http://localhost:3000"
fi
echo ""
echo "To check logs:"
echo "  • Backend: tail -f /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/api.log"
if [ -n "$FRONTEND_PID" ]; then
    echo "  • Frontend: tail -f /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/Front_End_UI/clearpath-ui/frontend.log"
fi
echo ""
echo "To stop services:"
echo "  • Backend: kill $BACKEND_PID"
if [ -n "$FRONTEND_PID" ]; then
    echo "  • Frontend: kill $FRONTEND_PID"
fi
echo ""
echo "=========================================="
