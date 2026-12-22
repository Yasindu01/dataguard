"""Translates the errors of the services into HTTP answers."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from dataguard.domain.mapping import MappingError
from dataguard.domain.ontology_change import IllegalChangeTransitionError
from dataguard.domain.run import IllegalTransitionError
from dataguard.services.assessment import NotRunOwnerError, RunNotFoundError
from dataguard.services.csv_reader import InvalidCsvError
from dataguard.services.dataset_service import (
    DatasetNotFoundError,
    FileTooLargeError,
    InvalidUploadError,
    MappingNotConfirmedError,
    MappingNotFoundError,
    NotCsvError,
)
from dataguard.services.matching.choices import ChoiceRefusedError
from dataguard.services.refinement.service import ChangeNotFoundError, ColumnNotUnmappedError
from dataguard.services.report import RunNotCompletedError, UnknownFormatError
from dataguard.services.security.users import (
    InvalidUserError,
    LastAdminError,
    UserExistsError,
    UserNotFoundError,
)
from dataguard.services.versions import VersionCheckError, VersionNotFoundError

STATUS_CODES: dict[type[Exception], int] = {
    DatasetNotFoundError: 404,
    MappingNotFoundError: 404,
    MappingNotConfirmedError: 409,
    RunNotFoundError: 404,
    RunNotCompletedError: 409,
    IllegalTransitionError: 409,
    UnknownFormatError: 422,
    FileTooLargeError: 413,
    NotCsvError: 415,
    InvalidCsvError: 422,
    InvalidUploadError: 422,
    MappingError: 422,
    ChoiceRefusedError: 422,
    NotRunOwnerError: 403,
    ChangeNotFoundError: 404,
    ColumnNotUnmappedError: 422,
    IllegalChangeTransitionError: 409,
    VersionNotFoundError: 404,
    VersionCheckError: 409,
    UserNotFoundError: 404,
    UserExistsError: 409,
    InvalidUserError: 422,
    LastAdminError: 409,
}


def add_error_handlers(app: FastAPI) -> None:
    """Register one handler for all known errors."""
    for error_class in STATUS_CODES:
        app.add_exception_handler(error_class, _answer)


def _answer(request: Request, error: Exception) -> JSONResponse:
    """Return the status code of the error with its message."""
    return JSONResponse({"detail": str(error)}, status_code=STATUS_CODES[type(error)])
