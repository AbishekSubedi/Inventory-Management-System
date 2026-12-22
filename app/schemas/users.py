from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr, StrictBool

from app.permissions import Role


class Confirmed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]


class Profile(BaseModel):
    full_name: str
    username: str
    email: str = ""
    role: Role


class TemporaryPassword(BaseModel):
    password: SecretStr
    confirmation: SecretStr


class Create(Confirmed, Profile, TemporaryPassword):
    pass


class Existing(Confirmed):
    updated_at: str


class Edit(Existing, Profile):
    pass


class Reset(Existing, TemporaryPassword):
    pass


class Status(Existing):
    active: StrictBool
