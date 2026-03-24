"""
MCP (Model Context Protocol) Server Implementation
Provides external action capabilities as MCP tools.
"""

from .email_server import EmailMCPServer

__all__ = ["EmailMCPServer"]
