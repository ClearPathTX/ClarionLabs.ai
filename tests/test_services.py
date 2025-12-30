#!/usr/bin/env python3
"""
Test script to verify all ML and database services are working
"""
import os
import sys
import json
from pathlib import Path

# Add the app directory to the path
sys.path.insert(0, str(Path(__file__).parent))

def test_database_connection():
    """Test AWS RDS PostgreSQL connectivity"""
    print("\n=== Testing AWS RDS Database Connection ===")
    try:
        from sqlalchemy import create_engine, text
        from app.core.config import settings

        # Create database URL
        database_url = f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_SERVER}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"

        # Create engine
        engine = create_engine(database_url)

        # Test connection to the database
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            print("✅ Database connection successful!")

            # Check database info
            result = conn.execute(text("SELECT current_database(), version()"))
            db_info = result.fetchone()
            print(f"   Database: {db_info[0]}")
            print(f"   Version: {db_info[1][:50]}...")

            # Check tables
            result = conn.execute(text("""
                SELECT COUNT(*) as table_count
                FROM information_schema.tables
                WHERE table_schema = 'public'
            """))
            table_count = result.fetchone()[0]
            print(f"   Tables in database: {table_count}")

        return True
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return False

def test_anthropic_api():
    """Test Anthropic Claude API connectivity"""
    print("\n=== Testing Anthropic Claude API ===")
    try:
        from app.llm.llm_service import ClaudeService

        # Initialize Claude service
        claude = ClaudeService()
        print(f"✅ Claude service initialized")
        print(f"   Model: {claude.model}")
        print(f"   Max tokens: {claude.max_tokens}")

        # Test connection using the validate_connection method
        if claude.validate_connection():
            print(f"✅ Claude API connection validated!")
        else:
            print(f"❌ Claude API connection validation failed")
            return False

        # Try a simple API call
        try:
            test_message = [{"role": "user", "content": "Reply with just 'OK' if this works"}]
            response = claude.client.messages.create(
                model=claude.model,
                max_tokens=10,
                messages=test_message
            )
            response_text = response.content[0].text
            print(f"✅ Claude API is working!")
            print(f"   Response: {response_text}")
            return True
        except Exception as api_error:
            print(f"⚠️  Claude API call failed: {api_error}")
            return False

    except Exception as e:
        print(f"❌ Claude API test failed: {e}")
        return False

def test_local_ml_models():
    """Test local ML model loading"""
    print("\n=== Testing Local ML Models ===")
    try:
        import joblib
        import pickle

        model_dir = Path("models/call_prediction")

        if not model_dir.exists():
            print(f"⚠️  Model directory not found: {model_dir}")
            return False

        # Check for model files
        model_files = list(model_dir.glob("*.pkl"))
        print(f"Found {len(model_files)} model files:")

        for model_file in model_files:
            try:
                # Try to load the model
                with open(model_file, 'rb') as f:
                    model = pickle.load(f)
                print(f"   ✅ {model_file.name} - Loaded successfully")

                # Check model type
                model_type = type(model).__name__
                print(f"      Model type: {model_type}")

            except Exception as e:
                print(f"   ❌ {model_file.name} - Failed to load: {e}")

        # Try to use the call prediction model
        try:
            from app.ml.call_prediction import CallPredictionModel

            model = CallPredictionModel()
            print("\n✅ CallPredictionModel initialized successfully")
            return True
        except FileNotFoundError as e:
            print(f"\n⚠️  CallPredictionModel initialization failed - models may not be trained yet: {e}")
            return False
        except Exception as e:
            print(f"\n❌ CallPredictionModel initialization failed: {e}")
            return False

    except Exception as e:
        print(f"❌ Local ML model test failed: {e}")
        return False

def test_api_endpoints():
    """Test FastAPI endpoints"""
    print("\n=== Testing API Endpoints ===")
    try:
        import requests

        # Check if the server is running
        base_url = "http://localhost:8000"

        endpoints_to_test = [
            ("/health", "GET", None),
            ("/llm/health", "GET", None),
            ("/call-analysis/health", "GET", None),
        ]

        server_running = False

        for endpoint, method, data in endpoints_to_test:
            url = f"{base_url}{endpoint}"
            try:
                if method == "GET":
                    response = requests.get(url, timeout=2)
                else:
                    response = requests.post(url, json=data, timeout=2)

                if response.status_code == 200:
                    print(f"   ✅ {method} {endpoint} - Status: {response.status_code}")
                    server_running = True
                else:
                    print(f"   ⚠️  {method} {endpoint} - Status: {response.status_code}")

            except requests.exceptions.ConnectionError:
                print(f"   ❌ {method} {endpoint} - Server not running")
            except Exception as e:
                print(f"   ❌ {method} {endpoint} - Error: {e}")

        if not server_running:
            print("\n⚠️  Server appears to be offline. Start it with: docker-compose up")

        return server_running

    except Exception as e:
        print(f"❌ API endpoint test failed: {e}")
        return False

def check_environment():
    """Check environment variables"""
    print("\n=== Checking Environment Configuration ===")

    required_vars = [
        "POSTGRES_SERVER",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_MODEL"
    ]

    missing = []
    configured = []

    for var in required_vars:
        value = os.getenv(var)
        if value:
            # Mask sensitive values
            if "PASSWORD" in var or "KEY" in var:
                masked_value = value[:8] + "..." if len(value) > 8 else "***"
                print(f"   ✅ {var}: {masked_value}")
            else:
                print(f"   ✅ {var}: {value}")
            configured.append(var)
        else:
            print(f"   ❌ {var}: Not set")
            missing.append(var)

    if missing:
        print(f"\n⚠️  Missing environment variables: {', '.join(missing)}")
        print("   Make sure you have a .env file with all required variables")

    return len(missing) == 0

def main():
    """Run all tests"""
    print("=" * 60)
    print("ClearPath ML Analytics - Service Health Check")
    print("=" * 60)

    # Load environment variables
    from dotenv import load_dotenv
    env_file = Path(".env")
    if env_file.exists():
        load_dotenv(env_file)
        print(f"✅ Loaded environment from {env_file}")
    else:
        print(f"⚠️  No .env file found. Using system environment variables.")

    results = {
        "Environment": check_environment(),
        "Database": test_database_connection(),
        "Claude API": test_anthropic_api(),
        "Local ML Models": test_local_ml_models(),
        "API Endpoints": test_api_endpoints()
    }

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    all_passed = True
    for service, status in results.items():
        status_icon = "✅" if status else "❌"
        print(f"{status_icon} {service}: {'Working' if status else 'Not Working'}")
        if not status:
            all_passed = False

    print("\n" + "=" * 60)
    if all_passed:
        print("✅ All services are operational!")
    else:
        print("⚠️  Some services need attention. Check the details above.")
    print("=" * 60)

    return all_passed

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)