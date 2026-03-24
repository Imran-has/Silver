"""
LinkedIn Watcher Agent
Monitors LinkedIn for notifications, engagement, and messages.
"""

import json
import requests
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import WatcherAgent, Event, EventType, EventPriority

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import LINKEDIN_ACCESS_TOKEN, LINKEDIN_PERSON_URN


class LinkedInWatcher(WatcherAgent):
    """Watches LinkedIn for notifications and engagement."""

    name = "linkedin_watcher"
    description = "Monitors LinkedIn for notifications, engagement, and messages"
    poll_interval_seconds = 300  # 5 minutes

    def __init__(self):
        super().__init__()
        self.access_token = LINKEDIN_ACCESS_TOKEN
        self.person_urn = LINKEDIN_PERSON_URN
        self.processed_activity_ids: set = set()
        self._load_processed_ids()

    def _load_processed_ids(self):
        """Load previously processed activity IDs."""
        state_file = self._get_state_file()
        if state_file.exists():
            with open(state_file, 'r') as f:
                state = json.load(f)
                self.processed_activity_ids = set(state.get("processed_ids", []))

    def _save_processed_ids(self):
        """Save processed activity IDs."""
        state_file = self._get_state_file()
        state = {
            "last_check_timestamp": self.last_check_timestamp,
            "agent_name": self.name,
            "processed_ids": list(self.processed_activity_ids)[-500:]
        }
        with open(state_file, 'w') as f:
            json.dump(state, f, indent=2)

    def _get_headers(self) -> Dict[str, str]:
        """Get API headers."""
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "X-Restli-Protocol-Version": "2.0.0"
        }

    def _determine_priority(self, activity_type: str, data: Dict) -> EventPriority:
        """Determine activity priority."""
        # High priority for direct messages and mentions
        if activity_type in ["message", "mention"]:
            return EventPriority.HIGH

        # High priority for connection requests
        if activity_type == "connection_request":
            return EventPriority.HIGH

        # Medium for comments and reactions
        if activity_type in ["comment", "reaction"]:
            return EventPriority.MEDIUM

        return EventPriority.LOW

    def _check_notifications(self) -> List[Dict[str, Any]]:
        """Check LinkedIn notifications API."""
        if not self.access_token:
            return []

        # Note: LinkedIn API has limited notification access
        # This is a simplified version that may need adjustments based on API access level
        notifications = []

        try:
            # Get user's recent posts to check engagement
            url = "https://api.linkedin.com/v2/shares"
            params = {
                "q": "owners",
                "owners": f"urn:li:person:{self.person_urn}",
                "count": 10
            }

            response = requests.get(url, headers=self._get_headers(), params=params)

            if response.status_code == 200:
                data = response.json()
                elements = data.get('elements', [])

                for share in elements:
                    share_id = share.get('id', '')

                    # Get social actions (likes, comments) for the share
                    activity_url = f"https://api.linkedin.com/v2/socialActions/{share_id}"
                    activity_response = requests.get(activity_url, headers=self._get_headers())

                    if activity_response.status_code == 200:
                        actions = activity_response.json()
                        likes_count = actions.get('likesSummary', {}).get('totalLikes', 0)
                        comments_count = actions.get('commentsSummary', {}).get('totalFirstLevelComments', 0)

                        # Create notification for significant engagement
                        if likes_count > 0 or comments_count > 0:
                            notifications.append({
                                "type": "post_engagement",
                                "share_id": share_id,
                                "likes": likes_count,
                                "comments": comments_count,
                                "text_preview": share.get('text', {}).get('text', '')[:200]
                            })

        except Exception as e:
            self.logger.error(f"Error checking LinkedIn notifications: {str(e)}")

        return notifications

    def _check_messages(self) -> List[Dict[str, Any]]:
        """Check LinkedIn messages (if API access allows)."""
        messages = []

        # LinkedIn Messaging API has strict access requirements
        # This checks a local queue file for integration with other tools
        queue_file = Path(__file__).parent.parent / "events" / ".linkedin_messages_queue.json"

        if queue_file.exists():
            try:
                with open(queue_file, 'r') as f:
                    queued_messages = json.load(f)
                messages = queued_messages

                # Clear the queue
                with open(queue_file, 'w') as f:
                    json.dump([], f)

            except Exception as e:
                self.logger.error(f"Error reading LinkedIn messages queue: {str(e)}")

        return messages

    def _check_connection_requests(self) -> List[Dict[str, Any]]:
        """Check for pending connection requests."""
        requests_list = []

        if not self.access_token:
            return requests_list

        try:
            url = "https://api.linkedin.com/v2/invitations"
            params = {
                "q": "receivedInvitation",
                "count": 20
            }

            response = requests.get(url, headers=self._get_headers(), params=params)

            if response.status_code == 200:
                data = response.json()
                elements = data.get('elements', [])

                for invitation in elements:
                    inv_id = invitation.get('id', '')
                    if inv_id not in self.processed_activity_ids:
                        requests_list.append({
                            "type": "connection_request",
                            "invitation_id": inv_id,
                            "from_urn": invitation.get('from', {}).get('member', ''),
                            "message": invitation.get('message', ''),
                            "sent_time": invitation.get('sentTime', '')
                        })

        except Exception as e:
            self.logger.error(f"Error checking connection requests: {str(e)}")

        return requests_list

    def check_for_events(self) -> List[Event]:
        """Check for new LinkedIn activity and create events."""
        events = []

        if not self.access_token or not self.person_urn:
            self.logger.warning("LinkedIn API not configured")
            self.log_action("check_linkedin_skipped", {"reason": "not_configured"})
            return events

        # Check various LinkedIn activities
        activities = []

        # 1. Check notifications/engagement
        notifications = self._check_notifications()
        for notif in notifications:
            notif['activity_type'] = 'engagement'
        activities.extend(notifications)

        # 2. Check messages
        messages = self._check_messages()
        for msg in messages:
            msg['activity_type'] = 'message'
        activities.extend(messages)

        # 3. Check connection requests
        connection_requests = self._check_connection_requests()
        for req in connection_requests:
            req['activity_type'] = 'connection_request'
        activities.extend(connection_requests)

        # Create events for new activities
        for activity in activities:
            activity_id = activity.get('invitation_id') or activity.get('share_id') or activity.get('message_id')

            if activity_id and activity_id in self.processed_activity_ids:
                continue

            activity_type = activity.get('activity_type', 'unknown')

            event_type_map = {
                'engagement': EventType.LINKEDIN_ENGAGEMENT,
                'message': EventType.LINKEDIN_MESSAGE,
                'connection_request': EventType.LINKEDIN_NOTIFICATION
            }

            event_type = event_type_map.get(activity_type, EventType.LINKEDIN_NOTIFICATION)
            priority = self._determine_priority(activity_type, activity)

            event = self.create_event(
                event_type=event_type,
                data=activity,
                priority=priority
            )

            events.append(event)

            if activity_id:
                self.processed_activity_ids.add(activity_id)

            self.log_action("linkedin_activity_detected", {
                "activity_type": activity_type,
                "activity_id": activity_id,
                "priority": priority.value
            })

        self._save_processed_ids()

        return events


class LinkedInContentScheduler:
    """Helper class for scheduling LinkedIn content posts."""

    def __init__(self):
        self.scheduled_posts_file = Path(__file__).parent.parent / "scheduler" / "linkedin_scheduled.json"

    def schedule_post(
        self,
        content: str,
        scheduled_time: datetime,
        goal: str = "credibility"
    ) -> Dict[str, Any]:
        """Schedule a post for future publishing."""
        scheduled_posts = []

        if self.scheduled_posts_file.exists():
            with open(self.scheduled_posts_file, 'r') as f:
                scheduled_posts = json.load(f)

        post = {
            "id": f"post_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "content": content,
            "scheduled_time": scheduled_time.isoformat(),
            "goal": goal,
            "status": "pending_approval",
            "created_at": datetime.now().isoformat()
        }

        scheduled_posts.append(post)

        with open(self.scheduled_posts_file, 'w') as f:
            json.dump(scheduled_posts, f, indent=2)

        return post

    def get_pending_posts(self) -> List[Dict[str, Any]]:
        """Get all posts pending approval or ready to publish."""
        if not self.scheduled_posts_file.exists():
            return []

        with open(self.scheduled_posts_file, 'r') as f:
            return json.load(f)

    def update_post_status(self, post_id: str, status: str) -> bool:
        """Update the status of a scheduled post."""
        if not self.scheduled_posts_file.exists():
            return False

        with open(self.scheduled_posts_file, 'r') as f:
            posts = json.load(f)

        for post in posts:
            if post['id'] == post_id:
                post['status'] = status
                post['updated_at'] = datetime.now().isoformat()
                break
        else:
            return False

        with open(self.scheduled_posts_file, 'w') as f:
            json.dump(posts, f, indent=2)

        return True
