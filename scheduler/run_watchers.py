#!/usr/bin/env python3
"""
Scheduled Watcher Runner
This script is designed to be called by cron or Task Scheduler.
"""

import sys
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from main import SilverOrchestrator

def main():
    """Run all watchers once."""
    orchestrator = SilverOrchestrator()
    orchestrator.run_once()

if __name__ == "__main__":
    main()
