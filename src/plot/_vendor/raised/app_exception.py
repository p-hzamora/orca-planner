"""Framework-agnostic core exception contracts."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, ClassVar, Literal

type DefaultMetadataKeys = Literal["_response_headers"] | str


class AppExceptionMeta(type):
    """Metaclass for AppException that provides clean class representation."""

    def __repr__(cls: type[AppException]) -> str:  # type: ignore[misc]
        return f"{cls.__name__}: {cls.__error_code__}"


def _format_exception_name(name: str) -> str:
    """Convert a class name into the stable title used by error responses."""
    clean_name = re.sub(r"Exception$", "Error", name).lstrip("_")
    return re.sub(r"(?<!^)(?=[A-Z])", "_", clean_name).upper()


class AppException(Exception, metaclass=AppExceptionMeta):  # noqa: N818
    """Base exception shared by application layers.

    Consumers can define their own exception catalog by subclassing this class
    and overriding ``__error_code__`` and ``__http_error__``. The latter is a
    transport-neutral status hint; framework adapters decide how to expose it.

    Metadata:
        The ``metadata`` dict can include framework-specific customizations:
        - ``_response_headers``: dict of HTTP headers for framework adapters to apply
          to the response (e.g., {"WWW-Authenticate": "Bearer"}).
    """

    __error_code__: ClassVar[str] = "CMN-500"
    __error_title__: ClassVar[str] = "AppException"
    __http_error__: ClassVar[int] = 500

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if "__error_title__" not in cls.__dict__:
            cls.__error_title__ = _format_exception_name(cls.__name__)

    def __init__(
        self,
        message: str,
        metadata: Mapping[DefaultMetadataKeys, Any] | None = None,
        *args: Any,
    ) -> None:
        self._message = message
        self._metadata = dict(metadata) if metadata else {}
        super().__init__(message, *args)

    @property
    def message(self) -> str:
        """Human-readable message intended for the selected adapter."""
        return self._message

    @property
    def metadata(self) -> dict[DefaultMetadataKeys, Any]:
        """Additional diagnostic data kept out of public error responses."""
        return self._metadata

    @property
    def error_code(self) -> str:
        """Machine-readable code owned by the consuming service."""
        return self.__error_code__

    @property
    def status_code(self) -> int:
        """Status hint for adapters that expose HTTP responses."""
        return self.__http_error__

    def as_error_details(self) -> list[dict[str, Any]] | None:
        """Return optional structured details for an adapter response."""
        return None

    def __str__(self) -> str:
        return self._message

    def __repr__(self) -> str:
        metadata = f", metadata={self._metadata}" if self._metadata else ""
        return (
            f"{self.__class__.__name__}("
            f"message={self._message!r}, error_code={self.error_code!r}{metadata})"
        )


__all__ = ["AppException"]
