#!/usr/bin/env python3
"""
Celery Worker Startup Script for Continuous Screening

This script starts the Celery worker and beat scheduler for continuous screening.
Run this in a separate terminal/process alongside the main FastAPI application.

Usage:
    # Start worker only
    python start_celery.py worker
    
    # Start beat scheduler only  
    python start_celery.py beat
    
    # Start both worker and beat
    python start_celery.py both
"""

import sys
import subprocess
import signal
import os
from multiprocessing import Process

def start_worker():
    """Start Celery worker"""
    print("🚀 Starting Celery worker...")
    cmd = [
        "celery", "-A", "app.services.celery_app", "worker",
        "--loglevel=info",
        "--concurrency=2",
        "--pool=solo" if os.name == 'nt' else "--pool=prefork"  # Windows compatibility
    ]
    return subprocess.Popen(cmd)

def start_beat():
    """Start Celery beat scheduler"""
    print("📅 Starting Celery beat scheduler...")
    cmd = [
        "celery", "-A", "app.services.celery_app", "beat",
        "--loglevel=info"
    ]
    return subprocess.Popen(cmd)

def start_flower():
    """Start Flower monitoring (optional)"""
    print("🌸 Starting Flower monitoring...")
    cmd = [
        "celery", "-A", "app.services.celery_app", "flower",
        "--port=5555"
    ]
    return subprocess.Popen(cmd)

def signal_handler(signum, frame):
    """Handle shutdown signals"""
    print("\n⚠️  Shutting down Celery processes...")
    sys.exit(0)

def main():
    if len(sys.argv) < 2:
        print("Usage: python start_celery.py [worker|beat|both|flower]")
        sys.exit(1)
    
    mode = sys.argv[1].lower()
    
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    processes = []
    
    try:
        if mode == "worker":
            processes.append(start_worker())
            
        elif mode == "beat":
            processes.append(start_beat())
            
        elif mode == "both":
            processes.append(start_worker())
            processes.append(start_beat())
            
        elif mode == "flower":
            processes.append(start_flower())
            
        elif mode == "all":
            processes.append(start_worker())
            processes.append(start_beat())
            processes.append(start_flower())
            
        else:
            print(f"❌ Unknown mode: {mode}")
            print("Available modes: worker, beat, both, flower, all")
            sys.exit(1)
        
        print(f"✅ Celery started in '{mode}' mode")
        print("Press Ctrl+C to stop")
        
        # Wait for all processes
        for process in processes:
            process.wait()
            
    except KeyboardInterrupt:
        print("\n⚠️  Received interrupt signal...")
        
    finally:
        # Terminate all processes
        for process in processes:
            try:
                process.terminate()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        
        print("🛑 All Celery processes stopped")

if __name__ == "__main__":
    main()