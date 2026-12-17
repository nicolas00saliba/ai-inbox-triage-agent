"""Domain errors translated into HTTP responses at the edge."""


class NotFoundError(Exception):
    """The requested record does not exist."""


class ConflictError(Exception):
    """The requested transition is not allowed in the current state."""


class TriageFailedError(Exception):
    """Classification could not be completed."""
