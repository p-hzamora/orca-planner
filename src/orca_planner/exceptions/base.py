from typing import ClassVar

from orca_planner._vendor.raised import AppException


class PlannerError(AppException):
    next_steps: ClassVar[tuple[str, ...]] = ()


class DomainException(PlannerError):
    __http_error__ = 422


class ApplicationException(PlannerError):
    __http_error__ = 409


class InfrastructureException(PlannerError):
    __http_error__ = 503


class InterfaceException(PlannerError):
    __http_error__ = 400
