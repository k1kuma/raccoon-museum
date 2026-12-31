"""Managed identity boundary for the isolated sample league rehearsal."""
from fastapi import Header

from .archive_identity import introspected_subject


def verified_league_read(authorization: str | None = Header(default=None)) -> str:
    return introspected_subject(authorization, required_scope="league:read", config_prefix="MUSEUM_LEAGUE_IDP_")


def verified_league_write(authorization: str | None = Header(default=None)) -> str:
    return introspected_subject(authorization, required_scope="league:write", config_prefix="MUSEUM_LEAGUE_IDP_")
