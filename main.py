#!/usr/bin/env python3
"""
Silver Tier Main Orchestrator
Entry point for running the Silver tier AI Employee system.
"""

import argparse
import asyncio
import json
import logging
import signal
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List

# Setup path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    WATCHER_POLL_INTERVAL_SECONDS,
    LOGS_DIR,
    EVENTS_DIR,
    PLANS_DIR
)
from agents import (
    GmailWatcher,
    WhatsAppWatcher,
    LinkedInWatcher,
    PlannerAgent,
    Event
)
from skills import SkillRegistry

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_orchestrator.log")
    ]
)
logger = logging.getLogger("silver.orchestrator")


class SilverOrchestrator:
    """
    Main orchestrator that coordinates all Silver tier components.
    """

    def __init__(self, enable_gmail: bool = True, enable_whatsapp: bool = True, enable_linkedin: bool = True):
        self.running = False
        self.watchers = []
        self.planner = PlannerAgent()

        # Initialize enabled watchers
        if enable_gmail:
            self.watchers.append(GmailWatcher())
            logger.info("Gmail Watcher enabled")

        if enable_whatsapp:
            self.watchers.append(WhatsAppWatcher())
            logger.info("WhatsApp Watcher enabled")

        if enable_linkedin:
            self.watchers.append(LinkedInWatcher())
            logger.info("LinkedIn Watcher enabled")

        # Register signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.running = False

    def run_watchers_once(self) -> List[Event]:
        """Run all watchers once and collect events."""
        all_events = []

        for watcher in self.watchers:
            try:
                events = watcher.run()
                all_events.extend(events)
                logger.info(f"{watcher.name}: Found {len(events)} events")
            except Exception as e:
                logger.error(f"{watcher.name} error: {str(e)}")

        return all_events

    def process_events(self, events: List[Event]):
        """Process all events through the planner."""
        for event in events:
            try:
                plan = self.planner.process_event(event)
                if plan:
                    logger.info(f"Created plan {plan['plan_id']} for event {event.event_id}")
            except Exception as e:
                logger.error(f"Failed to process event {event.event_id}: {str(e)}")

    def check_pending_approvals(self):
        """Check for approved actions and execute them."""
        from skills import CheckApprovalSkill, ListPendingApprovalsSkill

        list_skill = ListPendingApprovalsSkill()
        result = list_skill.run()

        approved = result.data.get("approved", [])

        for approval in approved:
            approval_id = approval.get("approval_id")
            logger.info(f"Found approved action: {approval_id}")

            # Find the associated plan and execute it
            self._execute_approved_plan(approval_id)

    def _execute_approved_plan(self, approval_id: str):
        """Execute a plan that has been approved."""
        from config import PENDING_APPROVAL_DIR

        # Load approval request
        approval_file = PENDING_APPROVAL_DIR / f"{approval_id}.json"
        if not approval_file.exists():
            return

        with open(approval_file, 'r') as f:
            approval_data = json.load(f)

        event_id = approval_data.get("event_id")
        if not event_id:
            return

        # Find associated plan
        for plan_file in PLANS_DIR.glob("*.json"):
            with open(plan_file, 'r') as f:
                plan = json.load(f)

            if plan.get("event_id") == event_id:
                plan["status"] = "approved"
                with open(plan_file, 'w') as f:
                    json.dump(plan, f, indent=2)

                result = self.planner.execute_plan(plan["plan_id"])
                logger.info(f"Executed plan {plan['plan_id']}: {result}")
                break

    def run_loop(self, poll_interval: int = None):
        """Run the main orchestrator loop."""
        interval = poll_interval or WATCHER_POLL_INTERVAL_SECONDS
        self.running = True

        logger.info(f"Starting Silver Orchestrator with {len(self.watchers)} watchers")
        logger.info(f"Poll interval: {interval} seconds")

        while self.running:
            try:
                loop_start = time.time()

                # Step 1: Run watchers
                events = self.run_watchers_once()

                # Step 2: Process new events
                if events:
                    self.process_events(events)

                # Step 3: Check for approved actions
                self.check_pending_approvals()

                # Step 4: Process any unprocessed events
                unprocessed = self.planner.check_for_events()
                if unprocessed:
                    for event in unprocessed:
                        self.planner.process_event(event)

                # Calculate sleep time
                elapsed = time.time() - loop_start
                sleep_time = max(0, interval - elapsed)

                if sleep_time > 0:
                    logger.debug(f"Sleeping for {sleep_time:.1f} seconds")
                    time.sleep(sleep_time)

            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Loop error: {str(e)}")
                time.sleep(5)

        logger.info("Orchestrator stopped")

    def run_once(self):
        """Run all watchers and planner once (for scheduled execution)."""
        logger.info("Running single iteration...")

        # Run watchers
        events = self.run_watchers_once()
        logger.info(f"Total events found: {len(events)}")

        # Process events
        self.process_events(events)

        # Check approvals
        self.check_pending_approvals()

        # Process any unprocessed events
        unprocessed = self.planner.check_for_events()
        for event in unprocessed:
            self.planner.process_event(event)

        logger.info("Single iteration complete")


def run_watcher(watcher_name: str):
    """Run a specific watcher once."""
    watcher_map = {
        "gmail": GmailWatcher,
        "whatsapp": WhatsAppWatcher,
        "linkedin": LinkedInWatcher
    }

    if watcher_name not in watcher_map:
        print(f"Unknown watcher: {watcher_name}")
        print(f"Available: {', '.join(watcher_map.keys())}")
        return

    watcher = watcher_map[watcher_name]()
    events = watcher.run()

    print(f"Found {len(events)} events:")
    for event in events:
        print(f"  - {event.event_id}: {event.event_type.value}")


def run_planner():
    """Run the planner to process unprocessed events."""
    planner = PlannerAgent()
    events = planner.run()

    print(f"Processed {len(events)} events")
    for event in events:
        print(f"  - {event.event_id}")


def list_skills():
    """List all available skills."""
    # Import all skills to register them
    from skills import (
        SendEmailSkill, DraftEmailSkill,
        PostLinkedInSkill, GenerateLinkedInContentSkill,
        RequestApprovalSkill, CheckApprovalSkill, ListPendingApprovalsSkill,
        LogActionSkill, GetLogsSkill,
        ScheduleTaskSkill, ListScheduledTasksSkill, RemoveScheduledTaskSkill
    )

    skills = SkillRegistry.list_skills()

    print("\nAvailable Skills:")
    print("-" * 60)
    for skill in skills:
        approval = "✓" if skill["requires_approval"] else "✗"
        print(f"  {skill['name']:<30} [{skill['risk_level']:<8}] Approval: {approval}")
        print(f"    {skill['description']}")
    print()


def show_status():
    """Show current system status."""
    print("\n" + "=" * 60)
    print("SILVER TIER STATUS")
    print("=" * 60)

    # Count events
    event_files = list(EVENTS_DIR.glob("*.json"))
    processed = sum(1 for f in event_files if json.load(open(f)).get("processed"))
    print(f"\nEvents:")
    print(f"  Total: {len(event_files)}")
    print(f"  Processed: {processed}")
    print(f"  Pending: {len(event_files) - processed}")

    # Count plans
    plan_files = list(PLANS_DIR.glob("*.json"))
    print(f"\nPlans:")
    print(f"  Total: {len(plan_files)}")

    if plan_files:
        statuses = {}
        for f in plan_files:
            status = json.load(open(f)).get("status", "unknown")
            statuses[status] = statuses.get(status, 0) + 1
        for status, count in statuses.items():
            print(f"  {status}: {count}")

    # Count pending approvals
    from config import PENDING_APPROVAL_DIR
    approval_files = list(PENDING_APPROVAL_DIR.glob("*.json"))
    pending = sum(1 for f in approval_files if json.load(open(f)).get("status") == "pending")
    print(f"\nApprovals:")
    print(f"  Total: {len(approval_files)}")
    print(f"  Pending: {pending}")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Silver Tier AI Employee Orchestrator")

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Run command
    run_parser = subparsers.add_parser("run", help="Run the orchestrator")
    run_parser.add_argument("--once", action="store_true", help="Run once and exit")
    run_parser.add_argument("--interval", type=int, default=60, help="Poll interval in seconds")
    run_parser.add_argument("--no-gmail", action="store_true", help="Disable Gmail watcher")
    run_parser.add_argument("--no-whatsapp", action="store_true", help="Disable WhatsApp watcher")
    run_parser.add_argument("--no-linkedin", action="store_true", help="Disable LinkedIn watcher")

    # Watcher command
    watcher_parser = subparsers.add_parser("watcher", help="Run a specific watcher")
    watcher_parser.add_argument("name", choices=["gmail", "whatsapp", "linkedin"])

    # Planner command
    subparsers.add_parser("planner", help="Run the planner")

    # Skills command
    subparsers.add_parser("skills", help="List available skills")

    # Status command
    subparsers.add_parser("status", help="Show system status")

    # MCP server command
    subparsers.add_parser("mcp", help="Start the MCP server")

    args = parser.parse_args()

    if args.command == "run":
        orchestrator = SilverOrchestrator(
            enable_gmail=not args.no_gmail,
            enable_whatsapp=not args.no_whatsapp,
            enable_linkedin=not args.no_linkedin
        )

        if args.once:
            orchestrator.run_once()
        else:
            orchestrator.run_loop(args.interval)

    elif args.command == "watcher":
        run_watcher(args.name)

    elif args.command == "planner":
        run_planner()

    elif args.command == "skills":
        list_skills()

    elif args.command == "status":
        show_status()

    elif args.command == "mcp":
        from mcp import EmailMCPServer
        server = EmailMCPServer()
        server.run()

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
