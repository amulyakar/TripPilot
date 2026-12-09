"""Domain exceptions.

Each maps to an HTTP status in the API layer's exception handler, so route
code can raise meaning rather than status codes.
"""


class AgentFlowError(Exception):
    """Base class for every expected, domain-level failure."""


# --- auth --------------------------------------------------------------------

class EmailTakenError(AgentFlowError):
    """Registration attempted with an address that already exists. -> 409"""


class InvalidCredentialsError(AgentFlowError):
    """Bad email/password, or an absent, malformed or expired token. -> 401"""


class AccountLockedError(AgentFlowError):
    """Too many failed login attempts for this account or IP. -> 429"""


class TokenReuseError(AgentFlowError):
    """A retired refresh token was presented: treat as theft and revoke the family."""


# --- llm ---------------------------------------------------------------------

class AllModelsUnavailableError(AgentFlowError):
    """Every model in the tier's chain failed or is rate limited. -> 503"""


# --- guard / tools -----------------------------------------------------------

class GuardBlockedError(AgentFlowError):
    """Input classified as a prompt-injection or jailbreak attempt. -> 400"""


class ToolNotApprovedError(AgentFlowError):
    """A tool requiring explicit approval was invoked without it. -> 403"""
