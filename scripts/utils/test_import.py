#!/home9/clarionclearpath/virtualenv/Clearpath-backend/3.11/bin/python
import sys
import os

print("=== Python Environment Test ===")
print(f"Python version: {sys.version}")
print(f"Python executable: {sys.executable}")
print(f"Current directory: {os.getcwd()}")
print(f"sys.path: {sys.path[:3]}")
print()

try:
    print("Testing imports...")
    import fastapi
    print(f"✅ FastAPI imported: {fastapi.__version__}")

    import a2wsgi
    print(f"✅ a2wsgi imported")

    from app.main import app
    print(f"✅ App imported successfully!")
    print(f"   App type: {type(app)}")
    print(f"   App title: {app.title}")

    print("\n=== ALL TESTS PASSED ===")
except Exception as e:
    print(f"\n❌ ERROR: {e}")
    import traceback
    traceback.print_exc()
