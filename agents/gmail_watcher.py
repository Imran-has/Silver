"""
Gmail Watcher Agent
Monitors incoming emails and creates structured events.
"""

import base64
import json
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import WatcherAgent, Event, EventType, EventPriority

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import GMAIL_CREDENTIALS_PATH, GMAIL_TOKEN_PATH, GMAIL_WATCH_LABEL


class GmailWatcher(WatcherAgent):
    """Watches Gmail inbox for new emails."""

    name = "gmail_watcher"
    description = "Monitors Gmail inbox for new emails"
    poll_interval_seconds = 60

    def __init__(self):
        super().__init__()
        self.credentials_path = Path(GMAIL_CREDENTIALS_PATH)
        self.token_path = Path(GMAIL_TOKEN_PATH)
        self.service = None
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
            "processed_ids": list(self.processed_message_ids)[-1000:]  # Keep last 1000
        }
        with open(state_file, 'w') as f:
            json.dump(state, f, indent=2)

    def _get_gmail_service(self):
        """Get authenticated Gmail service."""
        if self.service:
            return self.service, None

        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError:
            return None, "Google API client libraries not installed. Run: pip install google-auth-oauthlib google-api-python-client"

        SCOPES = [
            'https://www.googleapis.com/auth/gmail.readonly',
            'https://www.googleapis.com/auth/gmail.send'
        ]

        creds = None

        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    self.logger.warning(f"Token refresh failed: {e}")
                    creds = None

            if not creds:
                if self.credentials_path.exists():
                    flow = InstalledAppFlow.from_client_secrets_file(
                        str(self.credentials_path), SCOPES
                    )
                    creds = flow.run_local_server(port=0)
                    with open(self.token_path, 'w') as token:
                        token.write(creds.to_json())
                else:
                    return None, f"Gmail credentials not found at {self.credentials_path}"

        self.service = build('gmail', 'v1', credentials=creds)
        return self.service, None

    def _parse_email_headers(self, headers: List[Dict]) -> Dict[str, str]:
        """Parse email headers into a dictionary."""
        header_dict = {}
        for header in headers:
            name = header.get('name', '').lower()
            value = header.get('value', '')
            header_dict[name] = value
        return header_dict

    def _determine_priority(self, headers: Dict[str, str], body: str) -> EventPriority:
        """Determine email priority based on content and headers."""
        subject = headers.get('subject', '').lower()
        sender = headers.get('from', '').lower()

        # High priority keywords
        urgent_keywords = ['urgent', 'asap', 'immediate', 'critical', 'important']
        if any(kw in subject for kw in urgent_keywords):
            return EventPriority.HIGH

        # Check for reply requests
        if 'please reply' in body.lower() or 'action required' in subject:
            return EventPriority.HIGH

        # Check for known important senders (could be configured)
        vip_domains = ['client.com', 'important.com']
        if any(domain in sender for domain in vip_domains):
            return EventPriority.HIGH

        return EventPriority.MEDIUM

    def _extract_body(self, payload: Dict) -> str:
        """Extract email body from payload."""
        body = ""

        if 'body' in payload and payload['body'].get('data'):
            body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8', errors='ignore')
        elif 'parts' in payload:
            for part in payload['parts']:
                mime_type = part.get('mimeType', '')
                if mime_type == 'text/plain':
                    if 'body' in part and part['body'].get('data'):
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')
                        break
                elif mime_type == 'text/html' and not body:
                    if 'body' in part and part['body'].get('data'):
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')

        return body[:5000]  # Truncate to prevent huge events

    def check_for_events(self) -> List[Event]:
        """Check for new emails and create events."""
        events = []

        service, error = self._get_gmail_service()
        if error:
            self.logger.error(f"Gmail service error: {error}")
            self.log_action("check_emails_failed", {"error": error})
            return events

        try:
            # Query for unread emails
            query = f'label:{GMAIL_WATCH_LABEL} is:unread'

            results = service.users().messages().list(
                userId='me',
                q=query,
                maxResults=20
            ).execute()

            messages = results.get('messages', [])

            for msg_info in messages:
                msg_id = msg_info['id']

                # Skip already processed messages
                if msg_id in self.processed_message_ids:
                    continue

                # Get full message
                message = service.users().messages().get(
                    userId='me',
                    id=msg_id,
                    format='full'
                ).execute()

                # Parse message
                payload = message.get('payload', {})
                headers = self._parse_email_headers(payload.get('headers', []))
                body = self._extract_body(payload)

                # Create event
                event_data = {
                    "message_id": msg_id,
                    "thread_id": message.get('threadId'),
                    "from": headers.get('from', ''),
                    "to": headers.get('to', ''),
                    "cc": headers.get('cc', ''),
                    "subject": headers.get('subject', ''),
                    "date": headers.get('date', ''),
                    "body_preview": body[:1000],
                    "labels": message.get('labelIds', []),
                    "snippet": message.get('snippet', '')
                }

                priority = self._determine_priority(headers, body)

                event = self.create_event(
                    event_type=EventType.EMAIL_RECEIVED,
                    data=event_data,
                    priority=priority
                )

                events.append(event)
                self.processed_message_ids.add(msg_id)

                self.log_action("email_detected", {
                    "message_id": msg_id,
                    "from": headers.get('from'),
                    "subject": headers.get('subject'),
                    "priority": priority.value
                })

            self._save_processed_ids()

        except Exception as e:
            self.logger.error(f"Error checking emails: {str(e)}")
            self.log_action("check_emails_error", {"error": str(e)})

        return events

    def mark_as_read(self, message_id: str) -> bool:
        """Mark a message as read."""
        service, error = self._get_gmail_service()
        if error:
            return False

        try:
            service.users().messages().modify(
                userId='me',
                id=message_id,
                body={'removeLabelIds': ['UNREAD']}
            ).execute()
            return True
        except Exception as e:
            self.logger.error(f"Error marking as read: {str(e)}")
            return False
