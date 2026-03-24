"""
Logging Skills
Skills for logging actions and maintaining audit trails.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .base import Skill, SkillResult, SkillStatus, RiskLevel, skill

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import LOGS_DIR


@skill
class LogActionSkill(Skill):
    """Skill to log actions for audit trail."""

    name = "log_action"
    description = "Log an action to the audit trail"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("action"):
            return False, "action is required"
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        action = kwargs.get("action")
        action_type = kwargs.get("action_type", "general")
        agent = kwargs.get("agent", "unknown")
        event_id = kwargs.get("event_id", "")
        details = kwargs.get("details", {})
        result_status = kwargs.get("result_status", "success")

        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "agent": agent,
            "action_type": action_type,
            "action": action,
            "event_id": event_id,
            "details": details,
            "result": result_status
        }

        # Daily log file
        log_file = LOGS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_actions.json"

        existing_logs = []
        if log_file.exists():
            try:
                with open(log_file, 'r') as f:
                    existing_logs = json.load(f)
            except json.JSONDecodeError:
                existing_logs = []

        existing_logs.append(log_entry)

        with open(log_file, 'w') as f:
            json.dump(existing_logs, f, indent=2)

        # Also append to human-readable markdown log
        md_log_file = LOGS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_actions.md"
        md_entry = f"""
## {datetime.now().strftime('%H:%M:%S')} - {action_type.upper()}

**Agent:** {agent}
**Action:** {action}
**Event ID:** {event_id or 'N/A'}
**Result:** {result_status}

```json
{json.dumps(details, indent=2) if details else '{}'}
```

---
"""
        with open(md_log_file, 'a') as f:
            if md_log_file.stat().st_size == 0 if md_log_file.exists() else True:
                f.write(f"# Action Log - {datetime.now().strftime('%Y-%m-%d')}\n\n")
            f.write(md_entry)

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message=f"Action logged: {action}",
            data={"log_entry": log_entry, "log_file": str(log_file)}
        )


@skill
class GetLogsSkill(Skill):
    """Skill to retrieve action logs."""

    name = "get_logs"
    description = "Retrieve action logs for a specific date or date range"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        date = kwargs.get("date", datetime.now().strftime('%Y-%m-%d'))
        agent_filter = kwargs.get("agent")
        action_type_filter = kwargs.get("action_type")
        limit = kwargs.get("limit", 100)

        log_file = LOGS_DIR / f"{date}_actions.json"

        if not log_file.exists():
            return SkillResult(
                status=SkillStatus.SUCCESS,
                message=f"No logs found for {date}",
                data={"logs": [], "count": 0}
            )

        with open(log_file, 'r') as f:
            logs = json.load(f)

        # Apply filters
        if agent_filter:
            logs = [l for l in logs if l.get("agent") == agent_filter]

        if action_type_filter:
            logs = [l for l in logs if l.get("action_type") == action_type_filter]

        # Apply limit
        logs = logs[-limit:]

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message=f"Retrieved {len(logs)} log entries for {date}",
            data={"logs": logs, "count": len(logs), "date": date}
        )
