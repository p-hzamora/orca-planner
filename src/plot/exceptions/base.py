from typing import ClassVar

from plot._vendor.raised import AppException


class PlotError(AppException):
    next_steps: ClassVar[tuple[str, ...]] = ()


class DomainException(PlotError):
    __http_error__ = 422


class ApplicationException(PlotError):
    __http_error__ = 409


class InfrastructureException(PlotError):
    __http_error__ = 503


class InterfaceException(PlotError):
    __http_error__ = 400
