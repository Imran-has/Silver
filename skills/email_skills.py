"""
Email Skills
Skills for drafting and sending emails via Gmail API.
"""

import base64
import json
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from typing import Any, Dict, Optional

from .base import Skill, SkillResult, SkillStatus, RiskLevel, skill

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import GMAIL_CREDENTIALS_PATH, GMAIL_TOKEN_PATH


@skill
class DraftEmailSkill(Skill):
    """Skill to draft an email (does not send)."""

    name = "draft_email"
    description = "Draft an email without sending it"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        required = ["to", "subject", "body"]
        for param in required:
            if param not in kwargs or not kwargs[param]:
                return False, f"Missing required parameter: {param}"
        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        to = kwargs.get("to")
        subject = kwargs.get("subject")
        body = kwargs.get("body")
        cc = kwargs.get("cc", "")
        bcc = kwargs.get("bcc", "")

        draft = {
            "to": to,
            "cc": cc,
            "bcc": bcc,
            "subject": subject,
            "body": body,
            "status": "draft"
        }

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message="Email drafted successfully",
            data={"draft": draft}
        )


@skill
class SendEmailSkill(Skill):
    """Skill to send an email via Gmail API."""

    name = "send_email"
    description = "Send an email via Gmail API"
    risk_level = RiskLevel.MEDIUM
    requires_approval = True

    def _validate_config(self):
        """Check if Gmail credentials are configured."""
        self.credentials_path = Path(GMAIL_CREDENTIALS_PATH)
        self.token_path = Path(GMAIL_TOKEN_PATH)

    def _get_gmail_service(self):
        """Get authenticated Gmail service."""
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError:
            return None, "Google API client libraries not installed"

        SCOPES = ['https://www.googleapis.com/auth/gmail.send']
        creds = None

        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            elif self.credentials_path.exists():
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path), SCOPES
                )
                creds = flow.run_local_server(port=0)
                with open(self.token_path, 'w') as token:
                    token.write(creds.to_json())
            else:
                return None, f"Gmail credentials not found at {self.credentials_path}"

        service = build('gmail', 'v1', credentials=creds)
        return service, None

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        required = ["to", "subject", "body"]
        for param in required:
            if param not in kwargs or not kwargs[param]:
                return False, f"Missing required parameter: {param}"

        # Validate email format
        to = kwargs.get("to")
        if "@" not in to:
            return False, "Invalid email address format"

        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        to = kwargs.get("to")
        subject = kwargs.get("subject")
        body = kwargs.get("body")
        cc = kwargs.get("cc", "")
        html = kwargs.get("html", False)

        # Get Gmail service
        service, error = self._get_gmail_service()
        if error:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Failed to initialize Gmail: {error}",
                data={"email_data": {"to": to, "subject": subject}}
            )

        try:
            # Create message
            if html:
                message = MIMEMultipart('alternative')
                message.attach(MIMEText(body, 'plain'))
                message.attach(MIMEText(body, 'html'))
            else:
                message = MIMEText(body)

            message['to'] = to
            message['subject'] = subject
            if cc:
                message['cc'] = cc

            # Encode and send
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
            send_result = service.users().messages().send(
                userId='me',
                body={'raw': raw}
            ).execute()

            return SkillResult(
                status=SkillStatus.SUCCESS,
                message=f"Email sent successfully to {to}",
                data={
                    "message_id": send_result.get('id'),
                    "thread_id": send_result.get('threadId'),
                    "to": to,
                    "subject": subject
                }
            )

        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Failed to send email: {str(e)}",
                data={"to": to, "subject": subject, "error": str(e)}
            )

    def get_approval_request(self, **kwargs) -> Dict[str, Any]:
        """Generate detailed approval request for email sending."""
        base_request = super().get_approval_request(**kwargs)
        base_request.update({
            "action_summary": f"Send email to {kwargs.get('to')}",
            "email_preview": {
                "to": kwargs.get("to"),
                "cc": kwargs.get("cc", ""),
                "subject": kwargs.get("subject"),
                "body_preview": kwargs.get("body", "")[:500] + ("..." if len(kwargs.get("body", "")) > 500 else "")
            }
        })
        return base_request
