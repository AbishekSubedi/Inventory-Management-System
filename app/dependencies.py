from fastapi import Request

from app.repositories.base import Repository
from app.repositories.memory_repository import MemoryRepository
from app.repositories.sheets_repository import SheetsRepository


def build_repository(config) -> Repository:
    if config.database_backend == "sheets":
        return SheetsRepository(config)
    return MemoryRepository(config)


def repository(request: Request) -> Repository:
    return request.app.state.repository
