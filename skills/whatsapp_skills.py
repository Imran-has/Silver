"""
WhatsApp Skills
Skills for sending WhatsApp messages via Business API.
"""

import json
import requests
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .base import Skill, SkillResult, SkillStatus, RiskLevel, skill

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import WHATSAPP_API_TOKEN, WHATSAPP_PHONE_NUMBER_ID


@skill
class SendWhatsAppSkill(Skill):
    """Skill to send WhatsApp messages via Business API."""

    name = "send_whatsapp"
    description = "Send a WhatsApp message via Business API"
    risk_level = RiskLevel.MEDIUM
    requires_approval = True

    def _validate_config(self):
        if not WHATSAPP_API_TOKEN:
            self.logger.warning("WHATSAPP_API_TOKEN not configured")
        if not WHATSAPP_PHONE_NUMBER_ID:
            self.logger.warning("WHATSAPP_PHONE_NUMBER_ID not configured")

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("to"):
            return False, "Recipient phone number (to) is required"
        if not kwargs.get("message"):
            return False, "Message content is required"

        if not WHATSAPP_API_TOKEN:
            return False, "WhatsApp API token not configured"
        if not WHATSAPP_PHONE_NUMBER_ID:
            return False, "WhatsApp phone number ID not configured"

        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        to = kwargs.get("to")
        message = kwargs.get("message")
        message_type = kwargs.get("type", "text")

        url = f"https://graph.facebook.com/v17.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"

        headers = {
            "Authorization": f"Bearer {WHATSAPP_API_TOKEN}",
            "Content-Type": "application/json"
        }

        if message_type == "text":
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"body": message}
            }
        elif message_type == "template":
            template_name = kwargs.get("template_name", "hello_world")
            language_code = kwargs.get("language_code", "en_US")
            payload = {
                "messaging_product": "whatsapp",
                "to": to,
                "type": "template",
                "template": {
                    "name": template_name,
                    "language": {"code": language_code}
                }
            }
        else:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Unsupported message type: {message_type}"
            )

        try:
            response = requests.post(url, headers=headers, json=payload)
            response_data = response.json()

            if response.status_code == 200:
                message_id = response_data.get('messages', [{}])[0].get('id', 'unknown')
                return SkillResult(
                    status=SkillStatus.SUCCESS,
                    message=f"WhatsApp message sent to {to}",
                    data={
                        "message_id": message_id,
                        "to": to,
                        "sent_at": datetime.now().isoformat()
                    }
                )
            else:
                error_msg = response_data.get('error', {}).get('message', 'Unknown error')
                return SkillResult(
                    status=SkillStatus.FAILURE,
                    message=f"WhatsApp API error: {error_msg}",
                    data={
                        "status_code": response.status_code,
                        "error": error_msg,
                        "to": to
                    }
                )

        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Failed to send WhatsApp message: {str(e)}",
                data={"error": str(e), "to": to}
            )

    def get_approval_request(self, **kwargs) -> Dict[str, Any]:
        """Generate detailed approval request for WhatsApp message."""
        base_request = super().get_approval_request(**kwargs)
        base_request.update({
            "action_summary": f"Send WhatsApp message to {kwargs.get('to')}",
            "message_preview": {
                "to": kwargs.get("to"),
                "message": kwargs.get("message", "")[:500],
                "type": kwargs.get("type", "text")
            }
        })
        return base_request


@skill
class DraftWhatsAppSkill(Skill):
    """Skill to draft a WhatsApp message without sending."""

    name = "draft_whatsapp"
    description = "Draft a WhatsApp message without sending"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("to"):
            return False, "Recipient (to) is required"
        if not kwargs.get("message"):
            return False, "Message is required"
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        draft = {
            "to": kwargs.get("to"),
            "message": kwargs.get("message"),
            "type": kwargs.get("type", "text"),
            "status": "draft",
            "created_at": datetime.now().isoformat()
        }

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message="WhatsApp message drafted",
            data={"draft": draft}
        )
