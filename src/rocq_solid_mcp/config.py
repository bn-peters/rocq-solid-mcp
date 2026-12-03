from __future__ import annotations

import math
import os
import warnings
from dataclasses import dataclass
from pathlib import Path

DEFAULT_COMMAND_TIMEOUT_SECONDS = 5.0
DEFAULT_TIMEOUT_AFTER_ERROR_SECONDS = 10.0
DEFAULT_MESSAGE_LIMIT = 10
MAX_MESSAGE_LIMIT = 50
DEFAULT_OVERALL_TIMEOUT_SECONDS = 55
MAX_OVERALL_TIMEOUT_SECONDS = 3600.0


@dataclass(frozen=True)
class TimeoutPolicy:
    request_seconds: float = DEFAULT_OVERALL_TIMEOUT_SECONDS
    cancel_grace_seconds: float = 5.0
    command_seconds: float | None = DEFAULT_COMMAND_TIMEOUT_SECONDS
    # Overall deadline for the rest of a check once the first error
    # diagnostic has been observed: the whole call is cancelled at most this
    # many seconds after the first error. None or a non-positive value
    # disables it.
    request_seconds_after_error: float | None = DEFAULT_TIMEOUT_AFTER_ERROR_SECONDS


@dataclass(frozen=True)
class RocqLspConfig:
    binary: str
    timeout_policy: TimeoutPolicy
    max_errors: int
    workspace: Path | None
    message_limit: int = DEFAULT_MESSAGE_LIMIT
    use_opam: bool = True
    idle_ttl_seconds: float = 1800.0
    # Maximum number of cached file sessions (one coq-lsp process each).
    # 0 or a negative value means no limit.
    max_sessions: int = 0
    dune_build: bool = True
    dune_timeout_seconds: float = DEFAULT_OVERALL_TIMEOUT_SECONDS


def _float_env(name: str, default: str) -> float:
    value = float(os.environ.get(name, default))
    if not math.isfinite(value):
        # nan/inf would poison timeout arithmetic and asyncio timers.
        return float(default)
    return value


def _optional_positive_float_env(name: str, default: str = "0") -> float | None:
    """Read an optional float where non-positive values disable the setting.

    A set-but-empty variable falls back to the default, matching the unset
    case, instead of failing to parse. Non-finite values (nan/inf) disable
    the setting: they would poison timeout arithmetic and asyncio timers,
    and "no limit" is exactly what disabling means.
    """
    raw = os.environ.get(name, default)
    if not raw.strip():
        raw = default
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def bounded_overall_timeout_seconds(value: float | None) -> float:
    if value is None:
        return DEFAULT_OVERALL_TIMEOUT_SECONDS
    return min(float(value), MAX_OVERALL_TIMEOUT_SECONDS)


def bounded_message_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_MESSAGE_LIMIT
    return min(max(int(limit), 0), MAX_MESSAGE_LIMIT)


def _int_env(name: str, default: str) -> int:
    return int(os.environ.get(name, default))


def _bool_env(name: str, default: str) -> bool:
    value = os.environ.get(name, default).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value")


def load_config() -> RocqLspConfig:
    if "ROCQ_LSP_COMMAND_TIMEOUT_AFTER_ERROR" in os.environ:
        warnings.warn(
            "ROCQ_LSP_COMMAND_TIMEOUT_AFTER_ERROR is no longer read; use "
            "ROCQ_LSP_TIMEOUT_AFTER_ERROR, which bounds the rest of a check "
            "after its first error (non-positive values disable it).",
            stacklevel=2,
        )
    workspace = os.environ.get("ROCQ_LSP_WORKSPACE")
    return RocqLspConfig(
        binary=os.environ.get("ROCQ_LSP_BINARY", "coq-lsp"),
        timeout_policy=TimeoutPolicy(
            request_seconds=bounded_overall_timeout_seconds(
                _float_env("ROCQ_LSP_TIMEOUT", str(DEFAULT_OVERALL_TIMEOUT_SECONDS))
            ),
            cancel_grace_seconds=_float_env("ROCQ_LSP_HARD_TIMEOUT_GRACE", "5"),
            command_seconds=_optional_positive_float_env(
                "ROCQ_LSP_COMMAND_TIMEOUT", str(DEFAULT_COMMAND_TIMEOUT_SECONDS)
            ),
            request_seconds_after_error=_optional_positive_float_env(
                "ROCQ_LSP_TIMEOUT_AFTER_ERROR",
                str(DEFAULT_TIMEOUT_AFTER_ERROR_SECONDS),
            ),
        ),
        max_errors=_int_env("ROCQ_LSP_MAX_ERRORS", "1000000"),
        workspace=Path(workspace).expanduser().resolve() if workspace else None,
        message_limit=bounded_message_limit(
            _int_env("ROCQ_LSP_MESSAGE_LIMIT", str(DEFAULT_MESSAGE_LIMIT))
        ),
        use_opam=_bool_env("ROCQ_LSP_USE_OPAM", "1"),
        idle_ttl_seconds=_float_env("ROCQ_LSP_IDLE_TTL_SECONDS", "1800"),
        max_sessions=max(0, _int_env("ROCQ_LSP_MAX_SESSIONS", "0")),
        dune_build=_bool_env("ROCQ_LSP_DUNE_BUILD", "1"),
        dune_timeout_seconds=bounded_overall_timeout_seconds(
            _float_env("ROCQ_LSP_DUNE_TIMEOUT", str(DEFAULT_OVERALL_TIMEOUT_SECONDS))
        ),
    )


def rocq_lsp_command(binary: str, *, use_opam: bool) -> tuple[str, ...]:
    if use_opam:
        return ("opam", "exec", "--", binary)
    return (binary,)


def rocq_lsp_settings(max_errors: int) -> dict[str, object]:
    return {
        "client_version": "any",
        "eager_diagnostics": True,
        "max_errors": max_errors,
        "check_only_on_request": False,
        "send_perf_data": True,
        "send_execinfo": True,
        "send_diags": True,
        "send_diags_extra_data": True,
    }
