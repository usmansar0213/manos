#!/usr/bin/env python
"""Startup script for Manos backend with proper path setup."""

import sys
import os

# Add current directory to path so 'app' module can be found
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
        log_level="info"
    )
