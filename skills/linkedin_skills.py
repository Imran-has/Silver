"""
LinkedIn Skills
Skills for generating and posting LinkedIn content.
"""

import json
import requests
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .base import Skill, SkillResult, SkillStatus, RiskLevel, skill

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import LINKEDIN_ACCESS_TOKEN, LINKEDIN_PERSON_URN, ANTHROPIC_API_KEY


@skill
class GenerateLinkedInContentSkill(Skill):
    """Skill to generate business-focused LinkedIn content using Claude."""

    name = "generate_linkedin_content"
    description = "Generate business-focused LinkedIn content for sales, credibility, or lead generation"
    risk_level = RiskLevel.LOW
    requires_approval = False

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("topic") and not kwargs.get("context"):
            return False, "Either 'topic' or 'context' must be provided"
        return True, "Valid"

    def _generate_with_claude(self, topic: str, goal: str, context: str, tone: str) -> str:
        """Use Claude API to generate LinkedIn content."""
        if not ANTHROPIC_API_KEY:
            # Fallback to template-based generation
            return self._generate_template(topic, goal, context, tone)

        try:
            import anthropic
            client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

            prompt = f"""Generate a professional LinkedIn post with the following parameters:

Topic: {topic}
Goal: {goal}
Context: {context}
Tone: {tone}

Requirements:
1. Keep it between 150-300 words
2. Start with a hook that grabs attention
3. Include actionable insights or value
4. End with a call-to-action or question to drive engagement
5. Use appropriate line breaks for readability
6. Include 2-3 relevant hashtags at the end
7. Focus on authenticity and providing value

Generate ONLY the LinkedIn post content, no explanations or metadata."""

            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}]
            )

            return response.content[0].text

        except Exception as e:
            self.logger.error(f"Claude API error: {e}")
            return self._generate_template(topic, goal, context, tone)

    def _generate_template(self, topic: str, goal: str, context: str, tone: str) -> str:
        """Fallback template-based content generation."""
        templates = {
            "sales": f"""🚀 {topic}

{context}

Here's what I've learned:

1. Focus on value first, sales second
2. Build relationships, not transactions
3. Listen more than you pitch

The results speak for themselves.

What's your approach to {topic.lower()}?

#Business #Growth #Sales""",

            "credibility": f"""💡 A lesson about {topic}

{context}

Key takeaways:
• Experience teaches what theory can't
• Every challenge is a learning opportunity
• Share knowledge freely - it compounds

What experience shaped your expertise in this area?

#Leadership #Learning #ProfessionalGrowth""",

            "lead_generation": f"""Are you struggling with {topic.lower()}?

{context}

Here's what works:
✅ Consistent value delivery
✅ Genuine engagement
✅ Patient relationship building

Drop a comment if you'd like to discuss this further.

#Networking #Business #Opportunities"""
        }

        return templates.get(goal, templates["credibility"])

    def execute(self, **kwargs) -> SkillResult:
        topic = kwargs.get("topic", "business growth")
        goal = kwargs.get("goal", "credibility")  # sales, credibility, lead_generation
        context = kwargs.get("context", "")
        tone = kwargs.get("tone", "professional")

        content = self._generate_with_claude(topic, goal, context, tone)

        return SkillResult(
            status=SkillStatus.SUCCESS,
            message="LinkedIn content generated successfully",
            data={
                "content": content,
                "topic": topic,
                "goal": goal,
                "tone": tone,
                "word_count": len(content.split()),
                "generated_at": datetime.now().isoformat()
            }
        )


@skill
class PostLinkedInSkill(Skill):
    """Skill to post content to LinkedIn."""

    name = "post_linkedin"
    description = "Post content to LinkedIn (requires approval)"
    risk_level = RiskLevel.HIGH
    requires_approval = True

    def _validate_config(self):
        """Check if LinkedIn credentials are configured."""
        if not LINKEDIN_ACCESS_TOKEN:
            self.logger.warning("LINKEDIN_ACCESS_TOKEN not configured")
        if not LINKEDIN_PERSON_URN:
            self.logger.warning("LINKEDIN_PERSON_URN not configured")

    def validate_params(self, **kwargs) -> tuple[bool, str]:
        if not kwargs.get("content"):
            return False, "Content is required"

        content = kwargs.get("content")
        if len(content) > 3000:
            return False, "Content exceeds LinkedIn's 3000 character limit"

        if not LINKEDIN_ACCESS_TOKEN:
            return False, "LinkedIn access token not configured"

        if not LINKEDIN_PERSON_URN:
            return False, "LinkedIn person URN not configured"

        return True, "Valid"

    def execute(self, **kwargs) -> SkillResult:
        content = kwargs.get("content")
        visibility = kwargs.get("visibility", "PUBLIC")  # PUBLIC, CONNECTIONS

        # LinkedIn API endpoint
        api_url = "https://api.linkedin.com/v2/ugcPosts"

        headers = {
            "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
            "Content-Type": "application/json",
            "X-Restli-Protocol-Version": "2.0.0"
        }

        post_data = {
            "author": f"urn:li:person:{LINKEDIN_PERSON_URN}",
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {
                        "text": content
                    },
                    "shareMediaCategory": "NONE"
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": visibility
            }
        }

        try:
            response = requests.post(api_url, headers=headers, json=post_data)

            if response.status_code == 201:
                post_id = response.headers.get("x-restli-id", "unknown")
                return SkillResult(
                    status=SkillStatus.SUCCESS,
                    message="LinkedIn post published successfully",
                    data={
                        "post_id": post_id,
                        "content_preview": content[:100] + "...",
                        "visibility": visibility,
                        "posted_at": datetime.now().isoformat()
                    }
                )
            else:
                return SkillResult(
                    status=SkillStatus.FAILURE,
                    message=f"LinkedIn API error: {response.status_code}",
                    data={
                        "status_code": response.status_code,
                        "response": response.text,
                        "content_preview": content[:100]
                    }
                )

        except Exception as e:
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Failed to post to LinkedIn: {str(e)}",
                data={"error": str(e)}
            )

    def get_approval_request(self, **kwargs) -> Dict[str, Any]:
        """Generate detailed approval request for LinkedIn posting."""
        base_request = super().get_approval_request(**kwargs)
        content = kwargs.get("content", "")
        base_request.update({
            "action_summary": "Post content to LinkedIn",
            "post_preview": {
                "content": content,
                "word_count": len(content.split()),
                "character_count": len(content),
                "visibility": kwargs.get("visibility", "PUBLIC")
            },
            "impact": "This post will be visible to your LinkedIn network"
        })
        return base_request
