"""Standard exceptions across all MedAgents modules.

Docs: docs/INTERFACES.md section 10.
"""


class MedAgentsError(Exception):
    """Base exception for MedAgents."""


class SchemaValidationError(MedAgentsError):
    """Raised when data does not match its JSON Schema or model constraints."""


class PermissionDenied(MedAgentsError):
    """Raised when a component attempts a write outside its permitted graph scope."""


class StaleVersion(MedAgentsError):
    """Raised on graph write concurrency collision with an outdated version."""


class ImplausibleValue(MedAgentsError):
    """Raised when clinical input, unit or measurement value is physically impossible."""


class LLMUnavailable(MedAgentsError):
    """Raised when local LLM server is unreachable, down or timed out."""


class LLMInvalidOutput(MedAgentsError):
    """Raised when LLM output repeatedly fails JSON schema validation."""


class BudgetExceeded(MedAgentsError):
    """Raised when encounter time or token budget is depleted."""
