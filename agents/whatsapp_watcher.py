"""
WhatsApp Watcher Agent
Monitors WhatsApp Business API for incoming messages.
"""

import json
import requests
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import WatcherAgent, Event, EventType, EventPriority

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import WHATSAPP_API_TOKEN, WHATSAPP_PHONE_NUMBER_ID


class WhatsAppWatcher(WatcherAgent):
    """Watches WhatsApp Business API for incoming messages."""

    name = "whatsapp_watcher"
    description = "Monitors WhatsApp Business API for incoming messages"
    poll_interval_seconds = 30

    def __init__(self):
        super().__init__()
        self.api_token = WHATSAPP_API_TOKEN
        self.phone_number_id = WHATSAPP_PHONE_NUMBER_ID
        self.processed_message_ids: set = set()
        self._load_processed_ids()

    def _load_processed_ids(self):
        """Load previously processed message IDs."""
        state_file = self._get_state_file()
        if state_file.exists():
            with open(state_file, 'r') as f:
                state = json.load(f)
                self.processed_message_ids = set(state.get("processed_ids", []))

    def _save_processed_ids(self):
        """Save processed message IDs."""
        state_file = self._get_state_file()
        state = {
            "last_check_timestamp": self.last_check_timestamp,
            "agent_name": self.name,
            "processed_ids": list(self.processed_message_ids)[-500:]
        }
        with open(state_file, 'w') as f:
            json.dump(state, f, indent=2)

    def _determine_priority(self, message: Dict[str, Any]) -> EventPriority:
        """Determine message priority based on content."""
        text = message.get('text', {}).get('body', '').lower()

        # Urgent keywords
        urgent_keywords = ['urgent', 'asap', 'emergency', 'help', 'important']
        if any(kw in text for kw in urgent_keywords):
            return EventPriority.URGENT

        # Question marks often indicate requests
        if '?' in text:
            return EventPriority.HIGH

        # Business keywords
        business_keywords = ['meeting', 'schedule', 'deadline', 'payment', 'invoice']
        if any(kw in text for kw in business_keywords):
            return EventPriority.HIGH

        return EventPriority.MEDIUM

    def check_for_events(self) -> List[Event]:
        """
        Check for new WhatsApp messages.

        Note: WhatsApp Business API uses webhooks for incoming messages.
        This method provides a polling mechanism for when webhooks aren't set up,
        and also checks for any cached/queued messages.
        """
        events = []

        if not self.api_token or not self.phone_number_id:
            self.logger.warning("WhatsApp API not configured")
            self.log_action("check_whatsapp_skipped", {"reason": "not_configured"})
            return events

        # In production, WhatsApp messages come via webhook
        # This checks a local queue file that webhooks can write to
        queue_file = Path(__file__).parent.parent / "events" / ".whatsapp_queue.json"

        if queue_file.exists():
            try:
                with open(queue_file, 'r') as f:
                    queued_messages = json.load(f)

                for message in queued_messages:
                    msg_id = message.get('id')

                    if msg_id in self.processed_message_ids:
                        continue

                    event_data = {
                        "message_id": msg_id,
                        "from": message.get('from', ''),
                        "timestamp": message.get('timestamp', ''),
                        "type": message.get('type', 'text'),
                        "text": message.get('text', {}).get('body', ''),
                        "contact_name": message.get('contact_name', ''),
                        "raw_message": message
                    }

                    priority = self._determine_priority(message)

                    event = self.create_event(
                        event_type=EventType.WHATSAPP_MESSAGE,
                        data=event_data,
                        priority=priority
                    )

                    events.append(event)
                    self.processed_message_ids.add(msg_id)

                    self.log_action("whatsapp_message_detected", {
                        "message_id": msg_id,
                        "from": message.get('from'),
                        "priority": priority.value
                    })

                # Clear processed messages from queue
                remaining = [m for m in queued_messages if m.get('id') not in self.processed_message_ids]
                with open(queue_file, 'w') as f:
                    json.dump(remaining, f, indent=2)

                self._save_processed_ids()

            except Exception as e:
                self.logger.error(f"Error processing WhatsApp queue: {str(e)}")
                self.log_action("check_whatsapp_error", {"error": str(e)})

        return events

    def send_message(self, to: str, message: str) -> Dict[str, Any]:
        """Send a WhatsApp message (requires approval)."""
        if not self.api_token or not self.phone_number_id:
            return {"success": False, "error": "WhatsApp API not configured"}

        url = f"https://graph.facebook.com/v17.0/{self.phone_number_id}/messages"

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json"
        }

        payload = {
            "messaging_product": "whatsapp",
            "to": to,
            "type": "text",
            "text": {"body": message}
        }

        try:
            response = requests.post(url, headers=headers, json=payload)
            response_data = response.json()

            if response.status_code == 200:
                return {
                    "success": True,
                    "message_id": response_data.get('messages', [{}])[0].get('id'),
                    "to": to
                }
            else:
                return {
                    "success": False,
                    "error": response_data.get('error', {}).get('message', 'Unknown error')
                }

        except Exception as e:
            return {"success": False, "error": str(e)}


class WhatsAppWebhookHandler:
    """
    Handler for WhatsApp webhook events.
    This can be used with a Flask/FastAPI server to receive real-time messages.
    """

    def __init__(self, verify_token: str = "silver_verify_token"):
        self.verify_token = verify_token
        self.queue_file = Path(__file__).parent.parent / "events" / ".whatsapp_queue.json"

    def verify_webhook(self, mode: str, token: str, challenge: str) -> Optional[str]:
        """Verify webhook subscription."""
        if mode == "subscribe" and token == self.verify_token:
            return challenge
        return None

    def handle_webhook(self, payload: Dict[str, Any]) -> bool:
        """Handle incoming webhook payload."""
        try:
            entry = payload.get('entry', [{}])[0]
            changes = entry.get('changes', [{}])[0]
            value = changes.get('value', {})
            messages = value.get('messages', [])

            if not messages:
                return True

            # Load existing queue
            queue = []
            if self.queue_file.exists():
                with open(self.queue_file, 'r') as f:
                    queue = json.load(f)

            # Add new messages to queue
            contacts = value.get('contacts', [])
            contact_name = contacts[0].get('profile', {}).get('name', '') if contacts else ''

            for message in messages:
                message['contact_name'] = contact_name
                queue.append(message)

            # Save queue
            with open(self.queue_file, 'w') as f:
                json.dump(queue, f, indent=2)

            return True

        except Exception as e:
            print(f"Webhook handler error: {e}")
            return False
