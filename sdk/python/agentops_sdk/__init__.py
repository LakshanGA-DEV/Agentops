"""Reports AI agent runs to a self-hosted AgentOps server. Standard library only."""

from .client import AgentOps, ApprovalDenied, ApprovalTimeout, Run, Span

SCHEMA_VERSION = "1.0"
__version__ = "0.1.0"
__all__ = ["SCHEMA_VERSION", "AgentOps", "ApprovalDenied", "ApprovalTimeout", "Run", "Span", "__version__"]
