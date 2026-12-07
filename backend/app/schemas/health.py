"""Existing public root health response, contract sections 6.11 and 7.1."""
from typing import Literal

from app.core.schemas import CamelModel


class HealthDto(CamelModel):
    service: str
    version: str
    database: Literal["up"]
