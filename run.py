#!/usr/bin/env python
"""
Simple launcher script for the AI Deepfake Detector
This provides an easy way to run the application locally
"""

import os
import sys
import subprocess


def safe_print(message: str):
    try:
        print(message)
    except UnicodeEncodeError:
        print(message.encode('cp1252', errors='replace').decode('cp1252'))


def main():
    # Get the directory where this script is located
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)

    # Path to the main application
    app_path = os.path.join(script_dir, 'api', 'index.py')

    if not os.path.exists(app_path):
        safe_print(f"Error: Could not find {app_path}")
        sys.exit(1)

    env = os.environ.copy()
    env.setdefault('PORT', '5000')
    env.setdefault('TF_ENABLE_ONEDNN_OPTS', '0')

    safe_print("=" * 60)
    safe_print("AI Deepfake Detector - Starting Server")
    safe_print("=" * 60)
    safe_print(f"Project Directory: {script_dir}")
    safe_print(f"Python: {sys.version.split()[0]}")
    safe_print("Server will start at: http://localhost:5000")
    safe_print("=" * 60)
    safe_print("\nStarting Flask application...\n")

    # Run the Flask app with the experimental checkpoint enabled when available.
    try:
        subprocess.run([sys.executable, app_path], check=True, env=env)
    except KeyboardInterrupt:
        safe_print("\n\nServer stopped by user")
    except Exception as e:
        safe_print(f"\nError: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
