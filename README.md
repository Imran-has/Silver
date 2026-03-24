# Silver Tier - Personal AI Employee

Autonomous AI employee system with external integrations, human-in-the-loop approval, and scheduled execution.

## Architecture

```
silver/
├── agents/           # Watcher and Planner agents
│   ├── gmail_watcher.py
│   ├── whatsapp_watcher.py
│   ├── linkedin_watcher.py
│   └── planner.py
├── skills/           # Agent Skills (all AI functionality)
│   ├── email_skills.py
│   ├── linkedin_skills.py
│   ├── approval_skills.py
│   ├── logging_skills.py
│   └── scheduling_skills.py
├── mcp/              # MCP Server implementation
│   └── email_server.py
├── scheduler/        # Scheduling utilities
│   ├── run_watchers.py
│   └── setup_schedule.py
├── config/           # Configuration
├── plans/            # Generated execution plans
├── events/           # Detected events
├── pending_approval/ # Approval requests
├── logs/             # Action logs
└── main.py           # Main orchestrator
```

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

Create a `.env` file or set environment variables:

```bash
# Claude API (for intelligent reasoning)
export ANTHROPIC_API_KEY="your-api-key"

# Gmail API
export GMAIL_CREDENTIALS_PATH="config/gmail_credentials.json"
export GMAIL_TOKEN_PATH="config/gmail_token.json"

# LinkedIn API
export LINKEDIN_ACCESS_TOKEN="your-token"
export LINKEDIN_PERSON_URN="your-urn"

# WhatsApp Business API
export WHATSAPP_API_TOKEN="your-token"
export WHATSAPP_PHONE_NUMBER_ID="your-phone-id"
```

### 3. Run the Orchestrator

```bash
# Run continuously
python main.py run

# Run once (for testing)
python main.py run --once

# Run specific watcher
python main.py watcher gmail

# Show status
python main.py status

# List available skills
python main.py skills
```

### 4. Setup Scheduled Execution

```bash
# Setup cron/Task Scheduler
python scheduler/setup_schedule.py setup

# Show current schedules
python scheduler/setup_schedule.py show

# Remove schedules
python scheduler/setup_schedule.py remove
```

### 5. Start MCP Server

```bash
python main.py mcp
```

## Components

### Watcher Agents

Monitor external services and detect meaningful events:

- **Gmail Watcher**: Monitors inbox for new emails
- **WhatsApp Watcher**: Monitors WhatsApp Business API messages
- **LinkedIn Watcher**: Monitors notifications, engagement, and messages

### Planner Agent

Implements Claude-style reasoning loop:

1. Analyzes incoming events
2. Determines required actions
3. Assesses risk levels
4. Creates execution plans (saved as `Plan.md`)
5. Handles approval workflow

### Agent Skills

All AI functionality is implemented as Skills:

| Skill | Description | Requires Approval |
|-------|-------------|-------------------|
| `send_email` | Send email via Gmail | Yes |
| `draft_email` | Draft email without sending | No |
| `post_linkedin` | Post to LinkedIn | Yes |
| `generate_linkedin_content` | Generate LinkedIn content | No |
| `request_approval` | Create approval request | No |
| `check_approval` | Check approval status | No |
| `log_action` | Log action to audit trail | No |
| `schedule_task` | Schedule recurring task | Yes |

### MCP Server

Provides email functionality via Model Context Protocol:

- `send_email` - Send email (requires approval)
- `draft_email` - Draft email
- `check_email_approval` - Check approval status

### Human-in-the-Loop Approval

Sensitive actions require human approval:

1. Agent creates approval request in `pending_approval/`
2. Human edits the `.md` file to approve/reject
3. Agent checks for decisions and proceeds

## Workflow

```
[External Service] → [Watcher Agent] → [Event]
                                          ↓
                                    [Planner Agent]
                                          ↓
                                    [Execution Plan]
                                          ↓
                              [Approval Required?]
                                    ↙         ↘
                                 Yes           No
                                  ↓             ↓
                         [Pending Approval]   [Execute]
                                  ↓
                           [Human Review]
                                  ↓
                              [Execute]
```

## Configuration

### Risk Levels

| Level | Description | Requires Approval |
|-------|-------------|-------------------|
| `low` | Safe, internal operations | No |
| `medium` | External communication | Yes |
| `high` | Financial, irreversible actions | Yes |
| `critical` | Major business impact | Yes |

### Poll Intervals

| Watcher | Default Interval |
|---------|------------------|
| Gmail | 60 seconds |
| WhatsApp | 30 seconds |
| LinkedIn | 300 seconds |

## Extending

### Adding New Skills

```python
from skills.base import Skill, SkillResult, SkillStatus, RiskLevel, skill

@skill
class MyNewSkill(Skill):
    name = "my_new_skill"
    description = "Does something useful"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs):
        # Validate input
        return True, "Valid"

    def execute(self, **kwargs):
        # Do the work
        return SkillResult(
            status=SkillStatus.SUCCESS,
            message="Done!",
            data={"result": "..."}
        )
```

### Adding New Watchers

```python
from agents.base import WatcherAgent, Event, EventType, EventPriority

class MyWatcher(WatcherAgent):
    name = "my_watcher"
    description = "Watches something"
    poll_interval_seconds = 60

    def check_for_events(self):
        events = []
        # Check for events...
        event = self.create_event(
            event_type=EventType.SYSTEM_EVENT,
            data={"...": "..."},
            priority=EventPriority.MEDIUM
        )
        events.append(event)
        return events
```

## Troubleshooting

### Gmail Authentication

1. Create OAuth 2.0 credentials in Google Cloud Console
2. Download `credentials.json` to `config/gmail_credentials.json`
3. Run the orchestrator - it will prompt for authorization

### LinkedIn API

LinkedIn API requires approved app with appropriate scopes:
- `w_member_social` for posting
- `r_liteprofile` for basic info
- `r_organization_social` for company pages

### WhatsApp Business API

Requires WhatsApp Business API access through Meta Business Suite.
