"""
Email MCP Server
Provides email sending capabilities via Model Context Protocol.
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import MCP_SERVER_HOST, MCP_SERVER_PORT
from skills import SendEmailSkill, DraftEmailSkill, SkillStatus


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mcp.email_server")


class Tool:
    """Represents an MCP tool."""

    def __init__(self, name: str, description: str, input_schema: Dict[str, Any]):
        self.name = name
        self.description = description
        self.input_schema = input_schema


class EmailMCPServer:
    """
    MCP Server that provides email functionality.
    Implements the Model Context Protocol for tool discovery and execution.
    """

    def __init__(self, host: str = MCP_SERVER_HOST, port: int = MCP_SERVER_PORT):
        self.host = host
        self.port = port
        self.tools = self._register_tools()
        self.send_email_skill = SendEmailSkill()
        self.draft_email_skill = DraftEmailSkill()

    def _register_tools(self) -> List[Tool]:
        """Register available MCP tools."""
        return [
            Tool(
                name="send_email",
                description="Send an email via Gmail. Requires approval for execution.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "to": {
                            "type": "string",
                            "description": "Recipient email address"
                        },
                        "subject": {
                            "type": "string",
                            "description": "Email subject line"
                        },
                        "body": {
                            "type": "string",
                            "description": "Email body content"
                        },
                        "cc": {
                            "type": "string",
                            "description": "CC recipients (optional)"
                        },
                        "html": {
                            "type": "boolean",
                            "description": "Whether body is HTML (optional, default false)"
                        }
                    },
                    "required": ["to", "subject", "body"]
                }
            ),
            Tool(
                name="draft_email",
                description="Draft an email without sending it.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "to": {
                            "type": "string",
                            "description": "Recipient email address"
                        },
                        "subject": {
                            "type": "string",
                            "description": "Email subject line"
                        },
                        "body": {
                            "type": "string",
                            "description": "Email body content"
                        },
                        "cc": {
                            "type": "string",
                            "description": "CC recipients (optional)"
                        }
                    },
                    "required": ["to", "subject", "body"]
                }
            ),
            Tool(
                name="check_email_approval",
                description="Check if an email sending action has been approved.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "approval_id": {
                            "type": "string",
                            "description": "The approval ID to check"
                        }
                    },
                    "required": ["approval_id"]
                }
            )
        ]

    def list_tools(self) -> List[Dict[str, Any]]:
        """List all available tools (MCP tools/list endpoint)."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "inputSchema": tool.input_schema
            }
            for tool in self.tools
        ]

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a tool (MCP tools/call endpoint)."""
        logger.info(f"Tool call: {name} with args: {arguments}")

        if name == "send_email":
            return self._handle_send_email(arguments)
        elif name == "draft_email":
            return self._handle_draft_email(arguments)
        elif name == "check_email_approval":
            return self._handle_check_approval(arguments)
        else:
            return {
                "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
                "isError": True
            }

    def _handle_send_email(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Handle send_email tool call."""
        result = self.send_email_skill.run(**arguments)

        if result.status == SkillStatus.PENDING_APPROVAL:
            return {
                "content": [{
                    "type": "text",
                    "text": json.dumps({
                        "status": "pending_approval",
                        "message": result.message,
                        "approval_request": result.data.get("approval_request"),
                        "next_step": "Use check_email_approval tool with the approval_id to check status"
                    }, indent=2)
                }],
                "isError": False
            }

        if result.status == SkillStatus.SUCCESS:
            return {
                "content": [{
                    "type": "text",
                    "text": json.dumps({
                        "status": "success",
                        "message": result.message,
                        "data": result.data
                    }, indent=2)
                }],
                "isError": False
            }

        return {
            "content": [{
                "type": "text",
                "text": json.dumps({
                    "status": "error",
                    "message": result.message,
                    "data": result.data
                }, indent=2)
            }],
            "isError": True
        }

    def _handle_draft_email(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Handle draft_email tool call."""
        result = self.draft_email_skill.run(**arguments)

        return {
            "content": [{
                "type": "text",
                "text": json.dumps({
                    "status": result.status.value,
                    "message": result.message,
                    "draft": result.data.get("draft")
                }, indent=2)
            }],
            "isError": result.status != SkillStatus.SUCCESS
        }

    def _handle_check_approval(self, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Handle check_email_approval tool call."""
        from skills import CheckApprovalSkill

        skill = CheckApprovalSkill()
        result = skill.run(**arguments)

        approval_status = result.data.get("status", "unknown")

        return {
            "content": [{
                "type": "text",
                "text": json.dumps({
                    "approval_id": arguments.get("approval_id"),
                    "status": approval_status,
                    "details": result.data,
                    "can_proceed": approval_status == "approved"
                }, indent=2)
            }],
            "isError": result.status != SkillStatus.SUCCESS
        }

    async def handle_message(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """Handle an incoming MCP message."""
        method = message.get("method", "")
        params = message.get("params", {})
        msg_id = message.get("id")

        response = {"jsonrpc": "2.0", "id": msg_id}

        if method == "initialize":
            response["result"] = {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {}
                },
                "serverInfo": {
                    "name": "silver-email-mcp",
                    "version": "1.0.0"
                }
            }

        elif method == "tools/list":
            response["result"] = {"tools": self.list_tools()}

        elif method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            response["result"] = self.call_tool(tool_name, arguments)

        elif method == "notifications/initialized":
            # Acknowledgment, no response needed
            return None

        else:
            response["error"] = {
                "code": -32601,
                "message": f"Method not found: {method}"
            }

        return response

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """Handle a connected client."""
        peer = writer.get_extra_info('peername')
        logger.info(f"Client connected: {peer}")

        try:
            while True:
                # Read message (assuming newline-delimited JSON)
                data = await reader.readline()
                if not data:
                    break

                try:
                    message = json.loads(data.decode())
                    response = await self.handle_message(message)

                    if response:
                        response_bytes = (json.dumps(response) + "\n").encode()
                        writer.write(response_bytes)
                        await writer.drain()

                except json.JSONDecodeError as e:
                    logger.error(f"Invalid JSON: {e}")
                    error_response = {
                        "jsonrpc": "2.0",
                        "error": {"code": -32700, "message": "Parse error"},
                        "id": None
                    }
                    writer.write((json.dumps(error_response) + "\n").encode())
                    await writer.drain()

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Client handler error: {e}")
        finally:
            logger.info(f"Client disconnected: {peer}")
            writer.close()
            await writer.wait_closed()

    async def start(self):
        """Start the MCP server."""
        server = await asyncio.start_server(
            self.handle_client,
            self.host,
            self.port
        )

        addr = server.sockets[0].getsockname()
        logger.info(f"Email MCP Server listening on {addr}")

        async with server:
            await server.serve_forever()

    def run(self):
        """Run the server (blocking)."""
        asyncio.run(self.start())


class MCPClient:
    """Simple MCP client for testing and integration."""

    def __init__(self, host: str = MCP_SERVER_HOST, port: int = MCP_SERVER_PORT):
        self.host = host
        self.port = port
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.msg_id = 0

    async def connect(self):
        """Connect to the MCP server."""
        self.reader, self.writer = await asyncio.open_connection(self.host, self.port)

    async def close(self):
        """Close the connection."""
        if self.writer:
            self.writer.close()
            await self.writer.wait_closed()

    async def send_request(self, method: str, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Send a request to the server."""
        self.msg_id += 1
        message = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
            "id": self.msg_id
        }

        self.writer.write((json.dumps(message) + "\n").encode())
        await self.writer.drain()

        response_data = await self.reader.readline()
        return json.loads(response_data.decode())

    async def initialize(self) -> Dict[str, Any]:
        """Initialize the MCP session."""
        return await self.send_request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "silver-mcp-client", "version": "1.0.0"}
        })

    async def list_tools(self) -> List[Dict[str, Any]]:
        """List available tools."""
        response = await self.send_request("tools/list")
        return response.get("result", {}).get("tools", [])

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Call a tool."""
        response = await self.send_request("tools/call", {
            "name": name,
            "arguments": arguments
        })
        return response.get("result", {})


def main():
    """Run the MCP server."""
    server = EmailMCPServer()
    print(f"Starting Email MCP Server on {server.host}:{server.port}")
    server.run()


if __name__ == "__main__":
    main()
