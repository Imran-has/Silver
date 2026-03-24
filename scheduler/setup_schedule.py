#!/usr/bin/env python3
"""
Schedule Setup Script
Sets up cron jobs (Linux/macOS) or Task Scheduler tasks (Windows) for the Silver tier.
"""

import os
import platform
import subprocess
import sys
from pathlib import Path

SILVER_ROOT = Path(__file__).parent.parent
PYTHON_EXECUTABLE = sys.executable


def setup_linux_cron():
    """Setup cron jobs on Linux/macOS."""
    # Define the cron jobs
    jobs = [
        # Run watchers every 5 minutes
        f"*/5 * * * * {PYTHON_EXECUTABLE} {SILVER_ROOT}/scheduler/run_watchers.py >> {SILVER_ROOT}/logs/cron.log 2>&1 # SILVER_WATCHERS",
        # Run planner every 5 minutes (offset by 2 minutes)
        f"2-57/5 * * * * {PYTHON_EXECUTABLE} {SILVER_ROOT}/main.py planner >> {SILVER_ROOT}/logs/cron.log 2>&1 # SILVER_PLANNER",
    ]

    # Get current crontab
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        current_crontab = result.stdout if result.returncode == 0 else ""
    except FileNotFoundError:
        print("cron is not available on this system")
        return False

    # Remove existing Silver jobs
    lines = [l for l in current_crontab.split('\n') if 'SILVER_' not in l]

    # Add new jobs
    lines.extend(jobs)

    # Write new crontab
    new_crontab = '\n'.join(lines) + '\n'

    process = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
    process.communicate(input=new_crontab)

    if process.returncode == 0:
        print("Cron jobs installed successfully:")
        for job in jobs:
            print(f"  {job.split('#')[0].strip()}")
        return True
    else:
        print("Failed to install cron jobs")
        return False


def setup_windows_tasks():
    """Setup Task Scheduler tasks on Windows."""
    tasks = [
        {
            "name": "Silver_Watchers",
            "command": f'"{PYTHON_EXECUTABLE}" "{SILVER_ROOT}\\scheduler\\run_watchers.py"',
            "interval": 5,  # minutes
            "description": "Run Silver tier watchers"
        },
        {
            "name": "Silver_Planner",
            "command": f'"{PYTHON_EXECUTABLE}" "{SILVER_ROOT}\\main.py" planner',
            "interval": 5,
            "description": "Run Silver tier planner"
        }
    ]

    for task in tasks:
        # Delete existing task if present
        subprocess.run(
            ["schtasks", "/delete", "/tn", task["name"], "/f"],
            capture_output=True
        )

        # Create new task
        result = subprocess.run([
            "schtasks", "/create",
            "/tn", task["name"],
            "/tr", task["command"],
            "/sc", "minute",
            "/mo", str(task["interval"]),
            "/f"
        ], capture_output=True, text=True)

        if result.returncode == 0:
            print(f"Created task: {task['name']}")
        else:
            print(f"Failed to create task {task['name']}: {result.stderr}")
            return False

    return True


def remove_schedules():
    """Remove all Silver scheduled tasks."""
    system = platform.system()

    if system == "Windows":
        tasks = ["Silver_Watchers", "Silver_Planner"]
        for task in tasks:
            subprocess.run(["schtasks", "/delete", "/tn", task, "/f"], capture_output=True)
        print("Windows tasks removed")

    else:
        # Remove cron jobs
        try:
            result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            if result.returncode == 0:
                lines = [l for l in result.stdout.split('\n') if 'SILVER_' not in l and l.strip()]
                process = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
                process.communicate(input='\n'.join(lines) + '\n')
                print("Cron jobs removed")
        except FileNotFoundError:
            pass


def show_schedules():
    """Show current scheduled tasks."""
    system = platform.system()

    print("\nCurrent Silver Scheduled Tasks:")
    print("-" * 50)

    if system == "Windows":
        result = subprocess.run(
            ["schtasks", "/query", "/fo", "list"],
            capture_output=True,
            text=True
        )
        for line in result.stdout.split('\n'):
            if 'Silver_' in line:
                print(line)
    else:
        try:
            result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            for line in result.stdout.split('\n'):
                if 'SILVER_' in line:
                    print(line)
        except FileNotFoundError:
            print("cron not available")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Setup Silver tier scheduled tasks")
    parser.add_argument("action", choices=["setup", "remove", "show"],
                       help="Action to perform")

    args = parser.parse_args()

    if args.action == "setup":
        system = platform.system()
        print(f"Setting up scheduled tasks for {system}...")

        if system == "Windows":
            success = setup_windows_tasks()
        else:
            success = setup_linux_cron()

        if success:
            print("\nSchedule setup complete!")
            print(f"Logs will be written to: {SILVER_ROOT}/logs/")
        else:
            print("\nSchedule setup failed")
            sys.exit(1)

    elif args.action == "remove":
        remove_schedules()

    elif args.action == "show":
        show_schedules()


if __name__ == "__main__":
    main()
