"""Shared FastAPI dependencies."""
from __future__ import annotations

from fastapi import HTTPException, Request

from app.context import AppContext
from app.core.domain import Domain, get_domain
from app.services.collector import Collector
from app.services.issuance import IssuanceService


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def issuance(request: Request) -> IssuanceService:
    return IssuanceService(ctx(request))


def collector(request: Request) -> Collector:
    c = ctx(request)
    return Collector(c.registry, c.chain, c.store, c.settings.chain_id)


def domain_or_404(name: str) -> Domain:
    try:
        return get_domain(name)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
