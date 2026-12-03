"""handoff: hand a task to another AI's command-line tool (Codex, Antigravity)."""

from handoff.core import (
    BACKENDS,
    HandoffError,
    backends_status,
    get_job,
    run_backend,
    start_job,
)

__all__ = [
    "run_backend",
    "start_job",
    "get_job",
    "backends_status",
    "BACKENDS",
    "HandoffError",
]
__version__ = "0.2.0"
