import time

import gspread
from google.auth.exceptions import GoogleAuthError
from requests import RequestException
from gspread.exceptions import APIError, GSpreadException

from app.config import ROOT
from app.repositories.base import StorageError


def call(operation, *, retry=True):
    for attempt in range(4 if retry else 1):
        try:
            return operation()
        except (RequestException, GSpreadException, GoogleAuthError, OSError, ValueError) as exc:
            transient = isinstance(exc, RequestException) or (
                isinstance(exc, APIError) and exc.response.status_code in (429, 500, 502, 503, 504)
            )
            if retry and transient and attempt < 3:
                time.sleep(0.5 * 2**attempt)
                continue
            raise StorageError("Sheets request failed. Check credentials, sharing, spreadsheet ID, "
                               "API quota and connectivity.") from exc


def connect(config):
    def open_book():
        client = gspread.service_account(
            filename=str(ROOT / config.google_service_account_file),
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        client.set_timeout(15)
        book = client.open_by_key(config.google_sheets_id)
        if "longmont master file" in book.title.casefold():
            raise StorageError("Use a separate inventory database. Master file access refused.")
        return book
    return call(open_book)
