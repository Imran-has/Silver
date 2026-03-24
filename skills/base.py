"""
Base Skill Framework
All Agent Skills inherit from the Skill base class.
"""

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import LOGS_DIR, RISK_LEVELS, APPROVAL_REQUIRED_SKILLS


class RiskLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SkillStatus(Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    PENDING_APPROVAL = "pending_approval"
    CANCELLED = "cancelled"


@dataclass
class SkillResult:
    """Result of a skill execution."""
    status: SkillStatus
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    approval_id: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "message": self.message,
            "data": self.data,
            "approval_id": self.approval_id,
            "timestamp": self.timestamp
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)


class Skill(ABC):
    """
    Base class for all Agent Skills.
    Every AI functionality must be implemented as a Skill.
    """

    name: str = "base_skill"
    description: str = "Base skill class"
    risk_level: RiskLevel = RiskLevel.LOW
    requires_approval: bool = False

    def __init__(self):
        self.logger = logging.getLogger(f"skill.{self.name}")
        self._validate_config()

    def _validate_config(self):
        """Validate that required configuration is present."""
        pass

    @property
    def needs_approval(self) -> bool:
        """Check if this skill requires human approval."""
        if self.name in APPROVAL_REQUIRED_SKILLS:
            return True
        risk_config = RISK_LEVELS.get(self.risk_level.value, {})
        return risk_config.get("requires_approval", False) or self.requires_approval

    @abstractmethod
    def execute(self, **kwargs) -> SkillResult:
        """Execute the skill with given parameters."""
        pass

    @abstractmethod
    def validate_params(self, **kwargs) -> tuple[bool, str]:
        """Validate input parameters before execution."""
        pass

    def get_approval_request(self, **kwargs) -> Dict[str, Any]:
        """Generate approval request data for this skill execution."""
        return {
            "skill_name": self.name,
            "skill_description": self.description,
            "risk_level": self.risk_level.value,
            "parameters": kwargs,
            "requested_at": datetime.now().isoformat()
        }

    def log_execution(self, result: SkillResult, **kwargs):
        """Log skill execution to the logs directory."""
        log_entry = {
            "skill": self.name,
            "timestamp": datetime.now().isoformat(),
            "parameters": {k: str(v)[:500] for k, v in kwargs.items()},
            "result": result.to_dict()
        }

        log_file = LOGS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_skill_executions.json"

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

        self.logger.info(f"Skill {self.name} executed: {result.status.value}")

    def run(self, **kwargs) -> SkillResult:
        """
        Main entry point for skill execution.
        Handles validation, approval checks, and logging.
        """
        # Validate parameters
        is_valid, validation_msg = self.validate_params(**kwargs)
        if not is_valid:
            result = SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Validation failed: {validation_msg}"
            )
            self.log_execution(result, **kwargs)
            return result

        # Check if approval is needed but not provided
        if self.needs_approval and not kwargs.get("_approved", False):
            # Return pending approval status
            approval_request = self.get_approval_request(**kwargs)
            result = SkillResult(
                status=SkillStatus.PENDING_APPROVAL,
                message=f"Skill '{self.name}' requires human approval before execution",
                data={"approval_request": approval_request}
            )
            self.log_execution(result, **kwargs)
            return result

        # Execute the skill
        try:
            result = self.execute(**kwargs)
        except Exception as e:
            self.logger.error(f"Skill execution failed: {str(e)}")
            result = SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Execution error: {str(e)}"
            )

        self.log_execution(result, **kwargs)
        return result


class SkillRegistry:
    """Registry to manage all available skills."""

    _instance = None
    _skills: Dict[str, Type[Skill]] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def register(cls, skill_class: Type[Skill]):
        """Register a skill class."""
        cls._skills[skill_class.name] = skill_class
        return skill_class

    @classmethod
    def get(cls, skill_name: str) -> Optional[Type[Skill]]:
        """Get a skill class by name."""
        return cls._skills.get(skill_name)

    @classmethod
    def get_instance(cls, skill_name: str) -> Optional[Skill]:
        """Get an instance of a skill by name."""
        skill_class = cls.get(skill_name)
        if skill_class:
            return skill_class()
        return None

    @classmethod
    def list_skills(cls) -> List[Dict[str, Any]]:
        """List all registered skills."""
        return [
            {
                "name": skill.name,
                "description": skill.description,
                "risk_level": skill.risk_level.value,
                "requires_approval": skill.requires_approval
            }
            for skill in cls._skills.values()
        ]

    @classmethod
    def execute_skill(cls, skill_name: str, **kwargs) -> SkillResult:
        """Execute a skill by name."""
        skill = cls.get_instance(skill_name)
        if not skill:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Skill '{skill_name}' not found"
            )
        return skill.run(**kwargs)


def skill(cls):
    """Decorator to register a skill class."""
    SkillRegistry.register(cls)
    return cls
