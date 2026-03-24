"""
Base Agent Framework
All agents inherit from the Agent base class.
"""

import json
import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import EVENTS_DIR, LOGS_DIR


class EventType(Enum):
    EMAIL_RECEIVED = "email_received"
    EMAIL_SENT = "email_sent"
    WHATSAPP_MESSAGE = "whatsapp_message"
    LINKEDIN_NOTIFICATION = "linkedin_notification"
    LINKEDIN_ENGAGEMENT = "linkedin_engagement"
    LINKEDIN_MESSAGE = "linkedin_message"
    SCHEDULED_TRIGGER = "scheduled_trigger"
    APPROVAL_RESPONSE = "approval_response"
    SYSTEM_EVENT = "system_event"


class EventPriority(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


@dataclass
class Event:
    """Structured event from a watcher agent."""
    event_id: str
    event_type: EventType
    source: str
    timestamp: str
    priority: EventPriority
    data: Dict[str, Any]
    processed: bool = False
    processing_result: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "source": self.source,
            "timestamp": self.timestamp,
            "priority": self.priority.value,
            "data": self.data,
            "processed": self.processed,
            "processing_result": self.processing_result
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Event":
        return cls(
            event_id=data["event_id"],
            event_type=EventType(data["event_type"]),
            source=data["source"],
            timestamp=data["timestamp"],
            priority=EventPriority(data["priority"]),
            data=data["data"],
            processed=data.get("processed", False),
            processing_result=data.get("processing_result")
        )

    def save(self):
        """Save event to events directory."""
        event_file = EVENTS_DIR / f"{self.event_id}.json"
        with open(event_file, 'w') as f:
            f.write(self.to_json())

    @classmethod
    def load(cls, event_id: str) -> Optional["Event"]:
        """Load event from events directory."""
        event_file = EVENTS_DIR / f"{event_id}.json"
        if event_file.exists():
            with open(event_file, 'r') as f:
                return cls.from_dict(json.load(f))
        return None


class Agent(ABC):
    """Base class for all agents."""

    name: str = "base_agent"
    description: str = "Base agent class"

    def __init__(self):
        self.logger = logging.getLogger(f"agent.{self.name}")
        self._setup_logging()

    def _setup_logging(self):
        """Configure logging for the agent."""
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)
        self.logger.setLevel(logging.INFO)

    def generate_event_id(self) -> str:
        """Generate unique event ID."""
        return f"{self.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"

    def create_event(
        self,
        event_type: EventType,
        data: Dict[str, Any],
        priority: EventPriority = EventPriority.MEDIUM
    ) -> Event:
        """Create a new event."""
        event = Event(
            event_id=self.generate_event_id(),
            event_type=event_type,
            source=self.name,
            timestamp=datetime.now().isoformat(),
            priority=priority,
            data=data
        )
        event.save()
        self.logger.info(f"Created event: {event.event_id}")
        return event

    def log_action(self, action: str, details: Optional[Dict[str, Any]] = None):
        """Log an agent action."""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "agent": self.name,
            "action": action,
            "details": details or {}
        }

        log_file = LOGS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_agent_actions.json"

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

    @abstractmethod
    def run(self) -> List[Event]:
        """Run the agent's main loop once and return detected events."""
        pass

    @abstractmethod
    def check_for_events(self) -> List[Event]:
        """Check for new events without running the full loop."""
        pass


class WatcherAgent(Agent):
    """Base class for watcher agents that monitor external services."""

    poll_interval_seconds: int = 60
    last_check_timestamp: Optional[str] = None

    def __init__(self):
        super().__init__()
        self._load_state()

    def _get_state_file(self) -> Path:
        """Get path to agent state file."""
        return EVENTS_DIR / f".{self.name}_state.json"

    def _load_state(self):
        """Load agent state from file."""
        state_file = self._get_state_file()
        if state_file.exists():
            with open(state_file, 'r') as f:
                state = json.load(f)
                self.last_check_timestamp = state.get("last_check_timestamp")

    def _save_state(self):
        """Save agent state to file."""
        state_file = self._get_state_file()
        state = {
            "last_check_timestamp": self.last_check_timestamp,
            "agent_name": self.name
        }
        with open(state_file, 'w') as f:
            json.dump(state, f, indent=2)

    def update_last_check(self):
        """Update last check timestamp."""
        self.last_check_timestamp = datetime.now().isoformat()
        self._save_state()

    def run(self) -> List[Event]:
        """Run the watcher once."""
        self.logger.info(f"Running {self.name} watcher...")
        events = self.check_for_events()
        self.update_last_check()
        self.logger.info(f"Found {len(events)} events")
        return events
