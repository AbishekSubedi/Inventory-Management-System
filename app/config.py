import os
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent


class Config(BaseModel):
    app_name: str = "Gaia Inventory"
    location_name: str = "Longmont"
    app_env: str = "development"
    database_backend: Literal["memory", "sheets"] = "memory"
    google_sheets_id: str = ""
    google_service_account_file: str = ""
    timezone: str = "America/Denver"
    session_hours: int = Field(default=12, ge=1, le=720)
    currency: str = "USD"

    @model_validator(mode="after")
    def validate_backend(self):
        ZoneInfo(self.timezone)
        if self.database_backend == "sheets" and not (
            self.google_sheets_id and self.google_service_account_file
        ):
            raise ValueError("Set GOOGLE_SHEETS_ID and GOOGLE_SERVICE_ACCOUNT_FILE for Sheets.")
        return self

    @classmethod
    def load(cls):
        load_dotenv(ROOT / ".env")
        return cls(**{key: os.environ[key.upper()] for key in cls.model_fields
                      if key.upper() in os.environ})
