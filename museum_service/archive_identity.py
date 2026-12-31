"""Managed identity adapter for the isolated historical archive rehearsal.

Only providers with authenticated RFC 7662 introspection and the required claims
are supported. No local password handling, demo-token fallback, or auto-enrollment.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from fastapi import Header, HTTPException


@dataclass(frozen=True)
class IdentityConfig:
    issuer: str
    audience: str
    endpoint: str
    client_id: str
    client_secret: str = field(repr=False)

    @classmethod
    def load(cls, prefix: str = "MUSEUM_ARCHIVE_IDP_"):
        values = [os.environ.get(f"{prefix}{name}", "") for name in
                  ("ISSUER", "AUDIENCE", "INTROSPECTION_URL", "CLIENT_ID", "CLIENT_SECRET")]
        if not all(values):
            raise HTTPException(503, "Archive authentication is not configured")
        config = cls(*values)
        for url in (config.issuer, config.endpoint):
            try:
                parsed = urlsplit(url)
                valid = (parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username
                         and not parsed.password and not parsed.fragment and not parsed.query)
            except ValueError:
                valid = False
            if not valid:
                raise HTTPException(503, "Archive authentication is not configured")
        return config


def identity_subject(issuer: str, subject: str) -> str:
    """A stable namespaced membership key, independent of email and display name."""
    return "idp:" + hashlib.sha256(json.dumps([issuer, subject], ensure_ascii=True,
                                                separators=(",", ":")).encode()).hexdigest()


def introspected_subject(authorization: str | None, *, required_scope: str, config_prefix: str) -> str:
    config = IdentityConfig.load(config_prefix)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Invalid credentials")
    token = authorization[7:]
    if not token or len(token) > 8192 or not token.isascii() or any(c.isspace() for c in token):
        raise HTTPException(401, "Invalid credentials")
    try:
        # HTTPS certificate validation on, no redirects, no token caching or URL query tokens.
        with httpx.Client(timeout=5.0, follow_redirects=False, trust_env=False) as client:
            response = client.post(config.endpoint, data={"token": token, "token_type_hint": "access_token"},
                                   auth=(config.client_id, config.client_secret))
        response.raise_for_status()
        claims = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Archive authentication unavailable") from None
    now = time.time()
    if not isinstance(claims, dict):
        raise HTTPException(503, "Archive authentication unavailable")
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience
    subject = claims.get("sub")
    scopes = claims.get("scope")
    expiry = claims.get("exp")
    not_before = claims.get("nbf", 0)
    if (claims.get("active") is not True or claims.get("iss") != config.issuer
            or not isinstance(audiences, list) or not all(isinstance(a, str) for a in audiences)
            or config.audience not in audiences
            or type(expiry) is not int or expiry <= now
            or type(not_before) is not int or not_before > now
            or not isinstance(subject, str) or not subject.strip() or len(subject) > 512
            or not isinstance(scopes, str) or required_scope not in scopes.split()
            or str(claims.get("token_type", "")).lower() != "bearer"):
        raise HTTPException(401, "Invalid credentials")
    return identity_subject(config.issuer, subject)


def verified_subject(authorization: str | None = Header(default=None)) -> str:
    return introspected_subject(authorization, required_scope="archive:read", config_prefix="MUSEUM_ARCHIVE_IDP_")
