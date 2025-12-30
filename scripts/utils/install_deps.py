#!/usr/bin/env python3
"""
Dependency Installer Script for cPanel
This script installs all packages from requirements.txt
"""
import subprocess
import sys
import os

def install_dependencies():
    """Install all dependencies from requirements.txt"""

    # Get the directory where this script is located
    script_dir = os.path.dirname(os.path.abspath(__file__))
    requirements_file = os.path.join(script_dir, 'requirements.txt')

    print("=" * 70)
    print("CLEARPATH ML ANALYTICS - DEPENDENCY INSTALLER")
    print("=" * 70)
    print()

    # Check if requirements.txt exists
    if not os.path.exists(requirements_file):
        print(f"ERROR: requirements.txt not found at {requirements_file}")
        sys.exit(1)

    print(f"Found requirements.txt at: {requirements_file}")
    print()
    print("Starting installation...")
    print("-" * 70)
    print()

    try:
        # Run pip install
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'install', '-r', requirements_file],
            capture_output=True,
            text=True,
            check=False
        )

        # Print output
        print(result.stdout)

        if result.stderr:
            print("STDERR:")
            print(result.stderr)

        if result.returncode == 0:
            print()
            print("=" * 70)
            print("SUCCESS! All dependencies installed successfully!")
            print("=" * 70)
        else:
            print()
            print("=" * 70)
            print(f"WARNING: pip install exited with code {result.returncode}")
            print("Some packages may have failed to install.")
            print("=" * 70)

    except Exception as e:
        print(f"ERROR: Failed to install dependencies: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    install_dependencies()
