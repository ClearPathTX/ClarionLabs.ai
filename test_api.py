#!/usr/bin/env python3
import requests
try:
    r = requests.get('http://localhost:8000/messenger/leads?limit=2', timeout=10)
    print(f"Status: {r.status_code}")
    print(r.text[:500] if r.text else "No content")
except Exception as e:
    print(f"Error: {e}")
