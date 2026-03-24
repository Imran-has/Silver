"""
Scheduling Skills
Skills for scheduling and managing recurring tasks.
"""

import json
import subprocess
import platform
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .base import Skill, SkillResult, SkillStatus, RiskLevel, skill

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import SCHEDULER_DIR, SILVER_ROOT


@skill
class ScheduleTaskSkill(Skill):
    """Skill to schedule recurring tasks using system scheduler."""

    name = "schedule_task"
    description = "Schedule a task to run at specified intervals"
    risk_level = RiskLevel.MEDIUM
    requires_approval = True

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("task_name"):
            return False, "task_name is required"
        if not kwargs.get("command"):
            return False, "command is required"
        if not kwargs.get("schedule"):
            return False, "schedule is required (cron format)"
        return True, "Valid"

    def _create_cron_job(self, task_name: str, command: str, schedule: str) -> tuple[bool, str]:
        """Create a cron job on Unix-like systems."""
        try:
            # Get current crontab
            result = subprocess.run(
                ["crontab", "-l"],
                capture_output=True,
                text=True
            )
            current_crontab = result.stdout if result.returncode == 0 else ""

            # Check if job already exists
            job_marker = f"# SILVER_TASK: {task_name}"
            if job_marker in current_crontab:
                return False, f"Task '{task_name}' already scheduled"

            # Add new job
            new_job = f"{schedule} {command} {job_marker}\n"
            new_crontab = current_crontab + new_job

            # Write new crontab
            process = subprocess.Popen(
                ["crontab", "-"],
                stdin=subprocess.PIPE,
                text=True
            )
            process.communicate(input=new_crontab)

            if process.returncode == 0:
                return True, f"Cron job created: {schedule} {command}"
            else:
                return False, "Failed to update crontab"

        except Exception as e:
            return False, f"Error creating cron job: {str(e)}"

    def _create_windows_task(self, task_name: str, command: str, schedule: str) -> tuple[bool, str]:
        """Create a scheduled task on Windows."""
        try:
            # Parse schedule (simplified - expects format like "0 9 * * *")
            parts = schedule.split()
            if len(parts) >= 5:
                minute, hour = parts[0], parts[1]

                # Create task using schtasks
                task_command = [
                    "schtasks", "/create",
                    "/tn", f"Silver_{task_name}",
                    "/tr", command,
                    "/sc", "daily",
                    "/st", f"{hour.zfill(2)}:{minute.zfill(2)}",
                    "/f"  # Force overwrite
                ]

                result = subprocess.run(task_command, capture_output=True, text=True)

                if result.returncode == 0:
                    return True, f"Windows task created: {task_name}"
                else:
                    return False, f"Failed: {result.stderr}"

        except Exception as e:
            return False, f"Error creating Windows task: {str(e)}"

        return False, "Invalid schedule format"

    def execute(self, **kwargs) -> SkillResult:
        task_name = kwargs.get("task_name")
        command = kwargs.get("command")
        schedule = kwargs.get("schedule")
        description = kwargs.get("description", "")

        # Store task metadata
        task_file = SCHEDULER_DIR / f"{task_name}.json"
        task_data = {
            "task_name": task_name,
            "command": command,
            "schedule": schedule,
            "description": description,
            "created_at": datetime.now().isoformat(),
            "status": "pending"
        }

        system = platform.system()

        if system == "Windows":
            success, message = self._create_windows_task(task_name, command, schedule)
        else:
            success, message = self._create_cron_job(task_name, command, schedule)

        task_data["status"] = "active" if success else "failed"
        task_data["system_message"] = message

        with open(task_file, 'w') as f:
            json.dump(task_data, f, indent=2)

        if success:
            return SkillResult(
                status=SkillStatus.SUCCESS,
                message=message,
                data=task_data
            )
        else:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=message,
                data=task_data
            )


@skill
class ListScheduledTasksSkill(Skill):
    """Skill to list all scheduled tasks."""

    name = "list_scheduled_tasks"
    description = "List all scheduled tasks managed by Silver tier"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        tasks = []

        for task_file in SCHEDULER_DIR.glob("*.json"):
            with open(task_file, 'r') as f:
                task_data = json.load(f)
                tasks.append(task_data)

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message=f"Found {len(tasks)} scheduled tasks",
            data={"tasks": tasks, "count": len(tasks)}
        )


@skill
class RemoveScheduledTaskSkill(Skill):
    """Skill to remove a scheduled task."""

    name = "remove_scheduled_task"
    description = "Remove a scheduled task"
    risk_level = RiskLevel.MEDIUM
    requires_approval = True

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("task_name"):
            return False, "task_name is required"
        return True, "Valid"

    def _remove_cron_job(self, task_name: str) -> tuple[bool, str]:
        """Remove a cron job."""
        try:
            result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            if result.returncode != 0:
                return False, "No crontab found"

            job_marker = f"# SILVER_TASK: {task_name}"
            lines = result.stdout.split('\n')
            new_lines = [l for l in lines if job_marker not in l]

            process = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
            process.communicate(input='\n'.join(new_lines))

            return True, f"Cron job '{task_name}' removed"

        except Exception as e:
            return False, f"Error removing cron job: {str(e)}"

    def _remove_windows_task(self, task_name: str) -> tuple[bool, str]:
        """Remove a Windows scheduled task."""
        try:
            result = subprocess.run(
                ["schtasks", "/delete", "/tn", f"Silver_{task_name}", "/f"],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                return True, f"Windows task '{task_name}' removed"
            return False, result.stderr

        except Exception as e:
            return False, f"Error removing Windows task: {str(e)}"

    def execute(self, **kwargs) -> SkillResult:
        task_name = kwargs.get("task_name")

        system = platform.system()

        if system == "Windows":
            success, message = self._remove_windows_task(task_name)
        else:
            success, message = self._remove_cron_job(task_name)

        # Remove task metadata file
        task_file = SCHEDULER_DIR / f"{task_name}.json"
        if task_file.exists():
            task_file.unlink()

        if success:
            return SkillResult(
                status=SkillStatus.SUCCESS,
                message=message
            )
        else:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=message
            )
