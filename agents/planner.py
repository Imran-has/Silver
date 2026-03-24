"""
Planner / Reasoning Agent
Implements Claude-style reasoning loop for processing events and creating execution plans.
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .base import Agent, Event, EventType, EventPriority

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import PLANS_DIR, ANTHROPIC_API_KEY, RISK_LEVELS, APPROVAL_REQUIRED_SKILLS
from skills.base import SkillRegistry, SkillResult, SkillStatus


class PlannerAgent(Agent):
    """
    Planner Agent that processes events and creates execution plans.
    Uses Claude API for reasoning when available, falls back to rule-based planning.
    """

    name = "planner_agent"
    description = "Processes events, reasons about actions, and creates execution plans"

    def __init__(self):
        super().__init__()
        self.anthropic_client = None
        self._init_claude()

    def _init_claude(self):
        """Initialize Claude API client if available."""
        if ANTHROPIC_API_KEY:
            try:
                import anthropic
                self.anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
                self.logger.info("Claude API initialized successfully")
            except ImportError:
                self.logger.warning("anthropic library not installed")
            except Exception as e:
                self.logger.warning(f"Failed to initialize Claude: {e}")

    def run(self) -> List[Event]:
        """Process all unprocessed events."""
        from config import EVENTS_DIR

        processed_events = []

        # Load all unprocessed events
        for event_file in EVENTS_DIR.glob("*.json"):
            if event_file.name.startswith('.'):
                continue

            with open(event_file, 'r') as f:
                event_data = json.load(f)

            if event_data.get('processed'):
                continue

            event = Event.from_dict(event_data)
            plan = self.process_event(event)

            if plan:
                event.processed = True
                event.processing_result = {"plan_id": plan.get("plan_id")}
                event.save()
                processed_events.append(event)

        return processed_events

    def check_for_events(self) -> List[Event]:
        """Check for unprocessed events."""
        from config import EVENTS_DIR

        unprocessed = []
        for event_file in EVENTS_DIR.glob("*.json"):
            if event_file.name.startswith('.'):
                continue

            with open(event_file, 'r') as f:
                event_data = json.load(f)

            if not event_data.get('processed'):
                unprocessed.append(Event.from_dict(event_data))

        return unprocessed

    def process_event(self, event: Event) -> Optional[Dict[str, Any]]:
        """Process a single event and create an execution plan."""
        self.logger.info(f"Processing event: {event.event_id}")
        self.log_action("processing_event", {"event_id": event.event_id, "type": event.event_type.value})

        # Step 1: Analyze the event
        analysis = self._analyze_event(event)

        # Step 2: Determine required actions
        actions = self._determine_actions(event, analysis)

        # Step 3: Assess risk
        risk_assessment = self._assess_risk(actions)

        # Step 4: Create execution plan
        plan = self._create_plan(event, analysis, actions, risk_assessment)

        # Step 5: Save plan
        self._save_plan(plan)

        self.log_action("plan_created", {
            "event_id": event.event_id,
            "plan_id": plan["plan_id"],
            "risk_level": plan["risk_level"]
        })

        return plan

    def _analyze_event(self, event: Event) -> Dict[str, Any]:
        """Analyze an event to understand its context and intent."""

        if self.anthropic_client:
            return self._analyze_with_claude(event)

        # Rule-based analysis fallback
        return self._analyze_with_rules(event)

    def _analyze_with_claude(self, event: Event) -> Dict[str, Any]:
        """Use Claude to analyze the event."""
        prompt = f"""Analyze this event and provide a structured analysis:

Event Type: {event.event_type.value}
Source: {event.source}
Priority: {event.priority.value}
Timestamp: {event.timestamp}

Event Data:
{json.dumps(event.data, indent=2)}

Provide your analysis in the following JSON format:
{{
    "summary": "Brief summary of what this event represents",
    "intent": "What the sender/source likely wants",
    "urgency": "low/medium/high/urgent",
    "category": "inquiry/request/notification/action_required/informational",
    "key_entities": ["list of important entities mentioned"],
    "sentiment": "positive/neutral/negative",
    "suggested_response_type": "reply/action/acknowledge/ignore"
}}

Return ONLY the JSON, no other text."""

        try:
            response = self.anthropic_client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}]
            )

            analysis_text = response.content[0].text
            # Try to parse as JSON
            try:
                return json.loads(analysis_text)
            except json.JSONDecodeError:
                # Extract JSON from response if wrapped in text
                import re
                json_match = re.search(r'\{.*\}', analysis_text, re.DOTALL)
                if json_match:
                    return json.loads(json_match.group())

        except Exception as e:
            self.logger.error(f"Claude analysis failed: {e}")

        return self._analyze_with_rules(event)

    def _analyze_with_rules(self, event: Event) -> Dict[str, Any]:
        """Rule-based event analysis."""
        analysis = {
            "summary": "",
            "intent": "unknown",
            "urgency": event.priority.value,
            "category": "notification",
            "key_entities": [],
            "sentiment": "neutral",
            "suggested_response_type": "acknowledge"
        }

        if event.event_type == EventType.EMAIL_RECEIVED:
            subject = event.data.get('subject', '')
            sender = event.data.get('from', '')
            body = event.data.get('body_preview', '')

            analysis["summary"] = f"Email from {sender}: {subject}"
            analysis["key_entities"] = [sender]

            # Determine intent from keywords
            lower_body = body.lower()
            if '?' in body or 'please' in lower_body:
                analysis["category"] = "request"
                analysis["suggested_response_type"] = "reply"
            elif any(kw in lower_body for kw in ['meeting', 'schedule', 'call']):
                analysis["category"] = "action_required"
                analysis["intent"] = "schedule_interaction"

        elif event.event_type == EventType.WHATSAPP_MESSAGE:
            sender = event.data.get('from', '')
            text = event.data.get('text', '')

            analysis["summary"] = f"WhatsApp message from {sender}"
            analysis["key_entities"] = [sender]

            if '?' in text:
                analysis["category"] = "inquiry"
                analysis["suggested_response_type"] = "reply"

        elif event.event_type == EventType.LINKEDIN_ENGAGEMENT:
            analysis["summary"] = f"LinkedIn engagement on post"
            analysis["category"] = "notification"
            analysis["suggested_response_type"] = "acknowledge"

        elif event.event_type == EventType.LINKEDIN_MESSAGE:
            analysis["summary"] = "LinkedIn direct message"
            analysis["category"] = "request"
            analysis["suggested_response_type"] = "reply"

        elif event.event_type == EventType.LINKEDIN_NOTIFICATION:
            if event.data.get('type') == 'connection_request':
                analysis["summary"] = "New LinkedIn connection request"
                analysis["category"] = "action_required"
                analysis["suggested_response_type"] = "action"

        return analysis

    def _determine_actions(self, event: Event, analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Determine what actions should be taken based on analysis."""
        actions = []

        response_type = analysis.get("suggested_response_type", "acknowledge")
        category = analysis.get("category", "notification")

        # Always log the event
        actions.append({
            "skill": "log_action",
            "params": {
                "action": f"Event processed: {analysis.get('summary', event.event_id)}",
                "action_type": "event_processing",
                "agent": self.name,
                "event_id": event.event_id
            },
            "step": 1,
            "description": "Log event processing"
        })

        # Determine main actions based on event type and analysis
        if event.event_type == EventType.EMAIL_RECEIVED:
            if response_type == "reply":
                # Draft a response email
                actions.append({
                    "skill": "draft_email",
                    "params": {
                        "to": event.data.get('from', ''),
                        "subject": f"Re: {event.data.get('subject', '')}",
                        "body": "[DRAFT - Requires human review]"
                    },
                    "step": 2,
                    "description": "Draft reply email for review"
                })

            if category == "action_required":
                # Create approval request for sending any response
                actions.append({
                    "skill": "request_approval",
                    "params": {
                        "action_type": "email_reply",
                        "action_details": {
                            "original_sender": event.data.get('from'),
                            "original_subject": event.data.get('subject'),
                            "summary": analysis.get('summary')
                        },
                        "skill_name": "send_email",
                        "risk_level": "medium",
                        "context": f"Event: {event.event_id}",
                        "event_id": event.event_id
                    },
                    "step": 3,
                    "description": "Request approval for email response"
                })

        elif event.event_type == EventType.WHATSAPP_MESSAGE:
            if response_type in ["reply", "action"]:
                actions.append({
                    "skill": "request_approval",
                    "params": {
                        "action_type": "whatsapp_reply",
                        "action_details": {
                            "sender": event.data.get('from'),
                            "message_preview": event.data.get('text', '')[:200],
                            "summary": analysis.get('summary')
                        },
                        "skill_name": "send_whatsapp",
                        "risk_level": "medium",
                        "event_id": event.event_id
                    },
                    "step": 2,
                    "description": "Request approval for WhatsApp response"
                })

        elif event.event_type == EventType.LINKEDIN_NOTIFICATION:
            if event.data.get('type') == 'connection_request':
                actions.append({
                    "skill": "request_approval",
                    "params": {
                        "action_type": "linkedin_connection",
                        "action_details": {
                            "from": event.data.get('from_urn'),
                            "message": event.data.get('message', 'No message'),
                            "summary": analysis.get('summary')
                        },
                        "skill_name": "accept_linkedin_connection",
                        "risk_level": "low",
                        "event_id": event.event_id
                    },
                    "step": 2,
                    "description": "Request approval for LinkedIn connection"
                })

        elif event.event_type == EventType.LINKEDIN_ENGAGEMENT:
            # For engagement, consider creating follow-up content
            if event.data.get('comments', 0) > 5 or event.data.get('likes', 0) > 20:
                actions.append({
                    "skill": "generate_linkedin_content",
                    "params": {
                        "topic": "engagement follow-up",
                        "goal": "credibility",
                        "context": f"Following up on successful post engagement"
                    },
                    "step": 2,
                    "description": "Generate follow-up LinkedIn content"
                })

        return actions

    def _assess_risk(self, actions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Assess overall risk level of the planned actions."""
        risk_levels = []
        requires_approval = False

        for action in actions:
            skill_name = action.get("skill", "")

            if skill_name in APPROVAL_REQUIRED_SKILLS:
                requires_approval = True
                risk_levels.append("medium")
            elif skill_name == "request_approval":
                # The action being approved has risk
                inner_risk = action.get("params", {}).get("risk_level", "low")
                risk_levels.append(inner_risk)
                requires_approval = True
            else:
                risk_levels.append("low")

        # Determine overall risk
        risk_priority = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        max_risk = max(risk_levels, key=lambda x: risk_priority.get(x, 0)) if risk_levels else "low"

        return {
            "overall_risk": max_risk,
            "requires_approval": requires_approval,
            "action_risks": [{"action": a["skill"], "risk": r} for a, r in zip(actions, risk_levels)]
        }

    def _create_plan(
        self,
        event: Event,
        analysis: Dict[str, Any],
        actions: List[Dict[str, Any]],
        risk_assessment: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Create a structured execution plan."""

        plan_id = f"plan_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"

        plan = {
            "plan_id": plan_id,
            "event_id": event.event_id,
            "created_at": datetime.now().isoformat(),
            "status": "pending",

            "goal": analysis.get("summary", f"Process event {event.event_id}"),

            "analysis": analysis,

            "steps": [
                {
                    "step_number": action["step"],
                    "skill": action["skill"],
                    "description": action["description"],
                    "parameters": action["params"],
                    "status": "pending",
                    "can_execute_autonomously": action["skill"] not in APPROVAL_REQUIRED_SKILLS
                }
                for action in actions
            ],

            "required_skills": list(set(a["skill"] for a in actions)),

            "risk_level": risk_assessment["overall_risk"],
            "requires_human_approval": risk_assessment["requires_approval"],

            "risk_assessment": risk_assessment,

            "notes": []
        }

        return plan

    def _save_plan(self, plan: Dict[str, Any]):
        """Save plan as JSON and Markdown files."""
        plan_id = plan["plan_id"]

        # Save JSON
        json_file = PLANS_DIR / f"{plan_id}.json"
        with open(json_file, 'w') as f:
            json.dump(plan, f, indent=2)

        # Save human-readable Markdown
        md_file = PLANS_DIR / f"{plan_id}.md"
        md_content = self._plan_to_markdown(plan)
        with open(md_file, 'w') as f:
            f.write(md_content)

        self.logger.info(f"Plan saved: {plan_id}")

    def _plan_to_markdown(self, plan: Dict[str, Any]) -> str:
        """Convert plan to Markdown format."""
        risk_emoji = {
            "low": "🟢",
            "medium": "🟡",
            "high": "🟠",
            "critical": "🔴"
        }

        steps_md = ""
        for step in plan["steps"]:
            auto_badge = "✅ Auto" if step["can_execute_autonomously"] else "⚠️ Approval"
            steps_md += f"""
### Step {step['step_number']}: {step['description']}

- **Skill:** `{step['skill']}`
- **Execution:** {auto_badge}
- **Status:** {step['status']}

**Parameters:**
```json
{json.dumps(step['parameters'], indent=2)}
```
"""

        return f"""# Execution Plan: {plan['plan_id']}

## Overview

| Field | Value |
|-------|-------|
| **Plan ID** | `{plan['plan_id']}` |
| **Event ID** | `{plan['event_id']}` |
| **Created** | {plan['created_at']} |
| **Status** | {plan['status']} |
| **Risk Level** | {risk_emoji.get(plan['risk_level'], '⚪')} {plan['risk_level'].upper()} |
| **Requires Approval** | {'Yes' if plan['requires_human_approval'] else 'No'} |

---

## Goal

{plan['goal']}

---

## Analysis

| Aspect | Value |
|--------|-------|
| **Summary** | {plan['analysis'].get('summary', 'N/A')} |
| **Intent** | {plan['analysis'].get('intent', 'N/A')} |
| **Category** | {plan['analysis'].get('category', 'N/A')} |
| **Urgency** | {plan['analysis'].get('urgency', 'N/A')} |
| **Suggested Response** | {plan['analysis'].get('suggested_response_type', 'N/A')} |

---

## Execution Steps
{steps_md}

---

## Required Skills

{', '.join(f'`{s}`' for s in plan['required_skills'])}

---

## Risk Assessment

- **Overall Risk:** {plan['risk_level'].upper()}
- **Requires Human Approval:** {'Yes' if plan['requires_human_approval'] else 'No'}

| Action | Risk Level |
|--------|------------|
""" + '\n'.join(f"| {r['action']} | {r['risk']} |" for r in plan['risk_assessment']['action_risks']) + """

---

## Notes

_No notes yet._

---

*Generated by Silver Tier Planner Agent*
"""

    def execute_plan(self, plan_id: str) -> Dict[str, Any]:
        """Execute an approved plan."""
        # Load plan
        plan_file = PLANS_DIR / f"{plan_id}.json"
        if not plan_file.exists():
            return {"success": False, "error": f"Plan not found: {plan_id}"}

        with open(plan_file, 'r') as f:
            plan = json.load(f)

        # Check if approval is needed
        if plan["requires_human_approval"] and plan["status"] != "approved":
            return {
                "success": False,
                "error": "Plan requires human approval before execution",
                "plan_id": plan_id
            }

        results = []
        plan["status"] = "executing"

        for step in plan["steps"]:
            if step["status"] == "completed":
                continue

            step["status"] = "executing"

            # Get and execute skill
            skill_name = step["skill"]
            params = step["parameters"]

            # Mark as approved if plan is approved
            if plan["status"] == "approved":
                params["_approved"] = True

            result = SkillRegistry.execute_skill(skill_name, **params)

            step["result"] = result.to_dict()

            if result.status == SkillStatus.SUCCESS:
                step["status"] = "completed"
            elif result.status == SkillStatus.PENDING_APPROVAL:
                step["status"] = "pending_approval"
                plan["status"] = "pending_approval"
                break
            else:
                step["status"] = "failed"
                plan["status"] = "failed"
                break

            results.append({
                "step": step["step_number"],
                "skill": skill_name,
                "status": step["status"],
                "result": result.message
            })

        # Check if all steps completed
        if all(s["status"] == "completed" for s in plan["steps"]):
            plan["status"] = "completed"
            plan["completed_at"] = datetime.now().isoformat()

        # Save updated plan
        with open(plan_file, 'w') as f:
            json.dump(plan, f, indent=2)

        return {
            "success": plan["status"] in ["completed", "pending_approval"],
            "plan_id": plan_id,
            "status": plan["status"],
            "results": results
        }
