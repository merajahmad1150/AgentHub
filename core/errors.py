"""Shared exception types for AgentHub."""


class RateLimited(Exception):
    def __init__(self, msg, retry_after=None):
        super().__init__(msg)
        self.retry_after = retry_after


class AuthError(Exception):
    """Bad key / no balance / model not found: needs the user to fix the slot."""


class Transient(Exception):
    """Network problem or 5xx: worth a short retry."""


class BadRequest(Exception):
    """Provider rejected the request itself (too big, blocked, malformed)."""


class NoProviders(Exception):
    pass


class Stopped(Exception):
    pass


class AllLimited(Exception):
    def __init__(self, until, detail="", config_problem=False):
        super().__init__(detail)
        self.until = until
        self.detail = detail
        self.config_problem = config_problem  # True = accounts are broken (key/model), not just at a limit
