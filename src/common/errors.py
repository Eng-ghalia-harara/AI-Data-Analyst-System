
"""Small, clear exceptions used by the AI Data Analyst agent."""


# Purpose: Base type for expected errors that can be safely handled by the Agent.
class AgentError(Exception):
    """Base class for errors that are safe to show to the user."""


# Purpose: Raised when the model provider is not configured correctly.
class LLMConfigurationError(AgentError):
    """Raised when the LLM provider is not configured."""


# Purpose: Raised when an LLM request fails or the provider is unavailable.
class LLMRequestError(AgentError):
    """Raised when a request to the LLM provider fails."""


class LLMRateLimitError(LLMRequestError):
    """Raised when the LLM provider rate-limits a request or its quota is exhausted."""


class LLMRequestRejected(LLMRequestError):
    """Raised when the provider rejects a request as invalid."""


# Purpose: Raised when the model response does not contain one valid tool call.
class ToolCallError(AgentError):
    """Raised when the model does not return one valid tool call."""


# Purpose: Raised when a proposed tool or argument fails validation.
class ToolValidationError(AgentError):
    """Raised when a proposed tool or its arguments are not allowed."""
