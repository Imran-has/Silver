"""
Approval Skills
Skills for managing human-in-the-loop approval workflow.
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from .base import Skill, SkillResult, SkillStatus, RiskLevel, skill

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import PENDING_APPROVAL_DIR


class ApprovalStatus:
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    MODIFIED = "modified"


@skill
class RequestApprovalSkill(Skill):
    """Skill to create an approval request for sensitive actions."""

    name = "request_approval"
    description = "Create an approval request for human review"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("action_type"):
            return False, "action_type is required"
        if not kwargs.get("action_details"):
            return False, "action_details is required"
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        action_type = kwargs.get("action_type")
        action_details = kwargs.get("action_details")
        skill_name = kwargs.get("skill_name", "unknown")
        skill_params = kwargs.get("skill_params", {})
        risk_level = kwargs.get("risk_level", "medium")
        context = kwargs.get("context", "")
        event_id = kwargs.get("event_id", "")

        # Generate unique approval ID
        approval_id = f"approval_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"

        # Create approval request document
        approval_request = {
            "approval_id": approval_id,
            "status": ApprovalStatus.PENDING,
            "created_at": datetime.now().isoformat(),
            "action": {
                "type": action_type,
                "details": action_details,
                "skill_name": skill_name,
                "skill_params": skill_params
            },
            "risk_level": risk_level,
            "context": context,
            "event_id": event_id,
            "decision": None,
            "decision_at": None,
            "decision_by": None,
            "notes": ""
        }

        # Save approval request as JSON
        approval_file = PENDING_APPROVAL_DIR / f"{approval_id}.json"
        with open(approval_file, 'w') as f:
            json.dump(approval_request, f, indent=2)

        # Also create a human-readable markdown version
        md_content = self._create_markdown_approval(approval_request)
        md_file = PENDING_APPROVAL_DIR / f"{approval_id}.md"
        with open(md_file, 'w') as f:
            f.write(md_content)

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message=f"Approval request created: {approval_id}",
            data={
                "approval_id": approval_id,
                "approval_file": str(approval_file),
                "markdown_file": str(md_file)
            },
            approval_id=approval_id
        )

    def _create_markdown_approval(self, request: Dict[str, Any]) -> str:
        """Create human-readable markdown approval document."""
        return f"""# Approval Request: {request['approval_id']}

## Status: ⏳ PENDING

**Created:** {request['created_at']}
**Risk Level:** {request['risk_level'].upper()}

---

## Action Requested

**Type:** {request['action']['type']}

**Skill:** {request['action']['skill_name']}

### Details
```
{json.dumps(request['action']['details'], indent=2) if isinstance(request['action']['details'], dict) else request['action']['details']}
```

### Parameters
```json
{json.dumps(request['action']['skill_params'], indent=2)}
```

---

## Context
{request['context'] or 'No additional context provided.'}

---

## Decision Required

To approve or reject this action, edit this file:

### ✅ To APPROVE:
Change the status below to `APPROVED` and save the file.

### ❌ To REJECT:
Change the status below to `REJECTED` and optionally add rejection notes.

### 📝 To MODIFY:
Change the status below to `MODIFIED` and edit the parameters above, then save.

---

## Your Decision

**Decision:** PENDING
<!-- Change to: APPROVED, REJECTED, or MODIFIED -->

**Notes:**
<!-- Add any notes or modifications here -->

**Decided By:**
<!-- Your name -->

---

*This approval request was generated automatically by the Silver Tier AI Employee.*
"""


@skill
class CheckApprovalSkill(Skill):
    """Skill to check the status of an approval request."""

    name = "check_approval"
    description = "Check the status of a pending approval request"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("approval_id"):
            return False, "approval_id is required"
        return True, "Valid"

    def _parse_markdown_decision(self, md_file: Path) -> Optional[Dict[str, Any]]:
        """Parse decision from markdown file."""
        if not md_file.exists():
            return None

        content = md_file.read_text()

        decision = ApprovalStatus.PENDING
        notes = ""
        decided_by = ""

        # Parse decision from markdown
        if "**Decision:** APPROVED" in content or "**Decision:**APPROVED" in content:
            decision = ApprovalStatus.APPROVED
        elif "**Decision:** REJECTED" in content or "**Decision:**REJECTED" in content:
            decision = ApprovalStatus.REJECTED
        elif "**Decision:** MODIFIED" in content or "**Decision:**MODIFIED" in content:
            decision = ApprovalStatus.MODIFIED

        # Extract notes (simple parsing)
        if "**Notes:**" in content:
            notes_start = content.find("**Notes:**") + len("**Notes:**")
            notes_end = content.find("**Decided By:**", notes_start)
            if notes_end > notes_start:
                notes = content[notes_start:notes_end].strip()
                # Clean up markdown comments
                notes = notes.replace("<!-- Add any notes or modifications here -->", "").strip()

        # Extract decided by
        if "**Decided By:**" in content:
            db_start = content.find("**Decided By:**") + len("**Decided By:**")
            db_end = content.find("---", db_start)
            if db_end > db_start:
                decided_by = content[db_start:db_end].strip()
                decided_by = decided_by.replace("<!-- Your name -->", "").strip()

        return {
            "decision": decision,
            "notes": notes,
            "decided_by": decided_by
        }

    def execute(self, **kwargs) -> SkillResult:
        approval_id = kwargs.get("approval_id")

        # Check JSON file
        json_file = PENDING_APPROVAL_DIR / f"{approval_id}.json"
        md_file = PENDING_APPROVAL_DIR / f"{approval_id}.md"

        if not json_file.exists():
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Approval request not found: {approval_id}"
            )

        with open(json_file, 'r') as f:
            approval_data = json.load(f)

        # Check markdown file for human edits
        md_decision = self._parse_markdown_decision(md_file)

        if md_decision and md_decision["decision"] != ApprovalStatus.PENDING:
            # Update JSON with decision from markdown
            approval_data["status"] = md_decision["decision"]
            approval_data["decision"] = md_decision["decision"]
            approval_data["decision_at"] = datetime.now().isoformat()
            approval_data["decision_by"] = md_decision["decided_by"]
            approval_data["notes"] = md_decision["notes"]

            # Save updated JSON
            with open(json_file, 'w') as f:
                json.dump(approval_data, f, indent=2)

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message=f"Approval status: {approval_data['status']}",
            data=approval_data,
            approval_id=approval_id
        )


@skill
class ListPendingApprovalsSkill(Skill):
    """Skill to list all pending approval requests."""

    name = "list_pending_approvals"
    description = "List all pending approval requests"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        pending = []
        approved = []
        rejected = []

        for json_file in PENDING_APPROVAL_DIR.glob("*.json"):
            with open(json_file, 'r') as f:
                data = json.load(f)

            summary = {
                "approval_id": data.get("approval_id"),
                "action_type": data.get("action", {}).get("type"),
                "skill_name": data.get("action", {}).get("skill_name"),
                "risk_level": data.get("risk_level"),
                "created_at": data.get("created_at"),
                "status": data.get("status")
            }

            if data.get("status") == ApprovalStatus.PENDING:
                pending.append(summary)
            elif data.get("status") == ApprovalStatus.APPROVED:
                approved.append(summary)
            elif data.get("status") == ApprovalStatus.REJECTED:
                rejected.append(summary)

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message=f"Found {len(pending)} pending, {len(approved)} approved, {len(rejected)} rejected",
            data={
                "pending": pending,
                "approved": approved,
                "rejected": rejected,
                "total": len(pending) + len(approved) + len(rejected)
            }
        )
