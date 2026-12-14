# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""FastAPI application for cvcpkg-server.

This module defines all REST API endpoints for package publishing,
serving, catalog management, token administration, and audit trail
inspection.

All mutating endpoints require a bearer token with an appropriate
role.  Read-only endpoints (GET /v1/catalog, GET /v1/packages,
GET /v1/download) are unauthenticated by default but can be locked
down via configuration.

When ``CVCPKG_DATABASE_URL`` is set the server uses PostgreSQL for
persistent state; otherwise it falls back to YAML files on disk.
"""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import logging
import os
import re as _re
import secrets
import signal
import tempfile
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import (
    Body,
    Depends,
    FastAPI,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from pydantic import AfterValidator
from starlette.datastructures import Headers, MutableHeaders

from cvcpkg import __version__
from cvcpkg.platform import (
    NEUTRAL_CONFIG,
    NEUTRAL_LINK,
    NEUTRAL_VARIANTS_HEADER,
    expand_neutral_bundles,
    variant_for,
)
from cvcpkg.server import archive_store
from cvcpkg.server.limits import (
    DEFAULT_MAX_UPLOAD_BYTES,
    parse_size,
)
from cvcpkg.server.audit import AuditLog
from cvcpkg.server.auth import TokenStore
from cvcpkg.server.catalog_cache import CatalogBody, CatalogCache, accepts_gzip, etag_matches
from cvcpkg.server.models import (
    ActivityResponse,
    AuditAction,
    AuditLogResponse,
    BackfillDepsRequest,
    DeviceAuthRequest,
    DevicePollRequest,
    RevokeRequest,
    BuilderHeartbeatRequest,
    BuilderHeartbeatResponse,
    BuilderInfo,
    BuilderListResponse,
    BuilderRegisterRequest,
    BuilderSystemStats,
    BuilderUpdateRequest,
    BuildJobAlreadyClaimedError,
    BuildJobClaimRequest,
    BuildJobCompleteRequest,
    BuildJobFailRequest,
    BuildJobInfo,
    BuildJobListResponse,
    BuildJobNotActiveError,
    BuildJobStatus,
    BuildJobSubmitRequest,
    BuildLogAppendRequest,
    CacheStatusResponse,
    CatalogResponse,
    DagSubmitRequest,
    DagSubmitResponse,
    EmailUpdateRequest,
    FacetBucket,
    HealthResponse,
    MirrorInfo,
    MirrorListResponse,
    MirrorRegisterRequest,
    OrgCreateRequest,
    OrgDetailResponse,
    OrgInfo,
    OrgListResponse,
    OrgRole,
    OrgUpdateRequest,
    PackageEventKind,
    PackageInfo,
    PackageListResponse,
    ProfileUpdateRequest,
    PublishResponse,
    RecipeInfo,
    RecipeListResponse,
    RegistrationMode,
    RegistrationRequest,
    RegistrationResponse,
    SearchFacets,
    SearchPackageGroup,
    SearchResponse,
    TagCreateRequest,
    TagInfo,
    TagListResponse,
    TagUpdateRequest,
    TelemetryPayload,
    TokenCreateRequest,
    TokenCreateResponse,
    TokenRecord,
    TokenRequestListResponse,
    TokenRequestStatus,
    TokenRole,
    TokenRotateRequest,
    TokenRotateResponse,
    UploadInitMetadata,
    UserListResponse,
    UserProfileResponse,
    WebhookInfo,
    WebhookListResponse,
    WebhookRegisterRequest,
    WebhookUpdateRequest,
)
from cvcpkg.server import admin_ui
from cvcpkg.server import cli_auth as _cli_auth_mod
from cvcpkg.server import csrf as _csrf_mod
from cvcpkg.server import link_ui
from cvcpkg.server import pairing as _pairing_mod
from cvcpkg.server import principals as _principals_mod
from cvcpkg.server import sessions as _sessions_mod
from cvcpkg.server.oidc import OidcConfig as _OidcConfig
from cvcpkg.server.oidc import load_providers as _oidc_load_providers
from cvcpkg.server.oidc import validate_registry as _oidc_validate_registry
from cvcpkg.server.search_rank import group_sort_key, relevance_rank, summarize_group
from cvcpkg.server.search_sort import (
    check_sort_group,
    parse_sort,
    sort_bundles,
    sort_groups,
    validate_sort_param,
)

# ── State ───────────────────────────────────────────────────────

_INDEX_FILE = "index.yaml"
_ARCHIVES_DIR = "archives"
_LOGS_DIR = "logs"
_START_TIME = 0.0

# ── Configurable limits ────────────────────────────────────────


# Maximum upload size (default 4 GiB, see server.limits).  Settable with
# `cvcpkg server run --max-upload-bytes 8GB` or CVCPKG_MAX_UPLOAD_BYTES; an
# unparseable value falls back to the default rather than refusing to boot.
MAX_UPLOAD_BYTES = parse_size(
    os.environ.get("CVCPKG_MAX_UPLOAD_BYTES", ""), default=DEFAULT_MAX_UPLOAD_BYTES
)

# Chunked upload chunk size (default 8 MiB)
CHUNK_SIZE = int(os.environ.get("CVCPKG_CHUNK_SIZE", str(8 * 1024 * 1024)))

# Upload session expiry in seconds (default 1 hour)
UPLOAD_SESSION_TTL = int(os.environ.get("CVCPKG_UPLOAD_SESSION_TTL", "3600"))

# Rate limiting: requests per minute for write endpoints
RATE_LIMIT_RPM = int(os.environ.get("CVCPKG_RATE_LIMIT_RPM", "300"))

# Default storage limit per organization in bytes (default 10 GiB).  Parsed like
# CVCPKG_MAX_UPLOAD_BYTES ("250GB" works), and an empty value -- what the
# compose ``${VAR:-}`` passthrough injects when the operator sets nothing --
# keeps the default instead of crashing int("") at import.
ORG_STORAGE_LIMIT_BYTES = parse_size(
    os.environ.get("CVCPKG_ORG_STORAGE_LIMIT_BYTES", ""), default=10 * 1024 * 1024 * 1024
)

# Global cache storage limit in bytes across all namespaces (default 100 GiB, 0 = unlimited)
GLOBAL_CACHE_STORAGE_LIMIT_BYTES = parse_size(
    os.environ.get("CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES", ""), default=100 * 1024 * 1024 * 1024
)

# Server-wide settings an admin can change without a redeploy (PATCH
# /v1/admin/settings), by key: the module global holding the setting's
# env-var-or-default value, and that env var.  On a server with the database
# that is not a mirror, a value an admin stored in ``server_settings`` wins
# over both (see _server_setting).  Elsewhere a PATCH rebinds the module
# global, in memory only, as it always has.
_SERVER_SETTINGS: dict[str, tuple[str, str]] = {
    "global_cache_storage_limit_bytes": (
        "GLOBAL_CACHE_STORAGE_LIMIT_BYTES",
        "CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES",
    ),
    "org_storage_limit_bytes": ("ORG_STORAGE_LIMIT_BYTES", "CVCPKG_ORG_STORAGE_LIMIT_BYTES"),
}


def _env_setting_source(env_var: str) -> str:
    """``env`` when *env_var* holds a size the server uses, else ``default``.

    The globals above fall back to the default on an empty or unparseable
    value, so a set but mistyped env var still leaves the default in force.
    """
    try:
        parse_size(os.environ.get(env_var, ""))
    except ValueError:
        return "default"
    return "env"


# Where each setting's module global came from: "env" or "default", or
# "runtime" once a PATCH rebinds it in memory (a mirror, or no database).
_SERVER_SETTING_SOURCES: dict[str, str] = {
    key: _env_setting_source(env_var) for key, (_glob, env_var) in _SERVER_SETTINGS.items()
}

# CORS allowed origins (comma-separated, empty = deny all cross-origin)
CORS_ALLOWED_ORIGINS = [
    o.strip() for o in os.environ.get("CVCPKG_CORS_ORIGINS", "").split(",") if o.strip()
]

# Download stats graph configuration
DOWNLOAD_GRAPH_DAYS = int(os.environ.get("CVCPKG_DOWNLOAD_GRAPH_DAYS", "30"))
DOWNLOAD_GRAPH_COLOR = os.environ.get("CVCPKG_DOWNLOAD_GRAPH_COLOR", "#3273dc")
DOWNLOAD_GRAPH_FILL_COLOR = os.environ.get(
    "CVCPKG_DOWNLOAD_GRAPH_FILL_COLOR", "rgba(50,115,220,0.15)"
)
DOWNLOAD_GRAPH_HEIGHT = int(os.environ.get("CVCPKG_DOWNLOAD_GRAPH_HEIGHT", "200"))

# ── Mirror configuration ────────────────────────────────────────

# When True, the server runs as a read-only mirror of an upstream.
MIRROR_MODE = os.environ.get("CVCPKG_MIRROR_MODE", "").lower() in ("1", "true", "yes")

# Upstream server URL to mirror from (required when MIRROR_MODE is True).
MIRROR_UPSTREAM = os.environ.get("CVCPKG_MIRROR_UPSTREAM", "")

# Token for accessing private packages on the upstream server.
MIRROR_TOKEN = os.environ.get("CVCPKG_MIRROR_TOKEN", "")

# Sync interval in seconds (how often the mirror pulls the upstream catalog).
MIRROR_SYNC_INTERVAL = int(os.environ.get("CVCPKG_MIRROR_SYNC_INTERVAL", "3600"))

# Also sync the archives themselves (not just the catalog index).  Without
# this a mirror's /v1/download serves only whatever archives were seeded
# out-of-band and 404s for everything published upstream afterwards.
MIRROR_SYNC_ARCHIVES = os.environ.get("CVCPKG_MIRROR_SYNC_ARCHIVES", "1").lower() in (
    "1",
    "true",
    "yes",
)

# Cap on archives fetched per sync cycle (bounds bandwidth/disk per cycle;
# the next cycle continues where this one stopped).
MIRROR_MAX_ARCHIVES_PER_SYNC = int(os.environ.get("CVCPKG_MIRROR_MAX_ARCHIVES_PER_SYNC", "200"))

# Health check interval for registered mirrors (on the primary).
MIRROR_HEALTH_CHECK_INTERVAL = int(os.environ.get("CVCPKG_MIRROR_HEALTH_CHECK_INTERVAL", "300"))

# Consecutive health check failures before marking a mirror unhealthy.
MIRROR_MAX_FAILURES = int(os.environ.get("CVCPKG_MIRROR_MAX_FAILURES", "3"))

# ── Upstream populate configuration ─────────────────────────────

# When set (and the server is not in mirror mode), a background loop
# periodically imports packages this server does not have from the
# given upstream — e.g. a dev server populating itself from
# https://cvcpkg.org so dev builders don't rebuild what is already
# published upstream.  Unlike mirror mode, the server stays fully
# writable: local publishes and upstream imports coexist, deduplicated
# by (name, version, platform, arch, build_type, link).  DB backend
# required.
POPULATE_UPSTREAM = os.environ.get("CVCPKG_POPULATE_UPSTREAM", "")

# Bearer token for the upstream (only needed for private upstreams).
POPULATE_UPSTREAM_TOKEN = os.environ.get("CVCPKG_POPULATE_UPSTREAM_TOKEN", "")

# When set, an edge/satellite cluster (POPULATE_UPSTREAM set) restores the
# strict rule that its public namespace is a read-only mirror of upstream:
# local public publishes are rejected (409).  Default (unset): an edge accepts
# local public publishes and instead WARNS that the build diverges from — and
# locally shadows — the canonical upstream package (the populate loop already
# never overwrites a local publish, so local precedence holds either way).
EDGE_STRICT_PUBLIC = os.environ.get("CVCPKG_EDGE_STRICT_PUBLIC", "").lower() in (
    "1",
    "true",
    "yes",
)


def _reject_noncanonical_platform_arch(platform: str, arch: str) -> None:
    """422 on platform/arch values outside the canonical keyspace.

    Prevents a misconfigured client (e.g. raw `uname -m` giving 'aarch64'
    or BSD 'amd64') from silently minting an orphan catalog keyspace that
    no canonical consumer will ever query. Empty strings remain allowed
    for backward compatibility.
    """
    from cvcpkg.platform import ARCH_ALIASES, CANONICAL_ARCHES, CANONICAL_PLATFORMS

    if platform and platform not in CANONICAL_PLATFORMS:
        raise HTTPException(
            422,
            f"non-canonical platform '{platform}'; expected one of "
            f"{sorted(CANONICAL_PLATFORMS)}",
        )
    if arch and arch not in CANONICAL_ARCHES:
        hint = ARCH_ALIASES.get(arch.strip().lower())
        suffix = f" (did you mean '{hint}'?)" if hint else ""
        raise HTTPException(
            422,
            f"non-canonical arch '{arch}'; expected one of " f"{sorted(CANONICAL_ARCHES)}{suffix}",
        )


def _neutral_variant(platform: str, arch: str, build_type: str, link: str) -> tuple[str, str]:
    """The (build_type, link) a published bundle is recorded under.

    An any/noarch bundle is config/link-neutral: it is recorded as none/none
    whatever the client sent, so an older client's (or builder's) release/shared,
    debug/static, ... uploads of one noarch bundle land on ONE catalog row, the
    later ones answered 409 "already published".

    A concrete-platform bundle may be none/none too: every bundle of a recipe
    with an ``any`` entry is (a pure-Python column's windows one), which only
    the client, holding the recipe, can tell.  Half of it -- ``none`` with a
    real config or link -- is refused.
    """
    build_type, link = variant_for(platform, arch, build_type, link)
    if (build_type == NEUTRAL_CONFIG) != (link == NEUTRAL_LINK):
        raise HTTPException(
            422,
            f"config/link 'none' marks a config/link-neutral bundle and must be "
            f"given for both, not {build_type}/{link}",
        )
    return build_type, link


def _reject_overlong_package_fields(**fields: str) -> None:
    """422 when a value cannot fit its ``packages`` column.

    PostgreSQL and MySQL refuse an over-long VARCHAR only at INSERT, which
    surfaced as a bare 500 once the whole archive had been uploaded; the
    builder logs nothing but "publish completed with 1 error(s)".  The limits
    are read from the ORM, so they follow the schema.
    """
    from cvcpkg.server.db import PackageRow

    cols = PackageRow.__table__.c
    for column, value in fields.items():
        limit = getattr(cols[column].type, "length", None)
        if limit is not None and value and len(value) > limit:
            raise HTTPException(
                422,
                f"{column} is {len(value)} characters; the catalog stores at most {limit}",
            )


# Advertised in /healthz: publish metadata whose size grows with the bundle
# (required_deps, provides) may travel in the request body.  A bundle with
# hundreds of runtime deps (wezterm-crates declares 645) encodes them as a
# ~50 KB query string, and cvcpkg.org's front end refuses any request line over
# ~8 KB with 414 before the app sees it.  Clients check for this feature rather
# than send the lists in a body an older server would ignore, recording [].
PUBLISH_METADATA_BODY_FEATURE = "publish-metadata-body"


def _json_list_param(field: str, query_value: str, body_value: object) -> str:
    """The JSON-encoded list for *field*: the body's value when given, else the query's.

    422 unless it is a JSON list: the DB path stores the string verbatim, and
    every catalog read parses it back as one.
    """
    if body_value is None:
        raw = query_value
    elif isinstance(body_value, str):
        raw = body_value
    else:
        raw = json.dumps(body_value)
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    if not isinstance(parsed, list):
        raise HTTPException(422, f"{field} must be a JSON-encoded list")
    return raw


def _name_list_param(field: str, query_value: str, body_value: object) -> str:
    """*field* as stored: a JSON list of non-empty names.

    Stricter than ``_json_list_param``, for lists the client compares by name.
    """
    raw = _json_list_param(field, query_value, body_value)
    names = json.loads(raw)
    if not all(isinstance(n, str) and n for n in names):
        raise HTTPException(422, f"{field} entries must be non-empty names")
    return raw


def _capability_list_param(query_value: str, body_value: object) -> str:
    """``requires_capabilities`` as stored: a JSON list of non-empty names.

    The resolver compares these names with the host's capability set, so an
    entry that is not a string can never be met and would hide the bundle from
    every host.
    """
    return _name_list_param("requires_capabilities", query_value, body_value)


def _conflicts_list_param(query_value: str, body_value: object) -> str:
    """``conflicts`` as stored: a JSON list of non-empty package names.

    ``cvcpkg install`` compares them with the names it installs and the names
    already in the prefix; an entry that is not a name could never match.
    """
    return _name_list_param("conflicts", query_value, body_value)


def _edge_public_publish_warning(org: str) -> str:
    """Advise (or, in strict mode, forbid) a local public publish on an edge.

    A cluster that populates its public catalog from an upstream primary
    (``POPULATE_UPSTREAM`` set) mirrors the public namespace (``org_slug == ""``)
    from upstream.  A *local* publish into that namespace diverges from — and
    locally shadows — the canonical upstream package of the same coordinates.

    By default this is allowed: the populate loop already skips any variant that
    exists locally, so the local build keeps precedence and is never overwritten
    by a later sync.  This returns a human-readable warning describing the
    divergence (empty string when there is nothing to warn about), which the
    publish endpoints surface to the publisher and log server-side.

    In strict mode (``CVCPKG_EDGE_STRICT_PUBLIC``) the public namespace is
    treated as read-only and the publish is rejected with 409 instead.
    """
    if not (POPULATE_UPSTREAM and not org):
        return ""
    if EDGE_STRICT_PUBLIC:
        raise HTTPException(
            409,
            "this cluster mirrors its public catalog from an upstream primary "
            f"({POPULATE_UPSTREAM}) and runs in strict mode "
            "(CVCPKG_EDGE_STRICT_PUBLIC); the public namespace is read-only. "
            "Publish into an organization instead (pass --org / org=...).",
        )
    return (
        "publishing to the public namespace on a cluster that mirrors "
        f"{POPULATE_UPSTREAM}: this local build diverges from and shadows the "
        "canonical upstream package. It takes local precedence and the populate "
        "loop will not overwrite it. Publish into an organization (--org) if you "
        "did not intend to shadow upstream."
    )


def _redact_org_storage(org):
    """Return a copy of *org* with the member/admin-only storage figures nulled.

    Storage limit + usage are visible only to org members and super-admins; the
    API nulls them for everyone else so the SPA simply omits the storage UI.
    """
    return org.model_copy(update={"storage_limit_bytes": None, "storage_used_bytes": None})


# Seconds between populate syncs.
POPULATE_INTERVAL = int(os.environ.get("CVCPKG_POPULATE_INTERVAL", "900"))

# Cap on archives imported per sync cycle (bounds bandwidth/disk per
# cycle; the next cycle continues where this one stopped).
POPULATE_MAX_PER_SYNC = int(os.environ.get("CVCPKG_POPULATE_MAX_PER_SYNC", "200"))


# Selective-mirroring policy (Phase 12): package-name allow/deny lists,
# the platform allowlist above, and a per-package size cap.  Built from
# the CVCPKG_POPULATE_* environment; see server/mirror_policy.py.  The
# default per-package cap is MAX_UPLOAD_BYTES.
def _load_mirror_policy():
    from cvcpkg.server.mirror_policy import MirrorPolicy

    return MirrorPolicy.from_env(default_max_bytes=MAX_UPLOAD_BYTES)


# Total-size budget for the upstream-mirrored cache (Phase 12).  When the
# populate-origin public packages exceed this, the least-downloaded ones
# are evicted after each sync (they re-populate on demand).  0 == unbounded.
POPULATE_MAX_MIRROR_BYTES = int(os.environ.get("CVCPKG_POPULATE_MAX_MIRROR_BYTES", "0"))


# Registration mode: "open" (default) or "admin-gated".
REGISTRATION_MODE = RegistrationMode(os.environ.get("CVCPKG_REGISTRATION_MODE", "open"))

# When set, `cvcpkg server run --require-auth-reads` (or docker-compose's
# REQUIRE_AUTH_READS) enables the gate.  The CLI/docker path only ever sets
# this env var — it never calls create_app() directly — so create_app() must
# read it back rather than rely solely on its require_auth_for_reads param.
REQUIRE_AUTH_FOR_READS = os.environ.get("CVCPKG_SERVER_REQUIRE_AUTH_READS", "").lower() in (
    "1",
    "true",
    "yes",
)

logger = logging.getLogger("cvcpkg.server")


class ServerState:
    """Mutable server-wide state, initialised at startup."""

    state_dir: Path
    storage_uri: str
    tokens: TokenStore
    audit: AuditLog
    index: dict  # The in-memory catalog index
    require_auth_for_reads: bool

    def __init__(
        self,
        state_dir: Path,
        storage_uri: str = "",
        require_auth_for_reads: bool = False,
    ) -> None:
        self.state_dir = state_dir
        # Precedence: explicit param (--storage) > persisted (a prior
        # `storage migrate` writes storage.yaml) > default (local file://).
        # Persisting means a migrated server keeps serving from the new
        # backend across restarts without re-passing --storage.
        self.storage_uri = storage_uri or archive_store.load_storage_uri(
            state_dir, f"file://{state_dir}"
        )
        self.require_auth_for_reads = require_auth_for_reads
        self.tokens = TokenStore(state_dir)
        self.audit = AuditLog(state_dir)
        self.index = self._load_index()

    def _load_index(self) -> dict:
        idx_path = self.state_dir / _INDEX_FILE
        if idx_path.is_file():
            with open(idx_path) as f:
                data = yaml.safe_load(f)
            if isinstance(data, dict):
                return data
        return {"schema_version": 1, "revision": 0, "bundles": []}

    def save_index(self) -> None:
        self.index["revision"] = self.index.get("revision", 0) + 1
        idx_path = self.state_dir / _INDEX_FILE
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(idx_path, "w") as f:
            yaml.safe_dump(self.index, f, default_flow_style=False, sort_keys=False)

    def archives_dir(self) -> Path:
        d = self.state_dir / _ARCHIVES_DIR
        d.mkdir(parents=True, exist_ok=True)
        return d

    def logs_dir(self) -> Path:
        d = self.state_dir / _LOGS_DIR
        d.mkdir(parents=True, exist_ok=True)
        return d


# Singleton — set by create_app() or lifespan
_state: ServerState | None = None
_use_db: bool = False
_db_tokens = None  # DbTokenStore when using DB backend
_db_audit = None  # DbAuditLog when using DB backend
_db_packages = None  # DbPackageIndex when using DB backend
_db_orgs = None  # DbOrgStore when using DB backend
_db_principals = None  # DbPrincipalStore when using DB backend
_db_settings = None  # DbServerSettingsStore when using DB backend


def _acts_as(actor: TokenRecord, name: str) -> bool:
    """True if *actor* may act on the token row called *name*.

    A delegated token verifies as its principal (``joe``), so comparing
    ``actor.name`` alone permanently refuses it access to its own row
    (``joe.laptop``) — which made rotate, the documented response to a leaked
    secret, admin-only for precisely the tokens most likely to leak.

    The ``actor.name`` branch stays first: the in-memory TokenStore never sets
    ``credential_name``, so a bare swap would 403 every non-database deployment.
    """
    if actor.name == name:
        return True
    return bool(getattr(actor, "credential_name", "")) and actor.credential_name == name


def _esc_text(value: object) -> str:
    """HTML-escape a string destined for a flash banner."""
    from cvcpkg.server.admin_ui import _esc

    return _esc(value)


def _esc_role(role) -> str:
    return _esc_text(getattr(role, "value", role))


def _fallback_state_key() -> bytes:
    """A per-process key for signing session cookies when none is configured.

    Same reasoning as the admin dashboard's fallback: signing with a
    publicly-known constant would let anyone forge a session, so an
    unconfigured deployment gets a random key that is valid within the process
    and unforgeable outside it.
    """
    import secrets as _s

    global _FALLBACK_STATE_KEY
    if not _FALLBACK_STATE_KEY:
        _FALLBACK_STATE_KEY = _s.token_bytes(32)
    return _FALLBACK_STATE_KEY


_FALLBACK_STATE_KEY: bytes = b""
_db_sessions = None  # DbSessionStore when using DB backend
_db_cli_auth = None  # DbCliAuthStore when using DB backend (cvcpkg login broker)
_db_downloads = None  # DbDownloadStore when using DB backend
_db_telemetry = None  # DbTelemetryStore when using DB backend
_db_mirrors = None  # DbMirrorStore when using DB backend
_db_tags = None  # DbTagStore when using DB backend
_db_token_requests = None  # DbTokenRequestStore when using DB backend
_db_builders = None  # DbBuilderStore when using DB backend
_db_build_jobs = None  # DbBuildJobStore when using DB backend
_db_recipes = None  # DbRecipeStore when using DB backend
_db_webhooks = None  # DbWebhookStore when using DB backend
_db_events = None  # DbPackageEventStore when using DB backend (activity feed)
_live_hub = None  # live.LiveHub when using DB backend (/v1/live/ws)


#: Audit actions that change what the activity feed or the builders page shows.
_LIVE_ACTIVITY_ACTIONS = frozenset({"publish", "yank", "unyank", "delete", "nuke"})


def _live_poke(topic: str | None = None) -> None:
    """Tell live pages that *topic* changed (a no-op with nobody watching)."""
    if _live_hub is not None:
        _live_hub.poke(topic)


def _get_state() -> ServerState:
    if _state is None:
        raise RuntimeError("server not initialised")
    return _state


async def _release_org_storage(removed: list[dict]) -> None:
    """Take *removed* bundles' bytes off their orgs' legacy storage counters.

    Org caps no longer read ``organizations.storage_used_bytes``: they count
    the org's live bytes from ``packages`` (``DbOrgStore._live_used``), so a
    yank frees room at once.  The counter is still kept as before -- publish
    adds, whatever finally deletes the row subtracts -- only so a rollback to
    a release that reads it finds it right.  Drop it in a later release.
    """
    if _db_orgs is None:
        return
    deltas: dict[str, int] = {}
    for d in removed:
        slug = d.get("org_slug", "")
        if slug:
            deltas[slug] = deltas.get(slug, 0) + int(d.get("size_bytes") or 0)
    for slug, delta in deltas.items():
        await _db_orgs.update_storage_used(slug, -delta)


def _settings_in_db() -> bool:
    """True when admin settings live in the ``server_settings`` table.

    That is a server with the database that is not a mirror.  A mirror (it
    takes no publishes) and a server without the database keep the old
    behaviour: a PATCH changes a setting in memory until the next restart.
    """
    return _use_db and _db_settings is not None and not MIRROR_MODE


def _env_setting(key: str) -> int:
    """Setting *key*'s env-var-or-default value (its module global)."""
    return globals()[_SERVER_SETTINGS[key][0]]


async def _server_setting(key: str) -> int:
    """The value of server-wide setting *key* in force now.

    A value an admin stored in the database wins, then the env var, then the
    built-in default.  Read on each use rather than cached, so a PATCH reaches
    every worker at once.
    """
    if _settings_in_db():
        stored = await _db_settings.get(key)
        if stored is not None:
            return stored
    return _env_setting(key)


# Largest value a server_settings row (BIGINT) can hold.
_SETTING_MAX = 2**63 - 1


def _parse_setting_value(key: str, raw: object) -> int:
    """A PATCHed setting value in bytes: a count, or a size like ``"250GiB"``."""
    val: int | None = None
    if isinstance(raw, int) and not isinstance(raw, bool):
        val = raw
    elif isinstance(raw, float) and raw.is_integer():
        val = int(raw)
    elif isinstance(raw, str):
        try:
            val = parse_size(raw)
        except ValueError:
            val = None
    if val is None:
        raise HTTPException(422, f"{key} must be a byte count or a size such as '250GiB'")
    if val < 0:
        raise HTTPException(422, f"{key} must be >= 0")
    if val > _SETTING_MAX:
        raise HTTPException(422, f"{key} must be at most {_SETTING_MAX}")
    return val


class _AuditCtx:
    """Handle yielded by :func:`_audit_txn`.

    ``detail``/``target`` may be updated inside the block for audit fields
    that are only known after the mutation runs.  Set ``skip = True`` to
    suppress the audit entry when the block turned out to be a no-op (e.g.
    "already cancelled" paths that still return success but changed
    nothing).  ``session`` is the shared unit-of-work session on the DB
    backend (None on the YAML backend); handlers rarely need it because
    store methods join the ambient session automatically.
    """

    __slots__ = ("target", "detail", "session", "skip")

    def __init__(self, target: str, detail: str) -> None:
        self.target = target
        self.detail = detail
        self.session = None
        self.skip = False


@asynccontextmanager
async def _audit_txn(
    action: AuditAction,
    actor: str,
    target: str,
    detail: str = "",
) -> AsyncIterator[_AuditCtx]:
    """Run a mutation and its audit entry as one atomic unit.

    On the DB backend the block body (store mutations) and the audit
    append share a single transaction that commits once on clean exit and
    rolls back on any exception — so a crash can no longer leave a
    mutation applied but unlogged.  The audit-append lock is held across
    the whole transaction (including commit) so concurrent audited writes
    cannot fork the hash chain.  On the YAML backend the mutation persists
    immediately and the audit entry is written right after, preserving the
    original behaviour.

    Tradeoff: holding the append lock across the whole transaction (rather
    than only the audit row's read-last→insert→commit) serializes audited
    *writes* within a worker.  Narrowing the window would reintroduce a
    chain fork under SQLite's transaction-level snapshot isolation (a
    read-last after a lock-free mutation could miss a concurrent commit),
    so correctness wins here.  Audited writes are low-QPS; only rare bulk
    operations (cache GC, large DAG submits) hold it long enough to matter,
    and reads/downloads are never audited and never blocked.

    Usage::

        async with _audit_txn(AuditAction.token_revoke, actor.name, name) as ac:
            if _use_db:
                ok = await _db_tokens.revoke(name)
            else:
                ok = state.tokens.revoke(name)
            if not ok:
                raise HTTPException(404, ...)   # rolls back, no audit row
            ac.detail = "..."                    # optional post-mutation detail
    """
    ctx = _AuditCtx(target=target, detail=detail)
    if _use_db:
        from cvcpkg.server.db import atomic_session, audit_append_lock

        async with audit_append_lock():
            async with atomic_session() as session:
                ctx.session = session
                yield ctx
                if not ctx.skip:
                    await _db_audit.record(action, actor, ctx.target, ctx.detail)
            # atomic_session commits here, still holding the append lock.
        # Committed: live pages may read it now.
        if action.value in _LIVE_ACTIVITY_ACTIONS:
            _live_poke("activity")
        elif action.value.startswith("builder_"):
            _live_poke("builders")
    else:
        yield ctx
        if not ctx.skip:
            _get_state().audit.record(action, actor, ctx.target, ctx.detail)


# ── Chunked upload session tracking ────────────────────────────


@dataclass
class UploadSession:
    """Tracks an in-progress chunked upload."""

    upload_id: str
    name: str
    version: str
    platform: str
    arch: str
    build_type: str
    link: str
    signature: str
    key_fingerprint: str
    release_tag: str
    recipe_version: str
    actor_name: str
    temp_path: Path
    description: str = ""
    homepage: str = ""
    pkg_license: str = ""
    maintainer: str = ""
    tags: str = ""
    required_deps: str = "[]"
    provides: str = "[]"
    requires_capabilities: str = "[]"
    conflicts: str = "[]"
    org: str = ""
    hasher: hashlib._Hash = field(default_factory=lambda: hashlib.sha256())
    bytes_received: int = 0
    total_size: int = 0  # 0 = unknown
    created_at: float = field(default_factory=time.monotonic)


# Map of upload_id -> UploadSession (process-local, single-worker safe)
_upload_sessions: dict[str, UploadSession] = {}


def _purge_expired_sessions() -> None:
    """Remove upload sessions older than UPLOAD_SESSION_TTL."""
    now = time.monotonic()
    expired = [
        uid for uid, s in _upload_sessions.items() if now - s.created_at > UPLOAD_SESSION_TTL
    ]
    for uid in expired:
        s = _upload_sessions.pop(uid, None)
        if s and s.temp_path.exists():
            s.temp_path.unlink(missing_ok=True)


# ── Helpers ─────────────────────────────────────────────────────

_DURATION_RE = _re.compile(r"^(\d+(?:\.\d+)?)\s*([smhd])$", _re.IGNORECASE)


def _parse_duration(value: str) -> float:
    """Parse a duration string like '14d', '2h', '30m' into seconds."""
    m = _DURATION_RE.match(value.strip())
    if not m:
        raise HTTPException(422, f"Invalid duration: {value!r}. Use e.g. '14d', '2h', '30m'.")
    amount = float(m.group(1))
    unit = m.group(2).lower()
    multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return amount * multipliers[unit]


_SEARCH_FIELDS = (
    "name",
    "version",
    "platform",
    "arch",
    "build_type",
    "link",
    "description",
    "tags",
    "maintainer",
    "license",
    "release_tag",
    "org",
)


def _local_search_filter(bundles: list[dict], search: str) -> list[dict]:
    """Case-insensitive substring match across ``_SEARCH_FIELDS`` on local bundles."""
    if not search:
        return list(bundles)
    q = search.lower()
    out = []
    for b in bundles:
        for f in _SEARCH_FIELDS:
            val = b.get(f)
            if val and q in str(val).lower():
                out.append(b)
                break
    return out


def _local_rank_bundles(bundles: list[dict], q: str) -> list[dict]:
    """*bundles* grouped by package (org/name), best match for *q* first.

    The file-index twin of the DB backend's relevance order (tiers in
    :mod:`cvcpkg.server.search_rank`); a package ranks at its best bundle's
    tier, and the sort is stable, so bundles keep their order within one.
    """
    best: dict[tuple[str, str], int] = {}
    for b in bundles:
        key = (b.get("org") or "", b.get("name") or "")
        rank = relevance_rank(key[1], b.get("tags") or "", q)
        best[key] = min(rank, best.get(key, rank))

    def _order(b: dict) -> tuple:
        org, name = b.get("org") or "", b.get("name") or ""
        return group_sort_key(best[(org, name)], name, org)

    return sorted(bundles, key=_order)


def _local_compute_facets(
    bundles: list[dict], *, max_buckets: int = 50
) -> dict[str, list[tuple[str, int]]]:
    """Compute facet buckets from a filtered list of local bundle dicts."""
    facet_keys = {
        "platforms": "platform",
        "archs": "arch",
        "build_types": "build_type",
        "links": "link",
        "releases": "release_tag",
        "orgs": "org",
        "licenses": "license",
    }
    counts: dict[str, dict[str, int]] = {k: {} for k in facet_keys}
    tag_counts: dict[str, int] = {}
    for b in bundles:
        for facet_name, facet_field in facet_keys.items():
            val = str(b.get(facet_field) or "").strip()
            if not val:
                continue
            counts[facet_name][val] = counts[facet_name].get(val, 0) + 1
        raw_tags = b.get("tags") or ""
        for t in str(raw_tags).split(","):
            t = t.strip()
            if not t:
                continue
            tag_counts[t] = tag_counts.get(t, 0) + 1

    def _sort_bucket(d: dict[str, int]) -> list[tuple[str, int]]:
        return sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:max_buckets]

    result = {name: _sort_bucket(d) for name, d in counts.items()}
    result["tags"] = _sort_bucket(tag_counts)
    return result


# ── Auth dependency ─────────────────────────────────────────────


def _extract_token(authorization: str | None = Header(None)) -> str | None:
    """Pull the bearer token from the Authorization header."""
    if authorization is None:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None


# Signals to a client (roadmap §5.3) that a *presented* credential failed to
# verify — as opposed to being forbidden — so the CLI can transparently refresh
# an expired ``cvcses_`` on a 401 instead of forcing a full re-login.
_INVALID_TOKEN_HEADERS = {"WWW-Authenticate": 'Bearer realm="cvcpkg", error="invalid_token"'}


def require_role(*roles: TokenRole, allow_grace: bool = False):
    """FastAPI dependency that requires one of the given roles.

    By default a pre-rotation *grace* secret (one still valid only because
    it is inside a rotation grace window) is rejected: the grace window
    exists so an automated consumer can keep *using* the credential (i.e.
    publishing) while the secret is swapped, NOT so it can administer
    tokens or org membership.  Allowing a grace secret to reach a
    control-plane endpoint would let a leaked old secret mint a fresh
    permanent credential or membership that outlives the window —
    defeating rotation as a leak remediation.  Data-plane publish/upload
    endpoints opt back in with ``allow_grace=True``.
    """

    async def _dep(authorization: str | None = Header(None)) -> TokenRecord:
        raw = _extract_token(authorization)
        if raw is None:
            raise HTTPException(401, "missing Authorization header")
        record = await _authenticate_token(raw)
        if record is None:
            raise HTTPException(401, "invalid or expired token", headers=_INVALID_TOKEN_HEADERS)
        if record.role not in roles:
            raise HTTPException(
                403,
                f"role '{record.role.value}' not in {[r.value for r in roles]}",
            )
        if record.via_previous_hash and not allow_grace:
            raise HTTPException(
                403,
                "the pre-rotation (grace-window) secret cannot perform this "
                "operation; use the current secret or an admin token",
            )
        return record

    return _dep


async def optional_reader_auth(authorization: str | None = Header(None)) -> TokenRecord | None:
    """For read endpoints: enforce auth only if configured."""
    state = _get_state()
    if not state.require_auth_for_reads:
        return None
    raw = _extract_token(authorization)
    if raw is None:
        raise HTTPException(401, "this server requires authentication for reads")
    record = await _authenticate_token(raw)
    if record is None:
        raise HTTPException(401, "invalid or expired token", headers=_INVALID_TOKEN_HEADERS)
    return record


async def optional_token(authorization: str | None = Header(None)) -> TokenRecord | None:
    """Resolve a bearer token if present to identify the caller for visibility
    filtering.  Never requires one UNLESS the server sets ``require_auth_for_reads``
    — in that case a missing/invalid token is rejected, so switching read
    endpoints from ``optional_reader_auth`` to this dependency does not silently
    open them on auth-required deployments."""
    state = _get_state()
    raw = _extract_token(authorization)
    if raw is None:
        if state.require_auth_for_reads:
            raise HTTPException(401, "this server requires authentication for reads")
        return None
    record = await _authenticate_token(raw)
    if record is None and state.require_auth_for_reads:
        raise HTTPException(401, "invalid or expired token", headers=_INVALID_TOKEN_HEADERS)
    return record


async def _authenticate_token(raw: str) -> TokenRecord | None:
    """Verify any cvcpkg bearer credential — the credential seam.

    ``cvcses_`` -> a CLI session (humans).  Its ``TokenRecord.name`` is the
    principal, so every downstream authorization predicate — ``is_member``,
    ``published_by``, the audit actor — behaves identically to a token named
    after the person, without touching any of those sites.
    ``cvctok_`` and legacy secrets -> the token store (machines; unchanged).

    The token self-service routes (PATCH email/profile, rotate) deliberately do
    NOT go through here — they verify against ``_db_tokens`` directly, so a
    session simply fails to verify there and can never administer a token.
    """
    if raw.startswith(_sessions_mod.ACCESS_PREFIX):
        if _use_db and _db_sessions is not None:
            return await _db_sessions.verify_bearer(raw)
        return None
    if _use_db:
        return await _db_tokens.verify(raw)
    state = _get_state()
    return state.tokens.verify(raw)


def _reject_grace_secret(actor: TokenRecord) -> None:
    """Bar a pre-rotation grace secret from control-plane operations.

    Mirror of ``require_role``'s grace check for the endpoints that
    resolve the actor manually (token self-service, rotation).
    """
    if actor.via_previous_hash:
        raise HTTPException(
            403,
            "the pre-rotation (grace-window) secret cannot perform this "
            "operation; use the current secret or an admin token",
        )


# How often (seconds) an open build-log SSE stream re-verifies its token.  The
# stream authenticates once at request start and can then tail for the whole
# life of a build; without re-verification a token that is later revoked,
# expired, or rotated keeps reading the log until the client disconnects.  Re-
# checking on this cadence bounds that exposure without hitting the token store
# on every poll, and — because it consults the shared token store — it works
# across workers.  Tunable via ``CVCPKG_SSE_REAUTH_INTERVAL``.
_SSE_REAUTH_INTERVAL_SECONDS = float(os.environ.get("CVCPKG_SSE_REAUTH_INTERVAL", "30"))

# How often (seconds) that stream polls the job log for new data / a terminal
# state.  Named so the re-auth cadence and tests can reason about the loop
# period rather than a bare literal.
_SSE_LOG_POLL_INTERVAL_SECONDS = 2.0


def _sse_reauth_rejection(actor: TokenRecord | None) -> str | None:
    """Reason an open build-log stream must end, or ``None`` to keep it.

    Mirrors the connect-time auth in :func:`stream_build_log` so a credential
    that is later revoked, expired, rotated (its secret now only a grace
    secret), or demoted below publisher cannot keep tailing the log on an
    already-open Server-Sent-Events stream.  Org-membership changes are checked
    separately (they need the job) via :func:`_assert_build_visible`.
    """
    if actor is None:
        return "token revoked or expired"
    if actor.via_previous_hash:
        return "pre-rotation secret not allowed"
    # No role check: a public job's log is readable by anyone, so a token of
    # any role may tail it.  A private org's job is re-checked separately.
    return None


# ── Webhook delivery engine ────────────────────────────────────

_WEBHOOK_RETRY_DELAYS = [10, 60, 300]  # seconds between retries


def _url_target_allowed(url: str) -> bool:
    """True if *url* is an http(s) URL not pointing at an obviously-internal
    target. Blocks SSRF to IP-literal loopback / private / link-local / reserved
    hosts, plus ``localhost`` and the cloud-metadata hostname. DNS names are
    allowed (resolving them at check time is environment-fragile and webhook
    config is admin-only — attacker-controlled-domain->internal-IP is a
    documented residual). Network-free so behaviour is deterministic."""
    import ipaddress
    from urllib.parse import urlparse

    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    host = p.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost") or host == "metadata.google.internal":
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True  # other DNS name — allowed
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


async def _deliver_webhook(
    webhook_id: int,
    url: str,
    secret: str,
    event: str,
    payload: str,
) -> bool:
    """Attempt to deliver a webhook payload.  Returns True on success."""
    import hashlib as _h
    import hmac as _hm
    import uuid

    import httpx

    if not _url_target_allowed(url):
        logger.warning(
            "webhook %d delivery to %s blocked (non-public / non-http target)",
            webhook_id,
            url,
        )
        await _db_webhooks.record_failure(webhook_id)
        return False
    sig = _hm.new(secret.encode(), payload.encode(), _h.sha256).hexdigest()
    delivery_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-CvcPkg-Event": event,
        "X-CvcPkg-Signature": f"sha256={sig}",
        "X-CvcPkg-Delivery": delivery_id,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, content=payload, headers=headers)
        if resp.status_code < 400:
            await _db_webhooks.record_delivery(webhook_id)
            return True
        logger.warning(
            "webhook %d delivery to %s returned %d",
            webhook_id,
            url,
            resp.status_code,
        )
    except Exception as exc:
        logger.warning("webhook %d delivery to %s failed: %s", webhook_id, url, exc)
    await _db_webhooks.record_failure(webhook_id)
    return False


async def _deliver_with_retries(
    webhook_id: int,
    url: str,
    secret: str,
    event: str,
    payload: str,
) -> None:
    """Deliver a webhook with retries (exponential backoff)."""
    if await _deliver_webhook(webhook_id, url, secret, event, payload):
        return
    for delay in _WEBHOOK_RETRY_DELAYS:
        await asyncio.sleep(delay)
        # Re-check that the webhook is still active
        info = await _db_webhooks.get(webhook_id)
        if info is None or not info.active:
            return
        if await _deliver_webhook(webhook_id, url, secret, event, payload):
            return


async def emit_webhook_event(
    event: str,
    data: dict,
    *,
    org_slug: str = "",
) -> None:
    """Fire a webhook event to all matching active webhooks.

    Deliveries run as background tasks so the caller is not blocked.
    """
    if not _use_db or _db_webhooks is None:
        return
    try:
        hooks = await _db_webhooks.list_active_for_event(event, org_slug=org_slug)
    except Exception:
        logger.exception("failed to list webhooks for event %s", event)
        return
    if not hooks:
        return

    payload = json.dumps(
        {
            "event": event,
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "data": data,
        }
    )

    for hook in hooks:
        secret = await _db_webhooks.get_secret(hook.id)
        asyncio.create_task(
            _deliver_with_retries(
                hook.id,
                hook.url,
                secret or "",
                event,
                payload,
            )
        )


#: The bundle fields a package lifecycle webhook names for each variant.
_WEBHOOK_VARIANT_KEYS = ("platform", "arch", "build_type", "link")


async def emit_package_events(
    event: str,
    bundles: list[dict],
    *,
    actor: str,
    reason: str = "",
) -> None:
    """Fire *event* once per package version and org among *bundles*.

    *bundles* are the dicts the store's removal paths return (``name``,
    ``version``, ``platform``, ``arch``, ``build_type``, ``link``,
    ``org_slug``), one per bundle that changed.  Each event lists its
    ``variants``.  It is scoped like ``package.published``: an org's events go
    only to that org's webhooks and public ones only to global webhooks, so a
    private org's yank never reaches anyone else's endpoint.

    Call it after the change committed.  It never raises: a webhook problem
    must not fail the yank, delete or GC that triggered it.
    """
    if not bundles or not _use_db or _db_webhooks is None:
        return
    try:
        groups: dict[tuple[str, str, str], list[dict]] = {}
        for b in bundles:
            key = (b["name"], b["version"], b.get("org_slug") or "")
            groups.setdefault(key, []).append(b)
        # A GC can remove thousands of bundles: look up subscribers once per
        # org, not once per package, and skip orgs nobody listens to.
        listening = {
            org
            for org in {org for _, _, org in groups}
            if await _db_webhooks.list_active_for_event(event, org_slug=org)
        }
        for (name, version, org), group in groups.items():
            if org not in listening:
                continue
            data = {
                "name": name,
                "version": version,
                "org": org,
                "variants": [{k: b.get(k, "") for k in _WEBHOOK_VARIANT_KEYS} for b in group],
                "count": len(group),
                "actor": actor,
            }
            if reason:
                data["reason"] = reason
            await emit_webhook_event(event, data, org_slug=org)
    except Exception:
        logger.exception("failed to emit %s webhooks", event)


# ── Connected WebSocket builders ───────────────────────────────

# Maps builder_id -> WebSocket for all connected builders.
_ws_builders: dict[int, WebSocket] = {}


def _ws_system_stats(raw) -> BuilderSystemStats | None:
    """A heartbeat frame's ``system`` figures, or None when absent or malformed.

    The REST heartbeat validates them through its request model; the socket
    reads raw JSON, and a bad figure must cost the figures, not the beat.
    """
    if not isinstance(raw, dict):
        return None
    try:
        return BuilderSystemStats.model_validate(raw)
    except ValueError:
        return None


def _ws_forget(builder_id: int, ws: WebSocket) -> None:
    """Drop *ws* from the registry -- only if it is still the registered one.

    A builder that reconnects registers its new socket while the server may
    not yet have noticed the old one is dead (a half-open connection is only
    found by the ping timeout; behind a proxy the backend leg can outlive the
    client leg).  Popping by builder id alone, when the old one is finally torn
    down, would unregister the LIVE socket: no job.dispatch or builder.update
    reaches that builder again, and it never notices, because its own socket
    is fine.
    """
    if _ws_builders.get(builder_id) is ws:
        _ws_builders.pop(builder_id, None)


# How often (seconds) an open builder WebSocket re-verifies its token.  A
# builder socket authenticates once at connect and then lives for hours; without
# re-verification a token that is later revoked, expired, or rotated keeps full
# job-plane access until the builder happens to disconnect.  Re-checking on this
# cadence bounds that exposure without hitting the token store on every frame.
_WS_REAUTH_INTERVAL_SECONDS = float(os.environ.get("CVCPKG_WS_REAUTH_INTERVAL", "30"))

# A tailed build log is read this often (seconds) while it is quiet, and sent in
# frames of at most this many bytes.
_LIVE_LOG_POLL_SECONDS = float(os.environ.get("CVCPKG_LIVE_LOG_POLL_INTERVAL", "1"))
_LIVE_LOG_CHUNK = 256 * 1024
_TERMINAL_JOB_STATUSES = frozenset({"succeeded", "failed", "cancelled", "timed_out"})

# How often (seconds) the live hub polls for changes nobody told it about while
# a page watches /v1/live/ws: another worker's publish, the reaper, a CLI GC.
_LIVE_POLL_INTERVAL = float(os.environ.get("CVCPKG_LIVE_POLL_INTERVAL", "2"))


def _ws_reauth_rejection(actor: TokenRecord | None) -> tuple[int, str] | None:
    """Decide whether a re-verified builder-socket token may keep its socket.

    Returns ``(close_code, reason)`` when the live socket must be torn down, or
    ``None`` when the token is still a valid builder credential.  Mirrors the
    connect-time checks in :func:`builder_ws` so a credential that is later
    revoked, expired, rotated (its secret now only a grace secret), or demoted
    below publisher cannot outlive its validity on an already-open socket.
    """
    if actor is None:
        return (4001, "token revoked or expired")
    if actor.via_previous_hash:
        return (4003, "pre-rotation secret not allowed")
    if actor.role not in (TokenRole.publisher, TokenRole.admin):
        return (4003, "insufficient role")
    return None


def _log_refused_job_report(exc: BuildJobNotActiveError, via: str) -> None:
    """Leave a trace of a complete/fail report the store refused.

    A refused report changes nothing, so it writes no audit entry and sends no
    webhook -- and the builder ignores the response code.  Without this line a
    conflicting report (the second copy of a duplicated job failing after the
    first succeeded, a success arriving after a timeout or force-cancel) would
    leave no evidence anywhere.
    """
    if exc.is_repeat:
        logger.info("build job %d: repeated %s report ignored (%s)", exc.job_id, exc.attempted, via)
    else:
        logger.warning(
            "build job %d: %s report refused (%s): %s", exc.job_id, exc.attempted, via, exc
        )


# Builder -> server frames that change a job, and the HTTP endpoint that does
# the same thing.  They are refused over the WebSocket.
#
# Every builder release (2.2.x, 2.3.x) and the current agent claim, log,
# complete and fail over HTTP; none sends these frames.  Their WebSocket
# handlers were a second, unused copy of the job plane that had drifted from
# the first: they checked only that the token owned the *builder*, never that
# it could see the *job*, wrote no audit entry, and so let any publisher with a
# builder claim, write the log of, and fail a private org's job
# (cascade-cancelling its dependents).  Keeping one path for job-state changes
# keeps one place for org visibility, holder checks, the status guard, auditing
# and webhooks, so a future rule cannot be added to one path and missed on the
# other.  The socket stays what the builders use it for: dispatch/cancel/update
# pushes in, heartbeats out.
_WS_HTTP_ONLY_JOB_FRAMES: dict[str, str] = {
    "job.claim": "POST /v1/builds/{job_id}/claim",
    "job.log": "PATCH /v1/builds/{job_id}/log",
    "job.complete": "POST /v1/builds/{job_id}/complete",
    "job.fail": "POST /v1/builds/{job_id}/fail",
}


def _ws_job_frame_refusal(msg_type: str, job_id) -> dict:
    """The answer to a job-state frame sent over the builder WebSocket.

    An ``error`` frame, never a ``*_ack``: a client that does not check an
    ack's status could read any ack as success and build the job.  Carries
    the refused type and job id so a client can correlate it, and names the
    HTTP endpoint to use instead.
    """
    return {
        "type": "error",
        "code": "http_only",
        "rejected": msg_type,
        "job_id": job_id,
        "message": (
            f"{msg_type} over WebSocket is not supported; use "
            f"{_WS_HTTP_ONLY_JOB_FRAMES[msg_type]}"
        ),
    }


async def _ws_send(builder_id: int, msg: dict) -> bool:
    """Send a JSON message to a connected builder.  Returns True on success."""
    ws = _ws_builders.get(builder_id)
    if ws is None:
        return False
    try:
        await ws.send_json(msg)
        return True
    except Exception:
        _ws_forget(builder_id, ws)
        return False


# At most this many of a heartbeat's job_ids are looked at (a builder runs a
# handful of jobs at once).
_HEARTBEAT_JOB_IDS_MAX = 1024


async def _stale_jobs(builder_id: int, job_ids) -> list[dict] | None:
    """Which of *job_ids*, the jobs a builder says it is building, to stop.

    Every one this server does not have dispatched or running on that
    builder: failed by the offline reaper while its heartbeats lapsed (which
    tells the builder nothing it is sure to hear), timed out, cancelled, or
    moved to another builder.  Its result would be refused, and the build
    holds one of the builder's slots meanwhile.  Each comes with its status
    when it was this builder's job; another builder's job, or one this
    server does not know, gets None, so a builder learns nothing about jobs
    it was never given.

    None when the heartbeat named no jobs (older builders), and when the
    lookup fails: the answer then has no ``stale_jobs`` at all, which a
    builder takes as "ask about each job" rather than "all is well", and the
    beat itself (already recorded) still succeeds.
    """
    if not isinstance(job_ids, list) or _db_build_jobs is None:
        return None
    ids = sorted(
        {
            j
            for j in job_ids[:_HEARTBEAT_JOB_IDS_MAX]
            if isinstance(j, int) and not isinstance(j, bool)
        }
    )
    if not ids:
        return []
    try:
        active = {j.id for j in await _db_build_jobs.list_active_by_builder(builder_id)}
        stale: list[dict] = []
        for job_id in ids:
            if job_id in active:
                continue
            info = await _db_build_jobs.get(job_id)
            status = None
            if info is not None and info.builder_id == builder_id:
                status = str(getattr(info.status, "value", info.status))
            stale.append({"id": job_id, "status": status})
    except Exception:  # noqa: BLE001 - never fail the heartbeat over it
        logger.exception("builder %d: stale-job lookup failed", builder_id)
        return None
    return stale


async def _ws_broadcast(msg: dict) -> None:
    """Send a JSON message to all connected builders."""
    dead: list[tuple[int, WebSocket]] = []
    for bid, ws in list(_ws_builders.items()):
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append((bid, ws))
    for bid, ws in dead:
        _ws_forget(bid, ws)


# ── Build scheduler background task ────────────────────────────

_SCHEDULER_INTERVAL = int(os.environ.get("CVCPKG_SCHEDULER_INTERVAL", "5"))
_DEFAULT_BUILD_TIMEOUT = int(os.environ.get("CVCPKG_BUILD_TIMEOUT", "7200"))
# How long a pending job may wait with no registered builder able to serve
# its platform/arch before it is reaped as "unschedulable".  Gives an
# ephemeral / just-restarted builder time to register after submission.
_UNSCHEDULABLE_TTL = int(os.environ.get("CVCPKG_UNSCHEDULABLE_TTL", "1800"))
# Builders are reaped as offline after this long without a heartbeat.
_BUILDER_STALE_SECONDS = 180
# No builder is reaped until the scheduler has run this long.  A restart (every
# deploy) leaves each builder's last recorded heartbeat as old as the server's
# downtime, and a builder needs up to its heartbeat interval (60 s) plus its
# socket-reconnect backoff to beat again.  Reaping on the first ticks failed
# whatever such builders were running as "went offline" and cancelled those
# jobs' downstream (windows populate 2026-10-19: llvm, lz4, mpfr, libxslt on
# cmps-a91453, each a few seconds after a restart).  A builder that is really
# gone is still reaped once the grace has passed.
_REAPER_STARTUP_GRACE = int(
    os.environ.get("CVCPKG_REAPER_STARTUP_GRACE", str(_BUILDER_STALE_SECONDS))
)

# Heartbeat interval for the build-log SSE stream.  Must stay well below both
# any fronting proxy's idle timeout and the client's stream read timeout
# (_FOLLOW_READ_TIMEOUT in cli/_builds.py).
_SSE_KEEPALIVE_SECONDS = int(os.environ.get("CVCPKG_SSE_KEEPALIVE", "15"))


async def _build_log_events(job_id: int, logs_dir, raw: str, assert_visible):
    """Yield SSE frames for a build job's log until the job is terminal.

    Module-level (rather than a closure inside the endpoint) so the
    heartbeat, re-auth and terminal behaviour can be driven directly in
    tests without opening a real stream — a client tailing a live stream
    cannot be unwound from a test without wedging it.  ``assert_visible``
    is the app's org-visibility check (``_assert_build_visible``); it is
    injected because it lives at ``create_app`` scope, but it captures no
    request state — only module globals — which is what makes calling it
    from here, after the request handler has returned, safe.
    """
    offset = 0
    last_send = time.monotonic()
    last_reauth = time.monotonic()
    while True:
        info = await _db_build_jobs.get(job_id)
        if info is None:
            yield "event: error\ndata: job not found\n\n"
            return

        # Re-verify the token on a cadence.  The one-shot auth at request
        # start is not enough for a tail that can run for the whole life of a
        # build: a credential that is later revoked, expired, rotated
        # (grace=0), demoted, or dropped from the job's private org must lose
        # the stream here instead of reading the log until the client happens
        # to disconnect.  Time-gated so a chatty log does not hit the token
        # store on every poll.
        now = time.monotonic()
        if now - last_reauth >= _SSE_REAUTH_INTERVAL_SECONDS:
            # An anonymous stream has no token to re-check, only visibility (an
            # org can turn private while its job's log is being tailed).
            fresh = None
            if raw is not None:
                fresh = await _authenticate_token(raw)
                reason = _sse_reauth_rejection(fresh)
                if reason is not None:
                    yield f"event: error\ndata: {reason}\n\n"
                    return
            try:
                await assert_visible(fresh, info)
            except HTTPException:
                # Membership was revoked mid-stream; mask like the
                # connect-time check rather than confirm the job exists.
                yield "event: error\ndata: build job not found\n\n"
                return
            last_reauth = now

        path = await _db_build_jobs.get_log_path(job_id, logs_dir=logs_dir)
        if path is not None:
            size = path.stat().st_size
            if size > offset:
                with open(path) as f:
                    f.seek(offset)
                    chunk = f.read()
                offset = size
                # Escape newlines for SSE
                for line in chunk.splitlines():
                    yield f"data: {line}\n\n"
                last_send = time.monotonic()

        # Check terminal states
        if info.status in (
            "succeeded",
            "failed",
            "cancelled",
            "timed_out",
        ):
            yield f"event: done\ndata: {info.status}\n\n"
            return

        # Heartbeat: a build can compile for minutes without emitting a
        # line.  Without traffic an intermediary proxy drops the idle
        # connection, and a client tailing it then blocks on a half-open
        # socket.  SSE comment lines are inert to readers.
        if time.monotonic() - last_send >= _SSE_KEEPALIVE_SECONDS:
            yield ": keepalive\n\n"
            last_send = time.monotonic()

        await asyncio.sleep(_SSE_LOG_POLL_INTERVAL_SECONDS)


# Log retention: 0 means disabled (no automatic GC)
_LOG_RETENTION_DAYS = int(os.environ.get("CVCPKG_LOG_RETENTION_DAYS", "0"))
# How often the log retention GC runs (seconds, default 1 hour)
_LOG_GC_INTERVAL = int(os.environ.get("CVCPKG_LOG_GC_INTERVAL", "3600"))

# Yank retention: a yanked package's row AND archive are permanently purged once
# it has been yanked this many days.  0 disables (rows with yanked_at IS NULL
# are exempt regardless).  Default 0 -- this is the first GC that destroys
# ARTIFACTS rather than logs, and cvcpkg's other retention GCs also ship
# disabled; 365 is the documented, recommended value, to be made the default in
# a later release once the audit trail has been observed on a real deployment.
_YANK_RETENTION_DAYS = int(os.environ.get("CVCPKG_YANK_RETENTION_DAYS") or "0")
# How often the yank retention GC runs (seconds, default 6 hours)
_YANK_GC_INTERVAL = int(os.environ.get("CVCPKG_YANK_GC_INTERVAL") or "21600")
# How often expired auth sessions + CLI-login rows are reaped (default 1 hour).
# ``or "3600"`` (not a get() default) because the docker-compose ``${VAR:-}``
# passthrough injects this key as an EMPTY string when the operator has not set
# it — and int("") raises, which would crash the server on import.
_AUTH_GC_INTERVAL = int(os.environ.get("CVCPKG_AUTH_GC_INTERVAL") or "3600")
# Longest a cached /v1/catalog body is served (seconds; 0 disables the cache).
# Writes made through this process invalidate it at once, so this only bounds
# how long a write by another process (a second --workers process, SQL run by
# hand) can go unseen.  See cvcpkg.server.catalog_cache.
_CATALOG_CACHE_TTL = float(os.environ.get("CVCPKG_CATALOG_CACHE_TTL") or "60")


def _satisfies_capabilities(builder, job) -> bool:
    """True when *builder* advertises every capability *job* requires.

    A job's ``required_capabilities`` (from the recipe's top-level
    ``requires_capabilities``, e.g. ``["cuda"]``) must ALL be advertised as
    truthy flags in the builder's ``capabilities`` dict
    (``{"cuda": true, ...}``).  A job with no requirements matches every
    builder — a capability only *adds* eligibility, it never reserves the
    builder for capability jobs.
    """
    required = getattr(job, "required_capabilities", None) or []
    if not required:
        return True
    caps = getattr(builder, "capabilities", None) or {}
    return all(bool(caps.get(c)) for c in required)


def _satisfies_disk(builder, job) -> bool:
    """True when *builder* has enough free scratch disk for *job*.

    The quantitative sibling of :func:`_satisfies_capabilities`: a job's
    ``min_disk_gb`` (from the recipe's ``build.min_disk_gb``) must be covered
    by the builder's ``free_disk_gb``, re-measured on its work volume at every
    heartbeat.  A job with no requirement matches every builder.

    A builder whose ``free_disk_gb`` is ``None`` matches too.  ``None`` means
    "this builder never told us" — every agent that predates disk-aware
    scheduling, plus any host where the probe failed — and reading that as
    "0 GiB free" would make those builders ineligible for every disk-bearing
    job, stranding the job on an all-legacy fleet instead of merely failing to
    optimise.  Unknown fails OPEN; the recipe's own ``df`` preflight is what
    catches the case this filter could not.

    The figure can be up to one heartbeat interval (~60s) stale, and it does
    not account for space the builder's own in-flight jobs are about to
    consume.  That is accepted: this filter exists to stop the *gross*
    mispairing (35 GiB job onto a 26 GiB builder), not to be an allocator.
    """
    need = getattr(job, "min_disk_gb", None)
    if not need:
        return True
    have = getattr(builder, "free_disk_gb", None)
    if have is None:
        return True
    return have >= need


def _debit_disk(builder, job) -> None:
    """Charge *job*'s ``min_disk_gb`` against *builder*'s advertised free space.

    In-memory only, for the remainder of one scheduler tick — the builder's
    next heartbeat reports the truth.  But that heartbeat is up to a minute
    away and one tick can dispatch several jobs to the same builder: without
    this, two 35 GiB jobs both pass against the same 40 GiB figure and the
    second still lands on a volume that cannot hold it.  The in-memory twin of
    ``chosen.current_jobs += 1`` right above the call site.

    Pessimistic on purpose: it never credits back the space a finishing job
    releases, which can only cost a scheduling round, never a failed build.  A
    builder advertising nothing stays at ``None`` (unknown), not 0.
    """
    need = getattr(job, "min_disk_gb", None)
    if not need:
        return
    have = getattr(builder, "free_disk_gb", None)
    if have is None:
        return
    builder.free_disk_gb = max(0, have - need)


def _choose_builder(job, available):
    """Pick a builder for *job*, or ``None``.

    Enforces **namespace isolation** (a job runs only on a builder that serves
    the job's org namespace), matches platform/arch or a cross-platform
    capability, requires every capability in the job's
    ``required_capabilities`` (e.g. ``cuda``) to be advertised by the builder,
    requires the builder to have the job's ``min_disk_gb`` free on its work
    volume, respects per-builder capacity, and prefers affinity builders as a
    soft preference.

    Multi-tenant fleet: a builder advertises a *set* of served namespaces
    (``served_namespaces``, always including its home ``org_slug``), so one
    machine can serve the public namespace and one or more orgs at once. A job
    matches any builder whose served set contains the job's ``org_slug``.
    """
    from cvcpkg.platform import noarch_build_target

    candidates = []
    for b in available:
        if b.current_jobs >= b.max_jobs:
            continue
        served = getattr(b, "served_namespaces", None) or [b.org_slug]
        if job.org_slug not in served:
            # A job only runs on a builder that serves its namespace -- a
            # private org's build never lands on a builder that does not serve
            # that org, and a builder never runs work for a namespace it did
            # not opt into.
            continue
        if not _satisfies_capabilities(b, job):
            # e.g. a cuda job never lands on a CPU-only builder, where it
            # would only fail on the missing GPU toolchain.
            continue
        if not _satisfies_disk(b, job):
            # e.g. a 35 GiB haiku-image job never lands on a builder with
            # 26 GiB free, where it would run for an hour and then ENOSPC.
            # Unlike a capability this is transient: the builder stays a
            # candidate for the same job once its GC sweep frees space.
            continue
        if job.platform == "any":
            # A platform-independent (noarch) job publishes one any/noarch
            # bundle, but it still has to be BUILT on a concrete host that
            # provides its interpreter/toolchain build deps (published for the
            # reference build platform only).  Route it to a builder on that
            # target -- NOT to any host: a non-capable host would fail the build
            # and, with no cross-builder retry, cascade-cancel the noarch DAG.
            _np, _na = noarch_build_target()
            if b.platform == _np and b.arch == _na:
                candidates.append(b)
            continue
        if b.platform == job.platform and b.arch == job.arch:
            candidates.append(b)
            continue
        for cp in b.capabilities.get("cross_platforms", []):
            if isinstance(cp, dict):
                if cp.get("platform") == job.platform and cp.get("arch") == job.arch:
                    candidates.append(b)
                    break
            elif cp == job.platform:  # legacy platform-only cross target
                candidates.append(b)
                break
    if not candidates:
        return None
    affinity = [b for b in candidates if b.prefer_affinity]
    return affinity[0] if affinity else candidates[0]


async def _build_scheduler_loop() -> None:
    """Continuously match ready jobs to available builders."""
    import asyncio

    started = time.monotonic()
    while True:
        await asyncio.sleep(_SCHEDULER_INTERVAL)
        if not _use_db or _db_build_jobs is None or _db_builders is None:
            continue
        try:
            # 1. Reap stale builders (missed heartbeats), then fail any
            #    jobs that were still assigned to them — otherwise the
            #    jobs stay in "running" forever and the scheduler slot
            #    on any other builder that inherited the DAG is blocked
            #    until the (long) build timeout kicks in.  Not straight
            #    after startup: see _REAPER_STARTUP_GRACE.
            reaped_builders = []
            if time.monotonic() - started >= _REAPER_STARTUP_GRACE:
                reaped_builders = await _db_builders.reap_stale(
                    max_age_seconds=_BUILDER_STALE_SECONDS
                )
            if reaped_builders:
                _live_poke("builders")
            for builder in reaped_builders:
                orphaned = await _db_build_jobs.list_active_by_builder(builder.id)
                for job in orphaned:
                    err = (
                        f"builder #{builder.id} ({builder.name}) went offline "
                        f"(no heartbeat for >{_BUILDER_STALE_SECONDS}s) while job was {job.status}"
                    )
                    try:
                        failed = await _db_build_jobs.fail(job.id, error_message=err)
                    except BuildJobNotActiveError:
                        # The job finished (or was cancelled) between the
                        # listing and this fail: that outcome stands, and its
                        # dependents are not ours to cancel.
                        continue
                    if failed is None:
                        continue
                    # Tell the builder, in case it is still there to hear it:
                    # one whose loop stalled (memory pressure) can keep its
                    # socket, and reads this when it resumes instead of
                    # building on for a result that would be refused.  One
                    # that missed it learns from its next heartbeat's answer.
                    await _ws_send(
                        builder.id,
                        {
                            "type": "job.cancel",
                            "job_id": job.id,
                            "message": err,
                            "reason": "builder_reaped",
                        },
                    )
                    await _db_build_jobs.cancel_downstream(job.id)
                    await emit_webhook_event(
                        "build.failed",
                        {
                            "job_id": job.id,
                            "recipe_name": job.recipe_name,
                            "platform": job.platform,
                            "arch": job.arch,
                            "error_message": err,
                            "reason": "builder_reaped",
                        },
                        org_slug=job.org_slug,
                    )

            # 2. Reap timed-out jobs
            timed_out = await _db_build_jobs.reap_timed_out(_DEFAULT_BUILD_TIMEOUT)
            for job in timed_out:
                await _db_build_jobs.cancel_downstream(job.id)
                # Notify builder via WebSocket
                if job.builder_id is not None:
                    await _ws_send(
                        job.builder_id,
                        {
                            "type": "job.timeout",
                            "job_id": job.id,
                            "message": f"exceeded {_DEFAULT_BUILD_TIMEOUT}s limit",
                        },
                    )
                await emit_webhook_event(
                    "build.timed_out",
                    {
                        "job_id": job.id,
                        "recipe_name": job.recipe_name,
                        "platform": job.platform,
                        "arch": job.arch,
                    },
                    org_slug=job.org_slug,
                )

            # 2b. Reap jobs that no registered builder can ever serve.
            #     A job whose platform/arch is covered by no registered
            #     builder (online or offline, including cross-build
            #     targets) would sit "pending" forever, so after a grace
            #     period we mark it "unschedulable" and cancel its
            #     dependents.  This is derived purely from builders
            #     registered with this server — the server has no other
            #     notion of what can be built.
            all_builders = await _db_builders.list_builders()
            schedulable_targets: set[tuple[str, str]] = set()
            schedulable_platforms: set[str] = set()
            # Per-builder (targets, platforms, capabilities) so a job's
            # required_capabilities are checked against the SAME builder that
            # covers its target (a cuda job is unschedulable when the only
            # cuda builder serves a different platform).
            builder_offers: list[tuple[set[tuple[str, str]], set[str], set[str]]] = []
            for b in all_builders:
                b_targets: set[tuple[str, str]] = {(b.platform, b.arch)}
                b_platforms: set[str] = set()
                for cp in b.capabilities.get("cross_platforms", []) or []:
                    if isinstance(cp, dict):
                        b_targets.add((cp["platform"], cp["arch"]))
                    elif isinstance(cp, str):
                        b_platforms.add(cp)
                b_caps = {
                    name
                    for name, val in b.capabilities.items()
                    if name != "cross_platforms" and val
                }
                schedulable_targets |= b_targets
                schedulable_platforms |= b_platforms
                builder_offers.append((b_targets, b_platforms, b_caps))
            unschedulable = await _db_build_jobs.reap_unschedulable(
                schedulable_targets,
                schedulable_platforms,
                min_age_seconds=_UNSCHEDULABLE_TTL,
                builder_offers=builder_offers,
            )
            for job in unschedulable:
                await _db_build_jobs.cancel_downstream(job.id)
                await emit_webhook_event(
                    "build.unschedulable",
                    {
                        "job_id": job.id,
                        "recipe_name": job.recipe_name,
                        "platform": job.platform,
                        "arch": job.arch,
                        "error_message": job.error_message
                        or f"no registered builder for {job.platform}/{job.arch}",
                        "reason": "no_registered_builder",
                    },
                    org_slug=job.org_slug,
                )

            # 3. Find ready jobs and match to builders
            ready_jobs = await _db_build_jobs.find_ready_jobs()
            if not ready_jobs:
                continue

            online_builders = await _db_builders.list_builders(status="online")
            # Include "busy" builders that still have capacity
            busy_builders = await _db_builders.list_builders(status="busy")
            available = []
            for b in online_builders + busy_builders:
                if b.current_jobs < b.max_jobs:
                    available.append(b)

            for job in ready_jobs:
                chosen = _choose_builder(job, available)
                if chosen is None:
                    continue

                dispatched = await _db_build_jobs.dispatch(job.id, chosen.id)
                if dispatched is None:
                    # The job left "pending" after find_ready_jobs listed it
                    # (cancelled, paused, claimed by an anonymous drainer).
                    # Nothing was dispatched: do not push job.dispatch -- the
                    # builder would build a job nobody wants -- and do not
                    # count it against the builder's slots.
                    continue
                # Notify builder via WebSocket if connected
                await _ws_send(
                    chosen.id,
                    {
                        "type": "job.dispatch",
                        "job": json.loads(dispatched.model_dump_json()),
                    },
                )
                # Update builder's current_jobs count
                await _db_builders.heartbeat(
                    chosen.id,
                    status="busy" if chosen.current_jobs + 1 >= chosen.max_jobs else "online",
                    current_jobs=chosen.current_jobs + 1,
                )
                _live_poke("builders")
                chosen.current_jobs += 1  # update in-memory for this loop iteration
                _debit_disk(chosen, job)

        except Exception:
            logger.exception("build scheduler loop error")


async def _auth_gc_loop() -> None:
    """Periodically reap expired browser/CLI sessions and CLI-login rows.

    The auth tables (sessions, cli_pairings, cli_auth_codes, cli_login_txns,
    code_attempts) only ever flip status in place otherwise, so without this
    sweep they grow without bound on a busy server.
    """
    import asyncio

    while True:
        await asyncio.sleep(_AUTH_GC_INTERVAL)
        if not _use_db or _db_sessions is None or _db_cli_auth is None:
            continue
        try:
            purged_sessions = await _db_sessions.expire_stale()
            purged_cli = await _db_cli_auth.reap_expired()
            if purged_sessions or purged_cli:
                logger.info(
                    "auth GC: purged %d sessions, %d cli-auth rows",
                    purged_sessions,
                    purged_cli,
                )
        except Exception:
            logger.exception("auth GC error")


async def _log_retention_gc_loop() -> None:
    """Periodically delete logs older than the retention policy."""
    import asyncio

    while True:
        await asyncio.sleep(_LOG_GC_INTERVAL)
        if _LOG_RETENTION_DAYS <= 0:
            continue
        if not _use_db or _db_build_jobs is None or _state is None:
            continue
        try:
            purged = await _db_build_jobs.purge_old_logs(
                older_than_days=_LOG_RETENTION_DAYS,
                logs_dir=_state.logs_dir(),
            )
            if purged:
                logger.info("log retention GC: purged %d old logs", purged)
        except Exception:
            logger.exception("log retention GC error")


async def _yank_retention_gc_loop() -> None:
    """Permanently purge packages yanked longer than the retention window.

    Unlike the log GC this destroys ARTIFACTS: the DB row and the archive
    bytes.  It is registered only when _YANK_RETENTION_DAYS > 0 and only off the
    non-mirror scheduler block -- a mirror must never purge, since it may hold
    the only surviving copy of a bundle an upstream retired (see the registration
    guard).  Sleep-first so a restart storm cannot trigger a purge, and each
    batch is written through _audit_txn so a deletion can never land unlogged.
    """
    import asyncio

    while True:
        await asyncio.sleep(_YANK_GC_INTERVAL)
        if _YANK_RETENTION_DAYS <= 0:
            continue
        if not _use_db or _db_packages is None or _state is None:
            continue
        try:
            target = f"older_than={_YANK_RETENTION_DAYS}d"
            async with _audit_txn(AuditAction.nuke, "retention-gc", target) as ac:
                purged = await _db_packages.purge_yanked(
                    older_than_days=_YANK_RETENTION_DAYS,
                    storage_uri=_state.storage_uri,
                )
                await _release_org_storage(purged)
                ac.detail = f"purged={len(purged)} {target}"
            await emit_package_events(
                "package.nuked", purged, actor="retention-gc", reason="retention"
            )
            if purged:
                logger.info(
                    "yank retention GC: purged %d bundle(s) yanked over %d days ago",
                    len(purged),
                    _YANK_RETENTION_DAYS,
                )
        except Exception:
            logger.exception("yank retention GC error")


# ── Mirror background tasks ─────────────────────────────────────


async def _mirror_health_loop() -> None:
    """Periodically health-check registered mirrors on the primary."""
    import asyncio

    import httpx

    while True:
        await asyncio.sleep(MIRROR_HEALTH_CHECK_INTERVAL)
        if not _use_db or _db_mirrors is None:
            continue
        try:
            mirrors = await _db_mirrors.list_all()
            for m in mirrors:
                if m.rejected:
                    continue
                try:
                    async with httpx.AsyncClient(timeout=10) as client:
                        resp = await client.get(f"{m.url.rstrip('/')}/healthz")
                    healthy = resp.status_code == 200
                    if healthy:
                        try:
                            data = resp.json()
                            count = data.get("packages_count", 0)
                            await _db_mirrors.update_packages_count(m.url, count)
                        except Exception:
                            pass
                except Exception:
                    healthy = False
                await _db_mirrors.record_health_check(m.url, healthy=healthy)
        except Exception:
            logger.exception("mirror health check loop error")


async def _mirror_sync_archives(state: ServerState, catalog: dict) -> int:
    """Fetch archives the mirror is missing (or that changed upstream).

    For every non-yanked bundle in *catalog*: if the local archive is
    absent, or its size no longer matches the bundle metadata (e.g. the
    row was corrected upstream), download it from ``MIRROR_UPSTREAM``,
    verify the sha256 against the bundle, and move it into place.
    Returns the number of archives fetched; capped per cycle by
    ``MIRROR_MAX_ARCHIVES_PER_SYNC``.
    """
    import httpx

    headers: dict[str, str] = {}
    if MIRROR_TOKEN:
        headers["Authorization"] = f"Bearer {MIRROR_TOKEN}"
    upstream = MIRROR_UPSTREAM.rstrip("/")
    archives_dir = state.archives_dir()

    fetched = 0
    deferred = 0
    async with httpx.AsyncClient(timeout=120, headers=headers, follow_redirects=True) as client:
        for b in catalog.get("bundles", []):
            archive_url = b.get("archive_url", "")
            if not archive_url or b.get("yanked"):
                continue
            fname = Path(archive_url.rsplit("/", 1)[-1]).name
            local = archives_dir / fname
            size = int(b.get("size_bytes", 0) or 0)
            if local.is_file() and (size == 0 or local.stat().st_size == size):
                continue
            if fetched >= MIRROR_MAX_ARCHIVES_PER_SYNC:
                deferred += 1
                continue

            url = archive_url if not archive_url.startswith("/") else upstream + archive_url
            fd, tmp_str = tempfile.mkstemp(dir=archives_dir, suffix=".mirror")
            tmp_path = Path(tmp_str)
            h = hashlib.sha256()
            try:
                async with client.stream("GET", url) as dl:
                    dl.raise_for_status()
                    with os.fdopen(fd, "wb") as f:
                        async for chunk in dl.aiter_bytes(1 << 16):
                            h.update(chunk)
                            f.write(chunk)
            except Exception as exc:
                tmp_path.unlink(missing_ok=True)
                logger.warning("mirror sync: download failed for %s (%s)", fname, exc)
                continue

            want_sha = b.get("sha256", "")
            if want_sha and h.hexdigest() != want_sha:
                tmp_path.unlink(missing_ok=True)
                logger.warning(
                    "mirror sync: sha256 mismatch for %s (upstream row vs served bytes) — skipping",
                    fname,
                )
                continue

            # replace(), not rename(): the refetch path overwrites a stale
            # local file, and Windows rename() refuses existing targets.
            tmp_path.replace(local)
            fetched += 1

    if deferred:
        logger.info(
            "mirror sync: per-cycle archive cap (%d) reached; %d deferred to the next cycle",
            MIRROR_MAX_ARCHIVES_PER_SYNC,
            deferred,
        )
    return fetched


async def _mirror_sync_loop(state_dir: Path) -> None:
    """Periodically sync the catalog (and archives) from the upstream (mirror mode)."""
    import asyncio

    import httpx

    while True:
        try:
            headers: dict[str, str] = {}
            if MIRROR_TOKEN:
                headers["Authorization"] = f"Bearer {MIRROR_TOKEN}"
            upstream = MIRROR_UPSTREAM.rstrip("/")
            # Neutral (none/none) bundles as such: this server expands them
            # itself for its own older clients (see get_catalog).
            headers[NEUTRAL_VARIANTS_HEADER] = "1"
            async with httpx.AsyncClient(timeout=60, headers=headers) as client:
                resp = await client.get(f"{upstream}/v1/catalog")
                resp.raise_for_status()
                catalog = resp.json()

            state = _get_state()
            state.index = catalog
            state.save_index()
            bundle_count = len(catalog.get("bundles", []))
            logger.info(
                "mirror sync: updated catalog from %s (%d bundles)",
                upstream,
                bundle_count,
            )
            if MIRROR_SYNC_ARCHIVES:
                fetched = await _mirror_sync_archives(state, catalog)
                if fetched:
                    logger.info("mirror sync: fetched %d archive(s) from %s", fetched, upstream)
        except Exception:
            logger.exception("mirror sync failed")

        await asyncio.sleep(MIRROR_SYNC_INTERVAL)


# ── Upstream populate loop ──────────────────────────────────────

# Rolling stats surfaced via /healthz when populate is enabled.
_populate_stats: dict = {
    "last_sync": "",
    "last_imported": 0,
    "imported_total": 0,
    "last_error": "",
    "last_evicted": 0,
    "evicted_total": 0,
    # Kept apart from the eviction counters above: evicting to fit a size budget
    # and retiring a bundle because upstream retired it are different events,
    # and folding them together both lost the reconcile number (the budget pass
    # overwrote it later in the same cycle) and made the operator-facing total
    # unreadable.
    "last_reconciled": 0,
    "reconciled_total": 0,
}


class _GZipExceptArchives:
    """GZipMiddleware for every route except the archive downloads.

    Archives are ``.tar.zst``, which gzip cannot shrink.  With the app-wide
    middleware, every download from a client sending Accept-Encoding: gzip
    (httpx does by default; the cvcpkg client's urllib fetch does not) was
    recompressed chunk by chunk on the event loop, and lost its Content-Length.
    For a download burst made of such requests that was ~70% of the single
    worker's CPU (py-spy, 2026-10-18).
    Starlette's ``exclude_content_types`` would do this by media type, but only
    1.7+ has it, so this routes by path, which works on every supported version.
    """

    _SKIP_PREFIXES = ("/v1/download/", "/v1/mirror/download/")

    def __init__(self, app, **gzip_kwargs) -> None:
        self.app = app
        self.gzip = GZipMiddleware(app, **gzip_kwargs)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope.get("path", "").startswith(self._SKIP_PREFIXES):
            await self.app(scope, receive, send)
        else:
            await self.gzip(scope, receive, send)


class _PublicReadCORS:
    """Cross-origin GET and HEAD of the public package reads, from any origin.

    The catalog, the package listings and the archive downloads are what a
    browser client reads: the libcvc web gallery fetches a document's data
    packages from here.  On those paths a GET or HEAD answers
    ``Access-Control-Allow-Origin: *``, and their preflight is answered here.
    So does the OAuth metadata (``/.well-known/...``), which a browser page
    signing in reads before anything else.

    * GET and HEAD only.  Publishing, yanking and deleting (POST and DELETE
      under /v1/packages) keep the allowlist (``CVCPKG_CORS_ORIGINS``).
    * No credentials.  The wildcard rules them out, and the preflight does not
      allow ``Authorization``, so a page elsewhere reads only what an anonymous
      client may: a private org's packages stay hidden.
    * An allowlisted origin is left to CORSMiddleware, as before.
    * The header goes out with or without an Origin header, so a response a
      shared cache stored for a non-browser client is one a browser may read.
    """

    _ALLOW_HEADERS = "Accept, If-None-Match, If-Modified-Since, Range, X-Cvcpkg-Version"
    _EXPOSE_HEADERS = "ETag, Content-Length, Content-Disposition"

    def __init__(self, app, allowlisted=()) -> None:
        self.app = app
        self.allowlisted = frozenset(allowlisted)

    _METADATA = ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration")

    @staticmethod
    def is_public_read(path: str) -> bool:
        return (
            path in ("/v1/catalog", "/v1/packages")
            or path in _PublicReadCORS._METADATA
            or path.startswith(("/v1/packages/", "/v1/download/"))
        )

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not self.is_public_read(scope.get("path", "")):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin is not None and origin in self.allowlisted:
            await self.app(scope, receive, send)
            return
        method = scope["method"]
        wanted = headers.get("access-control-request-method", "").upper()
        if method == "OPTIONS" and origin is not None and wanted in ("GET", "HEAD"):
            preflight = Response(
                status_code=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, HEAD",
                    "Access-Control-Allow-Headers": self._ALLOW_HEADERS,
                    "Access-Control-Max-Age": "86400",
                },
            )
            await preflight(scope, receive, send)
            return
        if method not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return

        async def send_readable(message) -> None:
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                if "access-control-allow-origin" not in out:
                    out["Access-Control-Allow-Origin"] = "*"
                    out["Access-Control-Expose-Headers"] = self._EXPOSE_HEADERS
            await send(message)

        await self.app(scope, receive, send_readable)


def _safe_archive_filename(
    name: str, version: str, platform: str, arch: str, build_type: str, link: str
) -> str:
    """The on-disk archive filename convention shared with /v1/publish."""
    fname = f"{name}-{version}-{platform}-{arch}-{build_type}-{link}.tar.zst"
    return "".join(
        c if c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-+" else "_"
        for c in fname
    )


def _sha_qualified_archive_filename(filename: str, sha256: str) -> str:
    """*filename* with the first 16 hex digits of *sha256* before ``.tar.zst``,
    for a populate import or a publish whose conventional name another row's
    archive has.

    A dot, not a hyphen, so ``_archive_coords_from_name`` still reads the
    coordinates off the five hyphen-separated fields.
    """
    return f"{filename.removesuffix('.tar.zst')}.{sha256[:16]}.tar.zst"


async def _publish_archive_filename(filename: str, sha256: str) -> str | None:
    """The name a publish stores its archive under: *filename*, its
    conventional name, unless another row's archive has it; then the
    sha-qualified name.  None when that is another row's archive too.

    The duplicate check is per coordinate, and another row can have the name:
    one at other coordinates that migration 036 relabelled (it moved rows to
    none/none and kept their ``...-release-shared.tar.zst`` names), or an org's
    twin of a public package, which the insert allows (its key includes the
    org) and which is named alike.  Storing over its file left that row serving
    bytes that fail its sha256: dev's six traitlets/traittypes windows rows,
    2026-10-31.
    """
    if not await _db_packages.archive_is_referenced(filename):
        return filename
    qualified = _sha_qualified_archive_filename(filename, sha256)
    if await _db_packages.archive_is_referenced(qualified):
        return None
    logger.info("publish: %s is another row's archive; storing as %s", filename, qualified)
    return qualified


_ARCHIVE_NAME_VERSION = _re.compile(r"(?P<name>.+?)-(?P<version>\d.*)")


def _archive_coords_from_name(filename: str) -> dict[str, str]:
    """Best-effort name/version/platform/arch read back from an archive filename.

    Only for a file no package row claims.  The four trailing fields
    (platform, arch, build_type, link) come off the right; a name may itself
    contain hyphens (``torch-cp311-cuda``), so the version starts at the first
    ``-<digit>``.  Anything that does not fit is recorded as the bare stem.
    """
    stem = filename.removesuffix(".tar.zst")
    parts = stem.rsplit("-", 4)
    if len(parts) == 5:
        m = _ARCHIVE_NAME_VERSION.fullmatch(parts[0])
        if m:
            return {
                "name": m["name"],
                "version": m["version"],
                "platform": parts[1],
                "arch": parts[2],
            }
    return {"name": stem, "version": "", "platform": "", "arch": ""}


async def _populate_sync_once() -> int:
    """Import packages missing locally from ``POPULATE_UPSTREAM``.

    Fetches the upstream ``/v1/catalog`` (which carries ``required_deps``
    per bundle, unlike the paged package listing), diffs against the
    local package set (including yanked variants, so a locally yanked
    package is never silently resurrected), downloads missing archives
    with sha256 verification, and registers them through the same
    storage + DB path a publish uses.  Returns the number imported.
    """
    import httpx

    state = _get_state()
    upstream = POPULATE_UPSTREAM.rstrip("/")
    mirror_policy = _load_mirror_policy()
    # Neutral (none/none) bundles once each, not one copy per concrete variant.
    headers: dict[str, str] = {NEUTRAL_VARIANTS_HEADER: "1"}
    if POPULATE_UPSTREAM_TOKEN:
        headers["Authorization"] = f"Bearer {POPULATE_UPSTREAM_TOKEN}"

    async with httpx.AsyncClient(timeout=120, headers=headers, follow_redirects=True) as client:
        # include_yanked: an upstream yank must arrive as a yank, not as an
        # unexplained disappearance -- those mean different things and only
        # the former is a verdict worth recording.
        resp = await client.get(f"{upstream}/v1/catalog", params={"include_yanked": "true"})
        resp.raise_for_status()
        upstream_bundles = resp.json().get("bundles", [])

        # Local variant set — include yanked so we don't re-import them.  Keep
        # each variant's sha256 too so we can tell a local build that merely
        # mirrors upstream from one that *shadows* upstream with different bytes.
        local: set[tuple[str, str, str, str, str, str]] = set()
        local_sha: dict[tuple[str, str, str, str, str, str], str] = {}
        offset = 0
        while True:
            pkgs, total = await _db_packages.get_bundles(
                include_yanked=True, limit=1000, offset=offset
            )
            for p in pkgs:
                # Org packages are a separate namespace (the package unique key
                # includes org_slug); they must never shadow a public upstream
                # package in the populate diff, so only public packages count.
                if p.org:
                    continue
                pkey = (p.name, p.version, p.platform, p.arch, p.build_type, p.link)
                local.add(pkey)
                local_sha[pkey] = p.sha256
            offset += len(pkgs)
            if not pkgs or offset >= total:
                break

        # Public coordinates a local build shadows with *different* bytes than
        # upstream serves — flagged for the SPA + admin resolution (nuke).
        divergent_keys: set[tuple[str, str, str, str, str, str]] = set()

        imported = 0
        skipped_capacity = 0
        for b in upstream_bundles:
            key = (
                b.get("name", ""),
                b.get("version", ""),
                b.get("platform", ""),
                b.get("arch", ""),
                b.get("build_type", ""),
                b.get("link", ""),
            )
            if not all(key):
                continue
            if key in local:
                # A local variant already occupies this coordinate.  If upstream
                # serves it (present, not yanked) with a different sha256, the
                # local build diverges from — and shadows — the canonical
                # upstream package.
                if not b.get("org") and not b.get("yanked") and b.get("archive_url"):
                    up_sha = b.get("sha256", "")
                    loc_sha = local_sha.get(key, "")
                    if up_sha and loc_sha and up_sha != loc_sha:
                        divergent_keys.add(key)
                continue
            if b.get("yanked") or not b.get("archive_url"):
                continue  # yanked upstream / placeholder without artifacts
            if b.get("org"):
                continue  # only official/public packages are populated
            size = int(b.get("size_bytes", 0) or 0)
            # Selective-mirroring policy (Phase 12): name allow/deny lists,
            # platform allowlist, and per-package size cap.
            decision = mirror_policy.decide(name=key[0], platform=key[2], size_bytes=size)
            if not decision.mirror:
                logger.debug(
                    "populate: skipping %s==%s (%s/%s): %s",
                    key[0],
                    key[1],
                    key[2],
                    key[3],
                    decision.reason,
                )
                continue
            if imported >= POPULATE_MAX_PER_SYNC:
                skipped_capacity += 1
                continue

            archive_url = b["archive_url"]
            if archive_url.startswith("/"):
                archive_url = upstream + archive_url

            # Stream the archive into the local archives dir.
            fd, tmp_str = tempfile.mkstemp(dir=state.archives_dir(), suffix=".populate")
            tmp_path = Path(tmp_str)
            h = hashlib.sha256()
            got = 0
            try:
                async with client.stream("GET", archive_url) as dl:
                    dl.raise_for_status()
                    with os.fdopen(fd, "wb") as f:
                        async for chunk in dl.aiter_bytes(1 << 16):
                            h.update(chunk)
                            got += len(chunk)
                            f.write(chunk)
            except Exception as exc:
                tmp_path.unlink(missing_ok=True)
                logger.warning("populate: download failed for %s (%s)", archive_url, exc)
                continue

            want_sha = b.get("sha256", "")
            if want_sha and h.hexdigest() != want_sha:
                tmp_path.unlink(missing_ok=True)
                logger.warning(
                    "populate: sha256 mismatch for %s==%s (%s/%s) — skipping",
                    key[0],
                    key[1],
                    key[2],
                    key[3],
                )
                continue

            # Never the file another row stores.  No row has this coordinate, but
            # one at other coordinates can have its name: a relabelled row (dev's
            # migration 036 moved noarch rows to none/none and kept their names),
            # or an org's package, which /v1/publish names as it would a public
            # one.  Replacing that file left 1,443 live rows on dev serving bytes
            # that fail their sha256.  A sha-qualified name, not a refusal: that
            # would leave the coordinate unmirrored for good, over a row the
            # import cannot resolve.
            safe_filename = _safe_archive_filename(*key)
            if await _db_packages.archive_is_referenced(safe_filename):
                taken = safe_filename
                safe_filename = _sha_qualified_archive_filename(taken, h.hexdigest())
                if await _db_packages.archive_is_referenced(safe_filename):
                    tmp_path.unlink(missing_ok=True)
                    logger.warning(
                        "populate: %s==%s (%s/%s): %s and %s are both other rows' "
                        "archives — skipping",
                        key[0],
                        key[1],
                        key[2],
                        key[3],
                        taken,
                        safe_filename,
                    )
                    continue
                logger.info(
                    "populate: %s is another row's archive; importing %s==%s (%s/%s/%s/%s) as %s",
                    taken,
                    *key,
                    safe_filename,
                )
            dest = state.archives_dir() / safe_filename

            try:
                await _db_packages.add_package(
                    name=key[0],
                    version=key[1],
                    platform=key[2],
                    arch=key[3],
                    build_type=key[4],
                    link=key[5],
                    sha256=h.hexdigest(),
                    size_bytes=got,
                    archive_url=f"/v1/download/{safe_filename}",
                    signature=b.get("signature", ""),
                    key_fingerprint=b.get("key_fingerprint", ""),
                    release_tag=b.get("release_tag", ""),
                    recipe_version=b.get("recipe_version", ""),
                    description=b.get("description", ""),
                    homepage=b.get("homepage", ""),
                    pkg_license=b.get("license", ""),
                    maintainer=b.get("maintainer", ""),
                    tags=b.get("tags", "") or "",
                    published_by=f"populate:{upstream}",
                    required_deps=json.dumps(b.get("required_deps") or []),
                    provides=json.dumps(b.get("provides") or []),
                    requires_capabilities=json.dumps(b.get("requires_capabilities") or []),
                    conflicts=json.dumps(b.get("conflicts") or []),
                    # Provenance, so reconciliation may later follow upstream's
                    # yank/nuke decisions for this row -- and only this row.
                    origin_upstream=upstream,
                )
            except ValueError:
                # A concurrent local publish won the race — keep theirs.
                tmp_path.unlink(missing_ok=True)
                continue

            # Only once the row is ours, as /v1/publish does: moving the file in
            # first let a lost race overwrite the winner's archive, and the
            # unlink above then deleted it.
            # Path.replace, not rename: on Windows rename() raises
            # FileExistsError if dest exists (e.g. republish after delete);
            # replace() has POSIX overwrite semantics on every platform.
            tmp_path.replace(dest)

            await _db_audit.record(
                action=AuditAction.publish,
                actor="populate",
                target=f"{key[0]}=={key[1]}",
                detail=(
                    f"platform={key[2]} arch={key[3]} sha256={h.hexdigest()} "
                    f"imported from {upstream}"
                ),
            )
            local.add(key)
            imported += 1

        if skipped_capacity:
            logger.info(
                "populate: per-sync cap (%d) reached; %d more candidate(s) "
                "deferred to the next cycle",
                POPULATE_MAX_PER_SYNC,
                skipped_capacity,
            )

        # ── Flag local public bundles that diverge from upstream ──
        # A local build may shadow an upstream coordinate with different bytes
        # (allowed by default — see _edge_public_publish_warning).  Record which
        # ones so the SPA can warn and an admin can nuke the local bundle to let
        # upstream re-populate.  Clears the flag where it no longer applies.
        divergence_changed = await _db_packages.reconcile_public_divergence(divergent_keys)
        if divergence_changed:
            logger.info(
                "populate: %d local public bundle(s) changed upstream-divergence state "
                "(%d currently diverging from %s)",
                divergence_changed,
                len(divergent_keys),
                upstream,
            )

        # ── Follow upstream's yank/nuke decisions ────────────────
        # Upstream owns the packages it publishes, so a client resolving
        # against this mirror must get the same answer upstream would give.
        # Importing alone left us silently disagreeing: a bundle yanked or
        # nuked upstream carried on being served here forever.
        await _reconcile_with_upstream(client, upstream, upstream_bundles)

        return imported


def _bundle_key(b: dict) -> tuple[str, str, str, str, str, str]:
    return (
        b.get("name", ""),
        b.get("version", ""),
        b.get("platform", ""),
        b.get("arch", ""),
        b.get("build_type", ""),
        b.get("link", ""),
    )


async def _reconcile_with_upstream(client, upstream: str, upstream_bundles: list) -> None:
    """Make bundles imported from *upstream* agree with what upstream serves now.

    Only rows carrying this upstream's provenance are eligible; a locally
    published package is never removed because some upstream lacks it.

    A bundle missing from upstream's catalogue is ambiguous on its own -- it
    could equally be a truncated response -- so upstream's tombstones decide.
    Tombstones are fetched only for the packages that actually went missing,
    not the whole catalogue.
    """
    present: set[tuple[str, str, str, str, str, str]] = set()
    yanked_up: set[tuple[str, str, str, str, str, str]] = set()
    # The bytes upstream lists for each present bundle: a yank here is lifted
    # only if they are the ones held here.
    listed_sha256: dict[tuple[str, str, str, str, str, str], str] = {}
    for b in upstream_bundles:
        key = _bundle_key(b)
        if not all(key) or b.get("org"):
            continue
        # Upstream's verdict travels the chain independently of each hop's
        # local enforcement.  A mirror that dissents serves yanked=false with
        # upstream_yanked=true; reading only ``yanked`` here would let that hop
        # launder the origin's ruling into a clean unyank for everyone below it.
        (yanked_up if (b.get("yanked") or b.get("upstream_yanked")) else present).add(key)
        if key in present:
            listed_sha256[key] = b.get("sha256") or ""

    mirrored = await _db_packages.mirrored_keys(upstream)
    if not mirrored:
        # Nothing to reconcile is normal for a server that mirrors nothing --
        # but it is also what a provenance mismatch looks like, and that one is
        # a silent hole in upstream's authority rather than a quiet success.
        stranded = await _db_packages.stranded_upstreams(upstream)
        if stranded:
            logger.warning(
                "populate: no rows carry provenance for %s, but %d bundle(s) are "
                "stamped with other upstream(s): %s — reconciliation does not "
                "cover them, so upstream yanks and nukes will not propagate",
                upstream,
                sum(stranded.values()),
                ", ".join(f"{k} ({v})" for k, v in sorted(stranded.items())),
            )
        return
    missing = {k for k in mirrored if k not in present and k not in yanked_up}

    tombstoned: set[tuple[str, str, str, str, str, str]] = set()
    for pkg_name in sorted({k[0] for k in missing}):
        try:
            resp = await client.get(f"{upstream}/v1/packages/{pkg_name}/tombstones")
            if resp.status_code >= 400:
                continue
            payload = resp.json()
            entries = payload.get("tombstones", payload if isinstance(payload, list) else [])
        except Exception as exc:  # noqa: BLE001 — advisory; never block a sync
            logger.warning("populate: tombstone lookup failed for %s: %s", pkg_name, exc)
            continue
        for t in entries or []:
            tombstoned.add(_bundle_key(t))

    counts = await _db_packages.reconcile_from_upstream(
        upstream,
        upstream_yanked=yanked_up,
        upstream_present=present,
        upstream_tombstoned=tombstoned,
        upstream_sha256=listed_sha256,
    )
    # Guard on exactly what is printed.  ``overridden`` re-counts a standing
    # dissent on every single sync, so including it here logged a line whose
    # three numbers were all zero, forever, once any override existed.
    if counts["yanked"] or counts["tombstoned"] or counts["ambiguous"]:
        logger.info(
            "populate: reconciled with %s — yanked %d, tombstoned %d, " "yanked-but-unexplained %d",
            upstream,
            counts["yanked"],
            counts["tombstoned"],
            counts["ambiguous"],
        )
        _retired = counts["yanked"] + counts["tombstoned"]
        _populate_stats["last_reconciled"] = _retired
        _populate_stats["reconciled_total"] += _retired
    if counts["ambiguous"]:
        # Loud on purpose: upstream dropped a bundle without a tombstone, so we
        # yanked rather than tombstoned.  A transient upstream fault looks
        # exactly like this; the first sync that finds the bundle listed again
        # lifts the yank.
        logger.warning(
            "populate: %d bundle(s) vanished from %s with no tombstone; yanked "
            "locally but NOT tombstoned — lifted when upstream lists them again",
            counts["ambiguous"],
            upstream,
        )
    if counts["unyanked"]:
        logger.info(
            "populate: %s serves %d bundle(s) again; lifted their yank here",
            upstream,
            counts["unyanked"],
        )
    if counts.get("mismatched"):
        # Upstream lists the coordinate again with other bytes (a nuke and a
        # republish), and populate never re-imports a coordinate it holds.
        # Re-counted every sync until resolved, like ``overridden``.
        logger.warning(
            "populate: %d bundle(s) %s lists again hold other bytes here; left "
            "yanked — nuke them here so populate imports upstream's",
            counts["mismatched"],
            upstream,
        )


async def _enforce_mirror_budget() -> int:
    """Evict least-downloaded mirrored packages to fit the size budget.

    Only **populate-origin public** packages (``published_by`` starts with
    ``populate:`` and no org) are eligible — org-local and locally-published
    packages are never evicted.  Usage comes from the Phase 2 download
    analytics (per package name); the least-downloaded packages are removed
    (archive + DB row) until the mirror is under
    ``POPULATE_MAX_MIRROR_BYTES``.  An evicted package simply re-populates on
    the next sync if it is still upstream and wanted.  Returns the count
    evicted.
    """
    from cvcpkg.server.mirror_policy import EvictionCandidate, select_evictions

    budget = POPULATE_MAX_MIRROR_BYTES
    if budget <= 0 or not _use_db or _db_packages is None:
        return 0

    state = _get_state()

    # Enumerate populate-origin public packages, grouped at delete
    # granularity (name, version, platform, link — arch/build_type variants
    # share an archive-delete).  Sum sizes per group; use the package name's
    # download count as the usage signal.
    groups: dict[tuple[str, str, str, str], dict] = {}
    dl_cache: dict[str, int] = {}
    offset = 0
    while True:
        pkgs, total = await _db_packages.get_bundles(include_yanked=True, limit=1000, offset=offset)
        for p in pkgs:
            if p.org or not (p.published_by or "").startswith("populate:"):
                continue
            gkey = (p.name, p.version, p.platform, p.link)
            if p.name not in dl_cache:
                dl_cache[p.name] = (
                    await _db_downloads.get_total_downloads(p.name)
                    if _db_downloads is not None
                    else 0
                )
            g = groups.setdefault(
                gkey, {"size": 0, "downloads": dl_cache[p.name], "archives": set()}
            )
            g["size"] += int(p.size_bytes or 0)
            if p.archive_url:
                g["archives"].add(p.archive_url.rsplit("/", 1)[-1])
        offset += len(pkgs)
        if not pkgs or offset >= total:
            break

    if not groups:
        return 0

    candidates = [
        EvictionCandidate(key=gkey, size_bytes=g["size"], downloads=g["downloads"])
        for gkey, g in groups.items()
    ]
    to_evict = select_evictions(candidates, budget)

    evicted = 0
    for cand in to_evict:
        name, version, platform, link = cand.key
        # No tombstone: an evicted bundle re-populates from upstream on the
        # next sync and must not answer 410 meanwhile.  The archives are
        # unlinked just below.
        removed = await _db_packages.delete(
            name,
            version,
            platform=platform,
            link=link,
            storage_uri="",
            tombstone=False,
            deleted_by="mirror-evict",
        )
        await emit_package_events(
            "package.deleted", removed, actor="mirror-evict", reason="mirror-evict"
        )
        for fname in groups[cand.key]["archives"]:
            # Not a file a surviving row still stores: since migration 036, dev
            # has 2,473 archive files that two rows share.
            if not await _db_packages.archive_is_referenced(fname):
                (state.archives_dir() / fname).unlink(missing_ok=True)
        if _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.delete,
                actor="mirror-evict",
                target=f"{name}=={version}",
                detail=(
                    f"platform={platform} link={link} evicted "
                    f"({cand.size_bytes} bytes, {cand.downloads} downloads) "
                    f"to fit mirror budget {budget}"
                ),
            )
        evicted += 1

    if evicted:
        logger.info(
            "mirror budget: evicted %d least-used populate package group(s) " "to fit %d bytes",
            evicted,
            budget,
        )
    return evicted


async def _populate_sync_loop() -> None:
    """Background task: keep importing missing packages from upstream."""
    import asyncio
    import datetime as _dt

    while True:
        try:
            n = await _populate_sync_once()
            _populate_stats["last_sync"] = _dt.datetime.now(_dt.timezone.utc).isoformat()
            _populate_stats["last_imported"] = n
            _populate_stats["imported_total"] += n
            _populate_stats["last_error"] = ""
            if n:
                logger.info("populate sync: imported %d package(s) from %s", n, POPULATE_UPSTREAM)
            # Enforce the mirror size budget after importing (Phase 12).
            evicted = await _enforce_mirror_budget()
            _populate_stats["last_evicted"] = evicted
            _populate_stats["evicted_total"] = _populate_stats.get("evicted_total", 0) + evicted
        except Exception as exc:
            _populate_stats["last_error"] = str(exc)
            logger.exception("populate sync failed")
        await asyncio.sleep(POPULATE_INTERVAL)


# ── Username validation ─────────────────────────────────────────

_C_IDENTIFIER_RE = _re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*$")


def _is_valid_identifier(name: str) -> bool:
    """Check that *name* conforms to C-identifier-like rules.

    Must start with a letter or underscore, followed by letters, digits,
    underscores, or hyphens.
    """
    return bool(_C_IDENTIFIER_RE.match(name))


# ── App factory ─────────────────────────────────────────────────


def create_app(
    state_dir: Path | None = None,
    storage_uri: str = "",
    require_auth_for_reads: bool = False,
) -> FastAPI:
    """Build and return the FastAPI application."""
    # The uvicorn factory entrypoint ("cvcpkg.server.app:create_app") is
    # always invoked with no arguments, so the CLI's --require-auth-reads /
    # docker-compose's REQUIRE_AUTH_READS (both of which only set
    # CVCPKG_SERVER_REQUIRE_AUTH_READS) would otherwise silently no-op.
    require_auth_for_reads = require_auth_for_reads or REQUIRE_AUTH_FOR_READS

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        global _state, _START_TIME, _use_db
        global _db_tokens, _db_audit, _db_packages, _db_orgs
        global _db_principals, _db_sessions, _db_cli_auth
        global _db_downloads, _db_mirrors, _db_tags, _db_token_requests
        global _db_telemetry
        global _db_builders
        global _db_build_jobs
        global _db_recipes
        global _db_webhooks
        global _db_events, _live_hub
        global _db_settings
        _START_TIME = time.monotonic()
        sd = state_dir or Path(os.environ.get("CVCPKG_SERVER_STATE_DIR", "/var/lib/cvcpkg-server"))

        # No SIGTERM handler here: SIGTERM belongs to uvicorn.  uvicorn installs
        # its own before running this lifespan, and that one shuts down
        # gracefully: stop accepting, let in-flight responses finish (bounded
        # by --graceful-timeout, see server/cli.py), then run the shutdown
        # half of this lifespan.  A handler that raised SystemExit used to sit
        # here and replaced it, so every `docker stop` -- every deploy -- tore
        # the event loop down mid-response.  Each archive being downloaded at
        # that moment was cut off at a 64 KiB chunk boundary, and the cvcpkg
        # client, seeing a clean EOF, hashed the partial file: on 2026-10-12
        # CI jobs failed with "sha256 mismatch" for python311 (first 65,536
        # bytes received) and emsdk (first 40,632,320) during a prod deploy.

        db_url = os.environ.get("CVCPKG_DATABASE_URL", "")
        if db_url:
            from cvcpkg.server.db import create_tables, dispose_engine, init_db
            from cvcpkg.server.db_stores import (
                DbAuditLog,
                DbBuilderStore,
                DbBuildJobStore,
                DbDownloadStore,
                DbMirrorStore,
                DbOrgStore,
                DbPackageEventStore,
                DbPackageIndex,
                DbRecipeStore,
                DbServerSettingsStore,
                DbTagStore,
                DbTelemetryStore,
                DbTokenRequestStore,
                DbTokenStore,
                DbWebhookStore,
            )

            init_db(db_url)
            await create_tables()
            _db_tokens = DbTokenStore(sd)
            _db_audit = DbAuditLog()
            _db_packages = DbPackageIndex()
            _db_orgs = DbOrgStore()
            _db_settings = DbServerSettingsStore()
            from cvcpkg.server.cli_auth import DbCliAuthStore
            from cvcpkg.server.identities import DbPrincipalStore
            from cvcpkg.server.sessions import DbSessionStore

            _hmac_for_sessions = getattr(_db_tokens, "_hmac_key", b"") or _fallback_state_key()
            _db_principals = DbPrincipalStore()
            _db_sessions = DbSessionStore(_hmac_for_sessions)
            _db_cli_auth = DbCliAuthStore(_hmac_for_sessions)
            _db_downloads = DbDownloadStore()
            _db_telemetry = DbTelemetryStore()
            _db_mirrors = DbMirrorStore()
            _db_tags = DbTagStore()
            _db_token_requests = DbTokenRequestStore()
            _db_builders = DbBuilderStore()
            _db_build_jobs = DbBuildJobStore()
            _db_recipes = DbRecipeStore()
            _db_webhooks = DbWebhookStore()
            _db_events = DbPackageEventStore()
            from cvcpkg.server.live import LiveHub

            async def _live_private_orgs():
                return await _db_orgs.private_slugs()

            _live_hub = LiveHub(
                fetch_events=_db_events.since,
                fetch_latest_id=_db_events.latest_id,
                fetch_builders=_db_builders.list_builders,
                fetch_private_orgs=_live_private_orgs,
                fetch_jobs_since=_db_build_jobs.changed_since,
                fetch_latest_job_update=_db_build_jobs.latest_update,
                poll_interval=_LIVE_POLL_INTERVAL,
            )
            _use_db = True
            # Still need ServerState for archives dir and storage_uri
            _state = ServerState(
                sd,
                storage_uri=storage_uri,
                require_auth_for_reads=require_auth_for_reads,
            )

            # Start background tasks
            import asyncio

            bg_tasks: list[asyncio.Task] = []
            if _use_db and not MIRROR_MODE:
                bg_tasks.append(asyncio.create_task(_mirror_health_loop()))
                bg_tasks.append(asyncio.create_task(_build_scheduler_loop()))
                bg_tasks.append(asyncio.create_task(_auth_gc_loop()))
                if _LOG_RETENTION_DAYS > 0:
                    bg_tasks.append(asyncio.create_task(_log_retention_gc_loop()))
                # Non-mirror only (the enclosing guard): a mirror may hold the
                # last copy of a bundle its upstream retired, so it must never
                # auto-purge.
                if _YANK_RETENTION_DAYS > 0:
                    bg_tasks.append(asyncio.create_task(_yank_retention_gc_loop()))
                if POPULATE_UPSTREAM:
                    bg_tasks.append(asyncio.create_task(_populate_sync_loop()))
            if MIRROR_MODE and MIRROR_UPSTREAM:
                bg_tasks.append(asyncio.create_task(_mirror_sync_loop(sd)))

            yield

            # Cancel background tasks
            for t in bg_tasks:
                t.cancel()
            for t in bg_tasks:
                try:
                    await t
                except asyncio.CancelledError:
                    pass

            if _live_hub is not None:
                await _live_hub.close()
                _live_hub = None
            logger.info("shutting down — disposing database engine")
            await dispose_engine()
            _use_db = False
            _state = None
        else:
            _use_db = False
            _state = ServerState(
                sd,
                storage_uri=storage_uri,
                require_auth_for_reads=require_auth_for_reads,
            )
            yield
            logger.info("shutting down")
            _state = None

    app = FastAPI(
        title="cvcpkg-server",
        version=__version__,
        description="Package server for libcvc-deps component bundles",
        lifespan=lifespan,
    )

    # ── CORS middleware ───────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ALLOWED_ORIGINS,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    # Outside it: any origin may GET the public reads (see _PublicReadCORS).
    app.add_middleware(_PublicReadCORS, allowlisted=CORS_ALLOWED_ORIGINS)
    # Compress large responses -- chiefly /v1/catalog, which every `cvcpkg install` fetches. The
    # catalog cache + ETag/304 above handle repeat and unchanged-client fetches, but a COLD client
    # (every fresh CI job) still pulled the full ~6 MB body UNCOMPRESSED; gzip takes that to a few
    # hundred KB, so each catalog request holds a uvicorn worker far less time (the transfer half of
    # the 503-under-CI-load fix). minimum_size skips tiny bodies; gzip engages only when the client
    # sends Accept-Encoding: gzip (the cvcpkg client asks for it on the catalog fetch only; httpx
    # clients ask by default).  Archive downloads are left alone (see _GZipExceptArchives).
    # Level 6, not Starlette's default 9: nearly the same size for JSON at a fraction of the CPU,
    # and the catalog is gzipped once in its cache anyway.
    app.add_middleware(_GZipExceptArchives, minimum_size=512, compresslevel=6)

    # ── Rate limiting state (per-IP, sliding window) ──────
    _rate_buckets: dict[str, list[float]] = {}

    def _check_rate_limit(request: Request) -> None:
        """Raise 429 if the client exceeds RATE_LIMIT_RPM requests/minute."""
        if RATE_LIMIT_RPM <= 0:
            return
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        window = _rate_buckets.setdefault(client_ip, [])
        # Prune entries older than 60s
        cutoff = now - 60
        _rate_buckets[client_ip] = [t for t in window if t > cutoff]
        window = _rate_buckets[client_ip]
        if len(window) >= RATE_LIMIT_RPM:
            raise HTTPException(429, "rate limit exceeded — try again later")
        window.append(now)

    # ── Metrics counters ──────────────────────────────────
    _metrics: dict[str, int | float] = {
        "requests_total": 0,
        "requests_by_method_GET": 0,
        "requests_by_method_POST": 0,
        "requests_by_method_DELETE": 0,
        "responses_2xx": 0,
        "responses_4xx": 0,
        "responses_5xx": 0,
        "publishes_total": 0,
        "bytes_uploaded_total": 0,
    }

    @app.middleware("http")
    async def metrics_middleware(request: Request, call_next):
        _metrics["requests_total"] += 1
        method_key = f"requests_by_method_{request.method}"
        if method_key in _metrics:
            _metrics[method_key] += 1
        response = await call_next(request)
        if 200 <= response.status_code < 300:
            _metrics["responses_2xx"] += 1
        elif 400 <= response.status_code < 500:
            _metrics["responses_4xx"] += 1
        elif response.status_code >= 500:
            _metrics["responses_5xx"] += 1
        return response

    # ── Landing page ──────────────────────────────────────

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def landing_page():
        from cvcpkg.server.landing import landing_html

        return HTMLResponse(landing_html())

    @app.get("/search", response_class=HTMLResponse, include_in_schema=False)
    async def search_page():
        from cvcpkg.server.landing import search_html

        return HTMLResponse(search_html())

    @app.get("/assets/{name}", include_in_schema=False)
    async def brand_image(name: str):
        """Serve a bundled brand image (icon, banner, hero) by name.

        Restricted to the allow-list in landing.brand_asset — an unknown name
        404s rather than reading an arbitrary package file.
        """
        from cvcpkg.server.landing import brand_asset

        data, media_type = brand_asset(name)
        if not data:
            raise HTTPException(status_code=404, detail="asset not found")
        return Response(
            content=data,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/favicon.ico", include_in_schema=False)
    @app.get("/assets/cyberpc-angel-gears.png", include_in_schema=False)
    async def brand_logo():
        """Serve the site icon (favicon + social image).

        Defaults to the bundled CyberPC Angel, LLC gears logo, self-hosted
        so the brand mark needs no external CDN.  Operators can override it
        with ``CVCPKG_SITE_LOGO``.  Cached — the asset is immutable for the
        lifetime of the process.
        """
        from cvcpkg.server.landing import brand_logo_asset

        data, media_type = brand_logo_asset()
        if not data:
            raise HTTPException(status_code=404, detail="logo asset unavailable")
        return Response(
            content=data,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/install.sh", include_in_schema=False)
    async def install_sh():
        """Serve the POSIX installer: ``curl -fsSL https://cvcpkg.org/install.sh | sh``."""
        from cvcpkg.server.landing import install_script_asset

        return Response(
            content=install_script_asset("install.sh"),
            media_type="text/x-shellscript; charset=utf-8",
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.get("/install.ps1", include_in_schema=False)
    async def install_ps1():
        """Serve the Windows installer: ``irm https://cvcpkg.org/install.ps1 | iex``."""
        from cvcpkg.server.landing import install_script_asset

        return Response(
            content=install_script_asset("install.ps1"),
            media_type="text/plain; charset=utf-8",
            headers={"Cache-Control": "public, max-age=300"},
        )

    async def _page_recipe_doc(name: str, org: str) -> dict | None:
        """The recipe.yaml a package page's Quick Start is derived from, or None.

        The page HTML is served without auth, so only a recipe an anonymous
        visitor could read through ``/v1/recipe`` anyway may shape it: not a
        private org's, and none on a server that requires auth for reads.
        The page then falls back to what the name alone says.
        """
        if not _RECIPE_NAME_RE.match(name) or (org and not _RECIPE_NAME_RE.match(org)):
            return None
        if _get_state().require_auth_for_reads or not await _recipe_org_visible(org, None):
            return None
        bundle_path = None
        if _use_db and _db_recipes is not None:
            try:
                bundle_path = await _db_recipes.get_bundle_path(name, org_slug=org)
            except Exception:  # pragma: no cover - store/back-end hiccup
                bundle_path = None
        return await asyncio.to_thread(_recipe_doc_sync, name, org, bundle_path)

    @app.get("/package/{org}/{name}", response_class=HTMLResponse, include_in_schema=False)
    async def package_detail_page_scoped(org: str, name: str):
        from cvcpkg.server.landing import package_detail_html

        if not _RECIPE_NAME_RE.match(org) or not _RECIPE_NAME_RE.match(name):
            return HTMLResponse(status_code=404, content="not found")
        recipe = await _page_recipe_doc(name, org)
        return HTMLResponse(package_detail_html(name, org=org, recipe=recipe))

    @app.get("/package/{name}", response_class=HTMLResponse, include_in_schema=False)
    async def package_detail_page(
        name: str,
        org: str = Query("", description="Organization slug for scoped packages"),
    ):
        from cvcpkg.server.landing import package_detail_html

        if org:
            return RedirectResponse(url=f"/package/{org}/{name}", status_code=301)
        if not _RECIPE_NAME_RE.match(name):
            return HTMLResponse(status_code=404, content="not found")
        recipe = await _page_recipe_doc(name, "")
        if recipe is None:
            # A package only one org publishes (libcvc is cvc's) keeps its
            # recipe under that org, which this unscoped page never asks for.
            # Send the dependency, tag and recipe-list links that land here
            # to the org's page.  Anonymous visibility, so a private org's
            # package is never revealed by the redirect.
            orgs = await _package_orgs(name)
            if len(orgs) == 1 and "" not in orgs:
                return RedirectResponse(url=f"/package/{orgs.pop()}/{name}", status_code=302)
        return HTMLResponse(package_detail_html(name, recipe=recipe))

    async def _package_orgs(name: str) -> set[str]:
        """The orgs ("" for unscoped) with a non-yanked bundle of *name* that an
        anonymous visitor can see."""
        if _use_db and not MIRROR_MODE:
            if _db_packages is None:
                return set()
            packages, _ = await _db_packages.get_bundles(
                name=name, caller_token_name="", order="published_at"
            )
            return {p.org for p in packages}
        return {
            b.get("org", "")
            for b in _get_state().index.get("bundles", [])
            if b.get("name") == name and not b.get("yanked", False)
        }

    @app.get("/guide", response_class=HTMLResponse, include_in_schema=False)
    async def guide_page():
        from cvcpkg.server.landing import guide_html

        return HTMLResponse(guide_html())

    # ── Health ──────────────────────────────────────────────

    @app.get("/healthz", response_model=HealthResponse, tags=["health"])
    async def healthz():
        state = _get_state()
        if MIRROR_MODE:
            # Mirror sync populates state.index; DB isn't used for catalog rows.
            pkg_count = len(state.index.get("bundles", []))
        elif _use_db:
            # The Docker healthcheck calls this every 30 s: a COUNT, never the
            # catalog build, which used to hold the event loop for seconds.
            pkg_count = await _db_packages.count_catalog_bundles()
        else:
            pkg_count = len(state.index.get("bundles", []))
        return HealthResponse(
            version=__version__,
            storage_scheme=(
                state.storage_uri.split("://")[0] if "://" in state.storage_uri else "file"
            ),
            packages_count=pkg_count,
            uptime_seconds=round(time.monotonic() - _START_TIME, 2),
            mirror_mode=MIRROR_MODE,
            populate_upstream=POPULATE_UPSTREAM,
            populate_stats=dict(_populate_stats) if POPULATE_UPSTREAM else {},
            features=[PUBLISH_METADATA_BODY_FEATURE],
        )

    # ── Admin shutdown ──────────────────────────────────────

    @app.post("/v1/admin/shutdown", tags=["admin"])
    async def admin_shutdown(
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Gracefully shut down the server.  Requires admin role."""
        if _use_db and _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.token_create,  # reuse closest action
                actor=actor.name,
                target="server",
                detail="admin-initiated shutdown",
            )
        logger.info("admin shutdown requested by %s", actor.name)

        async def _do_shutdown():
            await asyncio.sleep(0.5)
            os.kill(os.getpid(), signal.SIGTERM)

        asyncio.get_event_loop().create_task(_do_shutdown())
        return {"message": "server shutting down"}

    @app.post("/v1/admin/update-builders", tags=["admin"])
    async def admin_update_builders(
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Notify all connected builders to self-update.

        Sends a ``builder.update`` WebSocket message to every connected
        builder, which causes them to pip-install the latest cvcpkg and
        restart.
        """
        from cvcpkg import __version__

        sent = 0
        for bid in list(_ws_builders):
            ok = await _ws_send(
                bid,
                {
                    "type": "builder.update",
                    "version": __version__,
                },
            )
            if ok:
                sent += 1
        logger.info(
            "update-builders: notified %d/%d builders (by %s)", sent, len(_ws_builders), actor.name
        )
        return {"message": f"notified {sent} builder(s)", "total_connected": len(_ws_builders)}

    async def _gather_admin_stats() -> dict:
        """Shared server/catalog stats for /v1/admin/stats and /admin/health."""
        state = _get_state()
        storage_scheme = state.storage_uri.split("://")[0] if "://" in state.storage_uri else "file"
        stats: dict = {
            "version": __version__,
            "uptime_seconds": round(time.monotonic() - _START_TIME, 2),
            "storage_scheme": storage_scheme,
            "mirror_mode": MIRROR_MODE,
            "database_enabled": _use_db,
            "builders_connected": len(_ws_builders),
        }
        if _use_db and not MIRROR_MODE:
            from cvcpkg.server.db import database_backend

            packages_count = await _db_packages.count_catalog_bundles()
            _, audit_total = await _db_audit.entries(limit=0, offset=0)
            _, jobs_total = await _db_build_jobs.list_jobs(limit=0, offset=0)
            builders = await _db_builders.list_builders()
            _, orgs_total = await _db_orgs.list_orgs(limit=0, offset=0, include_private=True)
            stats.update(
                {
                    "database_backend": database_backend(),
                    "packages_count": packages_count,
                    "total_storage_bytes": await _db_packages.total_storage_bytes(),
                    "orgs_count": orgs_total,
                    "builders_count": len(builders),
                    "build_jobs_count": jobs_total,
                    "audit_entries": audit_total,
                }
            )
        else:
            stats["packages_count"] = len(state.index.get("bundles", []))
        return stats

    @app.get("/v1/admin/stats", tags=["admin"])
    async def admin_stats(
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Return server resource and catalog statistics (admin-only)."""
        return await _gather_admin_stats()

    @app.get("/admin/health", tags=["admin"], response_class=HTMLResponse)
    async def admin_health_page(request: Request):
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )
        stats = await _gather_admin_stats()
        builders: list = []
        if _use_db and _db_builders is not None:
            builders = await _db_builders.list_builders()
        return HTMLResponse(admin_ui.health_html(stats, builders))

    @app.get("/admin/releases", tags=["admin"], response_class=HTMLResponse)
    async def admin_releases_page(request: Request, tag: str | None = Query(None)):
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )
        tags: list = []
        pkgs: list | None = None
        if _use_db and _db_packages is not None:
            tags = await _db_packages.get_release_tags()
            if tag is not None:
                pkgs, _total = await _db_packages.get_bundles(
                    release=tag, include_yanked=True, limit=200
                )
        return HTMLResponse(admin_ui.releases_html(tags, selected=tag, pkgs=pkgs))

    @app.post("/v1/admin/backup", tags=["admin"])
    async def admin_backup(
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Trigger a database backup (admin-only).

        Writes a timestamped snapshot under ``<state_dir>/backups`` and
        returns its path and size.  Requires a database backend; the
        strategy depends on the backend (sqlite VACUUM INTO, pg_dump, or
        mysqldump).
        """
        if not _use_db:
            raise HTTPException(501, "backup requires a database backend")

        import datetime

        from cvcpkg.server.db import backup_database, database_backend

        state = _get_state()
        backups_dir = state.state_dir / "backups"
        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        try:
            path, size = await backup_database(backups_dir, timestamp)
        except RuntimeError as exc:
            raise HTTPException(500, f"backup failed: {exc}") from exc

        if _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.backup,
                actor=actor.name,
                target="database",
                detail=f"backend={database_backend()} size={size} file={path.name}",
            )
        logger.info("database backup written to %s (%d bytes) by %s", path, size, actor.name)
        return {
            "message": "backup complete",
            "backend": database_backend(),
            "path": str(path),
            "size_bytes": size,
        }

    # ── Metrics (Prometheus text format) ────────────────────

    @app.get("/metrics", tags=["health"], response_class=PlainTextResponse)
    async def prometheus_metrics():
        state = _get_state()
        if MIRROR_MODE:
            pkg_count = len(state.index.get("bundles", []))
        elif _use_db:
            pkg_count = await _db_packages.count_catalog_bundles()
        else:
            pkg_count = len(state.index.get("bundles", []))

        uptime = round(time.monotonic() - _START_TIME, 2)
        lines = [
            "# HELP cvcpkg_up Whether the server is up (always 1).",
            "# TYPE cvcpkg_up gauge",
            "cvcpkg_up 1",
            "# HELP cvcpkg_uptime_seconds Server uptime in seconds.",
            "# TYPE cvcpkg_uptime_seconds gauge",
            f"cvcpkg_uptime_seconds {uptime}",
            "# HELP cvcpkg_packages_total Total published packages.",
            "# TYPE cvcpkg_packages_total gauge",
            f"cvcpkg_packages_total {pkg_count}",
            "# HELP cvcpkg_requests_total Total HTTP requests served.",
            "# TYPE cvcpkg_requests_total counter",
            f"cvcpkg_requests_total {_metrics['requests_total']}",
            "# HELP cvcpkg_requests_by_method HTTP requests by method.",
            "# TYPE cvcpkg_requests_by_method counter",
            f'cvcpkg_requests_by_method{{method="GET"}} {_metrics["requests_by_method_GET"]}',
            f'cvcpkg_requests_by_method{{method="POST"}} {_metrics["requests_by_method_POST"]}',
            f'cvcpkg_requests_by_method{{method="DELETE"}} {_metrics["requests_by_method_DELETE"]}',
            "# HELP cvcpkg_responses HTTP responses by status class.",
            "# TYPE cvcpkg_responses counter",
            f'cvcpkg_responses{{status="2xx"}} {_metrics["responses_2xx"]}',
            f'cvcpkg_responses{{status="4xx"}} {_metrics["responses_4xx"]}',
            f'cvcpkg_responses{{status="5xx"}} {_metrics["responses_5xx"]}',
            "# HELP cvcpkg_publishes_total Total successful publishes.",
            "# TYPE cvcpkg_publishes_total counter",
            f"cvcpkg_publishes_total {_metrics['publishes_total']}",
            "# HELP cvcpkg_bytes_uploaded_total Total bytes uploaded.",
            "# TYPE cvcpkg_bytes_uploaded_total counter",
            f"cvcpkg_bytes_uploaded_total {_metrics['bytes_uploaded_total']}",
            "# HELP cvcpkg_catalog_cache_hits_total /v1/catalog bodies served from the cache.",
            "# TYPE cvcpkg_catalog_cache_hits_total counter",
            f"cvcpkg_catalog_cache_hits_total {_catalog_cache.hits}",
            "# HELP cvcpkg_catalog_cache_misses_total /v1/catalog bodies built from the database.",
            "# TYPE cvcpkg_catalog_cache_misses_total counter",
            f"cvcpkg_catalog_cache_misses_total {_catalog_cache.misses}",
        ]
        return PlainTextResponse(
            "\n".join(lines) + "\n",
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    # ── Catalog (read) ──────────────────────────────────────

    @app.head("/v1/catalog", tags=["catalog"])
    async def head_catalog():
        """Support HEAD requests (used by storage backends for size check)."""
        return Response(status_code=200)

    _catalog_cache = CatalogCache(_CATALOG_CACHE_TTL)

    async def _build_catalog_body(
        scope: frozenset[str] | None, include_yanked: bool, neutral: bool = True
    ) -> CatalogBody:
        revision, rows = await _db_packages.catalog_rows(scope, include_yanked=include_yanked)

        def _encode() -> CatalogBody:
            bundles = _db_packages.catalog_bundles(rows)
            if not neutral:
                bundles = expand_neutral_bundles(bundles)
            return CatalogBody.encode(revision, bundles)

        # Sorting and encoding several MB is CPU work; in a thread the event
        # loop can keep answering other requests in between.
        return await asyncio.to_thread(_encode)

    @app.get("/v1/catalog", response_model=CatalogResponse, tags=["catalog"])
    async def get_catalog(
        request: Request,
        include_yanked: bool = False,
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """Serve the catalog.

        ``include_yanked`` is for downstream mirrors: they need to tell a
        deliberate upstream yank apart from a bundle that merely vanished, and
        the default (filtered) view makes those two indistinguishable.

        The database-backed catalog is cached until the next write that changes
        it, and carries an ``ETag``: a client that sends it back in
        ``If-None-Match`` gets a bodiless 304 while nothing has changed.

        A noarch bundle is config/link-neutral (none/none).  A client that does
        not send ``X-Cvcpkg-Neutral-Variants`` predates that and filters by
        exact config/link, so it gets each such bundle once per concrete
        variant instead (:func:`cvcpkg.platform.expand_neutral_bundles`).
        """
        # Resolve relative archive_url paths (e.g. "/v1/download/…")
        # to absolute URLs so clients can download without knowing
        # the server origin separately.
        base = str(request.base_url).rstrip("/")
        neutral = bool(request.headers.get(NEUTRAL_VARIANTS_HEADER, "").strip())
        if _use_db and not MIRROR_MODE:
            caller = _auth or _caller
            scope = await _db_packages.catalog_scope(
                caller_token_name=caller.name if caller else "",
                is_admin=caller is not None and caller.role == TokenRole.admin,
            )
            body = await _catalog_cache.get(
                (scope, include_yanked, neutral),
                lambda: _build_catalog_body(scope, include_yanked, neutral),
            )
            gzipped = accepts_gzip(request.headers.get("accept-encoding", ""))
            headers = {
                "ETag": body.etag(base, gzipped=gzipped),
                # Revalidate every time (the ETag makes that cheap), and keep a
                # caller's private-org packages out of shared caches.
                "Cache-Control": "private, no-cache" if caller else "no-cache",
                "Vary": f"Accept-Encoding, {NEUTRAL_VARIANTS_HEADER}",
            }
            # Either encoding's tag means the caller holds the current catalog.
            if_none_match = request.headers.get("if-none-match", "")
            if etag_matches(if_none_match, body.etag(base)) or etag_matches(
                if_none_match, body.etag(base, gzipped=True)
            ):
                return Response(status_code=304, headers=headers)
            if gzipped:
                # Already encoded, so GZipMiddleware passes it through as is.
                headers["Content-Encoding"] = "gzip"
                return Response(
                    await body.render_gzip(base), media_type="application/json", headers=headers
                )
            return Response(body.render(base), media_type="application/json", headers=headers)

        # Mirror sync loop writes the upstream catalog into state.index (in
        # mirror mode the DB isn't used for catalog rows), as does the YAML
        # backend.
        state = _get_state()
        revision = state.index.get("revision", 0)
        bundles = list(state.index.get("bundles", []))
        if not neutral:
            bundles = expand_neutral_bundles(bundles)
        # NOTE: copy each dict to avoid mutating in-memory state.
        resolved = []
        for b in bundles:
            url = b.get("archive_url", "")
            if url.startswith("/"):
                b = {**b, "archive_url": f"{base}{url}"}
            resolved.append(b)

        return CatalogResponse(revision=revision, bundles=resolved)

    # ── Dependency graph (read) ────────────────────────────

    class _RawRecipe:
        """Minimal stand-in for a builder Recipe, for graph construction.

        The pushed-recipe path only ever needs ``.name`` and ``.raw``; parsing
        each bundle through the full Recipe loader would also make one bad
        pushed recipe able to break the whole graph.
        """

        __slots__ = ("name", "raw")

        def __init__(self, name: str, raw: dict):
            self.name = name
            self.raw = raw

    #: (name, org) -> (bundle stamp, (recipe name, raw recipe.yaml) or None):
    #: each pushed bundle's parsed recipe, re-read only when that bundle
    #: changes.  See _pushed_recipes_for_deps.
    _pushed_recipe_cache: dict[tuple[str, str], tuple[str, tuple[str, dict] | None]] = {}

    #: the whole /v1/deps response body, cached on (local recipe sig, pushed
    #: sig); "task" is the rebuild in flight, which every waiter shares.
    _deps_graph_cache: dict[str, object] = {"sig": None, "val": None, "task": None}

    #: The server's own recipes, parsed once per local recipe set (in practice
    #: once per deploy), so a push rebuilds the graph without re-parsing them.
    _local_recipes_cache: dict[str, object] = {"sig": None, "val": []}

    #: How long a /v1/deps request waits for a rebuild before serving the
    #: previous graph.  A rebuild normally takes well under a second (only the
    #: changed bundles are parsed); this bounds the pathological case.
    _DEPS_REBUILD_WAIT_SECONDS = 5.0

    def _parse_pushed_bundle(bundle_path: str, fallback_name: str) -> tuple[str, dict] | None:
        """The ``(name, raw recipe.yaml)`` inside one pushed bundle, or None.

        Blocking (gunzip + YAML): call it in a worker thread.  One unreadable
        or malformed bundle yields None rather than blanking the graph for
        every other package.
        """
        import io
        import tarfile

        import yaml as _yaml

        try:
            if not bundle_path or not Path(bundle_path).is_file():
                return None
            with tarfile.open(bundle_path, "r:gz") as tar:
                for member in tar:
                    if member.isfile() and Path(member.name).name == "recipe.yaml":
                        fh = tar.extractfile(member)
                        if fh is None:
                            return None
                        raw = _yaml.safe_load(io.BytesIO(fh.read()))
                        break
                else:
                    return None
        except Exception:
            return None
        if not isinstance(raw, dict):
            return None
        return (raw.get("recipe") or {}).get("name") or fallback_name, raw

    async def _pushed_deps_sig() -> tuple:
        """What the pushed overlay depends on: the recipes table and which orgs are private."""
        if not (_use_db and _db_recipes is not None):
            return ()
        try:
            sig = await _db_recipes.signature()
            private = await _db_orgs.private_slugs() if _db_orgs is not None else set()
        except Exception:  # pragma: no cover - a DB blip must not 500 the page
            return ()
        return (*sig, tuple(sorted(private)))

    async def _pushed_recipes_for_deps() -> list[tuple[str, dict]]:
        """``(name, raw recipe.yaml)`` for every pushed recipe the public may see.

        A private org's recipes stay out: the graph is served to anonymous
        callers, and it names every recipe in it with its dependencies and
        metadata.

        Each bundle is parsed once and cached on its stamp (hash, size, upload
        time), so a push re-reads one bundle, not all of them.  The parsing
        runs in a worker thread.  It used to open and gunzip every bundle on
        the event loop whenever any recipe changed, which on cvcpkg.org (a few
        thousand bundles, pushed to constantly) made /v1/deps take 15 minutes
        and stalled every other response in the meantime.
        """
        if not (_use_db and _db_recipes is not None):
            return []
        try:
            index = await _db_recipes.bundle_index()
            private = await _db_orgs.private_slugs() if _db_orgs is not None else set()
        except Exception:  # pragma: no cover - listing must never 500 the page
            return []
        index = [row for row in index if not row[1] or row[1] not in private]

        changed = [
            (name, org, path, stamp)
            for name, org, path, stamp in index
            if _pushed_recipe_cache.get((name, org), ("",))[0] != stamp
        ]
        if changed:

            def _parse_all():
                return [
                    ((name, org), stamp, _parse_pushed_bundle(path, name))
                    for name, org, path, stamp in changed
                ]

            for key, stamp, parsed in await asyncio.to_thread(_parse_all):
                _pushed_recipe_cache[key] = (stamp, parsed)
        live = {(name, org) for name, org, _, _ in index}
        for key in [k for k in _pushed_recipe_cache if k not in live]:
            del _pushed_recipe_cache[key]
        return [
            parsed for key in sorted(live) if (parsed := _pushed_recipe_cache[key][1]) is not None
        ]

    def _local_recipe_sig() -> tuple:
        """Cheap signature of the server's local recipe set: (count, newest
        recipe.yaml mtime).  Stats the directory but parses nothing, so it is
        safe to call per request to decide whether the cached dependency graph
        is still valid without paying the full parse cost."""
        from cvcpkg.builder import RecipeError, find_recipes_dir

        try:
            d = find_recipes_dir()
        except RecipeError:
            return (0, 0.0)
        count = 0
        newest = 0.0
        try:
            for child in d.iterdir():
                ry = child / "recipe.yaml"
                if child.is_dir() and ry.is_file():
                    count += 1
                    try:
                        newest = max(newest, ry.stat().st_mtime)
                    except OSError:
                        pass
        except OSError:
            return (0, 0.0)
        return (count, newest)

    def _load_local_recipes() -> list:
        """Parse the server's own recipe set (blocking: run it in a thread)."""
        from cvcpkg.builder import RecipeError, find_recipes_dir, list_recipes

        try:
            return list(list_recipes(find_recipes_dir()))
        except RecipeError:
            return []

    def _build_deps_graph(local: list, pushed: list) -> dict:
        """Build the forward/reverse/meta/recipe_names maps from the local recipe
        set plus the *pushed* overlay.  Parses hundreds of recipe.yaml files
        (``Recipe.load`` per directory) and is therefore CPU/IO-heavy — several
        seconds on a full catalog — so callers MUST run it off the event loop
        (``asyncio.to_thread``); otherwise it blocks every concurrent request,
        notably the ``/v1/search`` the search page fires alongside this one."""
        from cvcpkg.refs import parse_dep_ref

        recipes = list(local)

        # Overlay pushed recipes (later entries win on a name collision — the
        # same "later wins" rule --recipes-dir uses), so an org's own push
        # takes precedence over a stale local copy of the same name.
        if pushed:
            by_name = {r.name: r for r in recipes}
            for name, raw in pushed:
                by_name[name] = _RawRecipe(name, raw)
            recipes = [by_name[n] for n in sorted(by_name)]

        forward: dict[str, list[str]] = {}
        meta: dict[str, dict] = {}
        recipe_names: list[str] = []
        for r in recipes:
            recipe_block = r.raw.get("recipe", {})
            recipe_names.append(r.name)
            depends_block = r.raw.get("depends", {})
            # Prefer runtime deps (consumer-facing); fall back to build.
            raw_deps = depends_block.get("runtime", depends_block.get("build", []))
            names: list[str] = []
            for d in raw_deps:
                try:
                    ref = parse_dep_ref(d)
                except ValueError:
                    continue
                key = ref.qualified_name
                if ref.server:
                    key = f"cvc://{ref.server}/{key}"
                names.append(key)
            forward[r.name] = names
            meta[r.name] = {
                "description": recipe_block.get("description", ""),
                "homepage": recipe_block.get("homepage", ""),
                "license": recipe_block.get("license", ""),
                "maintainer": recipe_block.get("maintainer", ""),
                "maintainer_email": recipe_block.get("maintainer_email", ""),
                "notes": r.raw.get("notes", []) or [],
                "toolchain": r.raw.get("toolchain", {}),
            }

        reverse: dict[str, list[str]] = {}
        for pkg, deps in forward.items():
            for dep in deps:
                reverse.setdefault(dep, []).append(pkg)

        return {
            "forward": forward,
            "reverse": reverse,
            "meta": meta,
            "recipe_names": recipe_names,
        }

    @app.get("/v1/deps", tags=["packages"])
    async def get_dependency_graph(
        _auth: None = Depends(optional_reader_auth),
    ):
        """Return forward and reverse dependency maps derived from recipes.

        Built from BOTH the server's local recipe set and the recipes orgs have
        pushed with ``cvcpkg recipe push``.

        Pushed recipes used to be missing entirely, and the effect was silent:
        every package published from a repo whose recipes live outside this
        server's own tree — the whole `cvc` org family (libcvc, libcvc-cuda,
        cvcgl, pycvc, pycvc-gl, cvc-cli) — had no entry here, so its package
        page rendered neither "Dependencies" nor "Used By" (both blocks stay
        `display:none` until renderDeps finds a match) and it was badged
        `community` rather than mainline. Nothing errored; the sections just
        were not there.
        """
        # The graph is cached on (local recipe set, pushed recipes).  Both
        # signatures are cheap, so the hot path is two small queries and a
        # cached body.  When either changes, the old graph is served while one
        # rebuild runs in the background (shared by every caller), so a burst of
        # package-page views during a stream of recipe pushes never queues
        # behind a rebuild, let alone starts one each.
        sig = (await asyncio.to_thread(_local_recipe_sig), await _pushed_deps_sig())
        cached = _deps_graph_cache["val"]
        if _deps_graph_cache["sig"] != sig or cached is None:
            task = _deps_graph_cache["task"]
            if task is None or task.done():
                task = asyncio.ensure_future(_rebuild_deps_graph(sig))
                task.add_done_callback(_log_deps_rebuild_failure)
                _deps_graph_cache["task"] = task
            if cached is None:
                await asyncio.shield(task)
            else:
                try:
                    await asyncio.wait_for(asyncio.shield(task), _DEPS_REBUILD_WAIT_SECONDS)
                except asyncio.TimeoutError:
                    pass  # serve the previous graph; the rebuild carries on
            cached = _deps_graph_cache["val"]
        return Response(content=cached, media_type="application/json")

    def _log_deps_rebuild_failure(task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.error("dependency graph rebuild failed", exc_info=task.exception())

    async def _rebuild_deps_graph(sig: tuple) -> None:
        local_sig = sig[0]
        if _local_recipes_cache["sig"] != local_sig:
            _local_recipes_cache["val"] = await asyncio.to_thread(_load_local_recipes)
            _local_recipes_cache["sig"] = local_sig
        pushed = await _pushed_recipes_for_deps()
        result = await asyncio.to_thread(_build_deps_graph, _local_recipes_cache["val"], pushed)
        _deps_graph_cache["val"] = await asyncio.to_thread(
            lambda: json.dumps(result, separators=(",", ":")).encode()
        )
        _deps_graph_cache["sig"] = sig

    # ── Recipe content (read) ──────────────────────────────
    #
    # A recipe is its recipe.yaml *plus* the build/test scripts, patches and
    # media beside it.  These endpoints serve that whole directory, from
    # either of the two places a recipe can live:
    #
    #   1. the pushed bundle in ``recipe_bundles/[org]/<name>.tar.gz`` —
    #      the only source for a recipe added after release, or one that
    #      belongs to an org and was never vendored in this repo;
    #   2. the repo-vendored ``recipes/<name>/`` directory — the fallback,
    #      and the only source on a server running without a DB.
    #
    # Reading only (2) is what made the package page's recipe section useless
    # for org and late-added packages, so bundle-first is deliberate: a pushed
    # bundle is by definition the newer, authoritative copy.

    _RECIPE_NAME_RE = _re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")

    #: Largest single file served inline to the recipe viewer.
    _RECIPE_INLINE_MAX = 512 * 1024

    async def _recipe_org_visible(org: str, caller: TokenRecord | None) -> bool:
        """Whether *caller* may see recipes in the *org* namespace."""
        if not org:
            return True
        if not _use_db or _db_orgs is None:
            return True
        org_info = await _db_orgs.get(org)
        if org_info is None or not org_info.is_private:
            return True
        if caller is None:
            return False
        return caller.role == TokenRole.admin or await _db_orgs.is_member(org, caller.name)

    async def _recipe_files(name: str, org: str) -> dict[str, bytes] | None:
        """Return ``{path: content}`` for a recipe, or None if there is none.

        Paths are relative to the *recipes root*, i.e. they keep the
        ``<name>/`` prefix and any ``_common/`` sibling — the same layout
        ``cvcpkg recipe push`` uploads, so extracting the archive built from
        this mapping yields a directory cvcpkg can build straight away.
        """
        import tarfile as _tf

        # 1. Pushed bundle (authoritative when present).
        if _use_db and _db_recipes is not None:
            try:
                bundle_path = await _db_recipes.get_bundle_path(name, org_slug=org)
            except Exception:  # pragma: no cover - store/back-end hiccup
                bundle_path = None
            if bundle_path and Path(bundle_path).is_file():
                out: dict[str, bytes] = {}
                try:
                    with _tf.open(bundle_path, "r:gz") as tar:
                        for member in tar.getmembers():
                            if not member.isfile():
                                continue
                            mname = member.name.lstrip("./")
                            if mname.startswith("/") or ".." in Path(mname).parts:
                                continue
                            if member.size > _RECIPE_INLINE_MAX * 40:
                                continue  # absurd member; skip rather than blow up RAM
                            fh = tar.extractfile(member)
                            if fh is not None:
                                out[mname] = fh.read()
                except (OSError, _tf.TarError):
                    out = {}
                if out:
                    return out

        # 2. Repo-vendored recipes/<name>/.
        if org:
            return None  # org recipes are never vendored in this repo
        from cvcpkg.builder import RecipeError, find_recipes_dir

        try:
            recipes_dir = find_recipes_dir().resolve()
        except RecipeError:
            return None
        recipe_dir = (recipes_dir / name).resolve()
        if not str(recipe_dir).startswith(str(recipes_dir)):
            return None
        if not (recipe_dir / "recipe.yaml").is_file():
            return None

        out = {}
        for f in sorted(recipe_dir.rglob("*")):
            if f.is_file() and f.stat().st_size <= _RECIPE_INLINE_MAX * 40:
                out[f"{name}/{f.relative_to(recipe_dir).as_posix()}"] = f.read_bytes()
        common = recipes_dir / "_common"
        if common.is_dir():
            for f in sorted(common.rglob("*")):
                if f.is_file() and f.stat().st_size <= _RECIPE_INLINE_MAX * 40:
                    out[f"_common/{f.relative_to(common).as_posix()}"] = f.read_bytes()
        return out or None

    def _recipe_doc_sync(name: str, org: str, bundle_path: str | None) -> dict | None:
        """recipe.yaml of *name*, parsed: the pushed bundle (*bundle_path*) when
        there is one, else the server's own recipe tree -- the precedence
        :func:`_recipe_files` uses.  Reads that one member, not the whole
        recipe, so a large DAG can afford one call per recipe."""
        import tarfile as _tf

        body: bytes | None = None
        if bundle_path and Path(bundle_path).is_file():
            try:
                with _tf.open(bundle_path, "r:gz") as tar:
                    for member in tar:
                        if member.isfile() and member.name.lstrip("./") == f"{name}/recipe.yaml":
                            fh = tar.extractfile(member)
                            body = fh.read() if fh is not None else None
                            break
            except (OSError, _tf.TarError):
                body = None
        if body is None and not org:
            from cvcpkg.builder import RecipeError, find_recipes_dir

            try:
                path = find_recipes_dir() / name / "recipe.yaml"
                body = path.read_bytes() if path.is_file() else None
            except (RecipeError, OSError):
                body = None
        if body is None:
            return None
        try:
            doc = yaml.safe_load(body)
        except (yaml.YAMLError, RecursionError):
            # PyYAML's composer recurses, so deeply nested input (a pushed
            # recipe is anyone's YAML) raises RecursionError, not YAMLError.
            return None
        return doc if isinstance(doc, dict) else None

    async def _not_redistributable(names: set[str], org: str = "") -> list[str]:
        """Those of *names* whose recipe declares ``redistributable: false``.

        Such a payload (the NVIDIA CUDA toolkit) may never be published, so it
        is never built as a job either: ``cvcpkg install`` builds it where it is
        installed.  The CLI refuses to pack or submit one; checking here as well
        covers clients and builders older than that refusal.  A name with no
        recipe the server can see is unaffected.
        """
        out: list[str] = []
        for name in sorted(names):
            if not _RECIPE_NAME_RE.match(name) or (org and not _RECIPE_NAME_RE.match(org)):
                continue
            bundle_path = None
            if _use_db and _db_recipes is not None:
                try:
                    bundle_path = await _db_recipes.get_bundle_path(name, org_slug=org)
                except Exception:  # pragma: no cover - store/back-end hiccup
                    bundle_path = None
            doc = await asyncio.to_thread(_recipe_doc_sync, name, org, bundle_path)
            if doc is not None and doc.get("redistributable") is False:
                out.append(name)
        return out

    def _not_redistributable_detail(names: list[str]) -> str:
        return (
            f"{', '.join(names)}: redistributable: false -- the payload's license does "
            f"not allow publishing it, so it is never built or published here; "
            f"`cvcpkg install` builds it on the installing machine"
        )

    async def _load_recipe_or_error(name: str, org: str, caller: TokenRecord | None):
        """Shared guard: validate, authorize, load.  Returns (files, None) or
        (None, JSONResponse)."""
        if not _RECIPE_NAME_RE.match(name):
            return None, JSONResponse({"error": "invalid recipe name"}, status_code=400)
        if org and not _RECIPE_NAME_RE.match(org):
            return None, JSONResponse({"error": "invalid organization"}, status_code=400)
        if not await _recipe_org_visible(org, caller):
            # 404 rather than 403 so a private org's recipe names stay secret.
            return None, JSONResponse({"error": "recipe not found"}, status_code=404)
        files = await _recipe_files(name, org)
        if not files:
            return None, JSONResponse({"error": "recipe not found"}, status_code=404)
        return files, None

    @app.get("/v1/recipe/{name}", tags=["packages"])
    async def get_recipe(
        name: str,
        org: str = Query("", description="Organization scope (empty = public namespace)"),
        _auth: None = Depends(optional_reader_auth),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Return the raw recipe.yaml content for a named recipe."""
        files, err = await _load_recipe_or_error(name, org, caller)
        if err is not None:
            return err
        body = files.get(f"{name}/recipe.yaml")
        if body is None:
            return JSONResponse({"error": "recipe not found"}, status_code=404)
        return PlainTextResponse(body.decode("utf-8", "replace"), media_type="text/yaml")

    @app.get("/v1/recipe/{name}/files", tags=["packages"])
    async def get_recipe_files(
        name: str,
        org: str = Query(""),
        _auth: None = Depends(optional_reader_auth),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """List every artifact that belongs to a recipe.

        Powers the package page's recipe section: the yaml, its build/test
        scripts, patches and any media, each with enough metadata for the
        page to decide between a code viewer and an inline <img>.
        """
        files, err = await _load_recipe_or_error(name, org, caller)
        if err is not None:
            return err

        import mimetypes

        entries = []
        for path in sorted(files):
            data = files[path]
            media = mimetypes.guess_type(path)[0] or ""
            if media.startswith("image/"):
                kind = "image"
            elif path.endswith((".yaml", ".yml")):
                kind = "recipe" if path == f"{name}/recipe.yaml" else "yaml"
            elif path.endswith((".sh", ".ps1", ".bat", ".cmd", ".py")):
                kind = "script"
            elif path.endswith((".patch", ".diff")):
                kind = "patch"
            elif b"\0" in data[:8000]:
                kind = "binary"
            else:
                kind = "text"
            entries.append(
                {
                    "path": path,
                    # Path as it appears inside the recipe dir, for display.
                    "name": path[len(name) + 1 :] if path.startswith(f"{name}/") else path,
                    "size": len(data),
                    "kind": kind,
                    "media_type": media,
                    "shared": path.startswith("_common/"),
                    "too_large": len(data) > _RECIPE_INLINE_MAX,
                }
            )
        return {"name": name, "org": org, "files": entries}

    @app.get("/v1/recipe/{name}/file", tags=["packages"])
    async def get_recipe_file(
        name: str,
        path: str = Query(..., description="Path within the recipe set"),
        org: str = Query(""),
        _auth: None = Depends(optional_reader_auth),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Return the contents of one artifact belonging to a recipe."""
        files, err = await _load_recipe_or_error(name, org, caller)
        if err is not None:
            return err
        data = files.get(path)
        if data is None:
            return JSONResponse({"error": "file not found"}, status_code=404)
        if len(data) > _RECIPE_INLINE_MAX:
            return JSONResponse({"error": "file too large to display"}, status_code=413)

        import mimetypes

        media = mimetypes.guess_type(path)[0] or ""
        if media.startswith("image/"):
            return Response(content=data, media_type=media)
        return PlainTextResponse(data.decode("utf-8", "replace"), media_type="text/plain")

    @app.get("/v1/recipe/{name}/archive", tags=["packages"])
    async def get_recipe_archive(
        name: str,
        org: str = Query(""),
        format: str = Query("tar.gz", pattern="^(tar\\.gz|zip)$"),
        _auth: None = Depends(optional_reader_auth),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Download a recipe and its scripts as one compressed archive.

        Extracting the result into a ``recipes/`` directory produces a
        well-formed recipe directory: ``<name>/recipe.yaml`` plus its scripts
        and patches, alongside the shared ``_common/`` helpers the scripts
        source.  So the archive is directly usable with
        ``cvcpkg build <name> --recipes-dir <dir>``.

        Unlike ``GET /v1/recipes/{name}`` (publisher-only, serves the stored
        bundle verbatim) this is readable by anyone who can see the package,
        which is the point: a package page must be able to offer it.
        """
        files, err = await _load_recipe_or_error(name, org, caller)
        if err is not None:
            return err

        import io as _io
        import tarfile as _tf

        buf = _io.BytesIO()
        if format == "zip":
            import zipfile as _zf

            with _zf.ZipFile(buf, "w", _zf.ZIP_DEFLATED) as zf:
                for path in sorted(files):
                    zf.writestr(path, files[path])
            media_type, suffix = "application/zip", "zip"
        else:
            with _tf.open(fileobj=buf, mode="w:gz") as tar:
                for path in sorted(files):
                    data = files[path]
                    info = _tf.TarInfo(name=path)
                    info.size = len(data)
                    info.mode = 0o755 if path.endswith((".sh", ".ps1", ".py")) else 0o644
                    tar.addfile(info, _io.BytesIO(data))
            media_type, suffix = "application/gzip", "tar.gz"

        label = f"{name}-recipe.{suffix}" if not org else f"{org}-{name}-recipe.{suffix}"
        # The whole archive is already in memory: send it as one body with its
        # real length, rather than streaming a BytesIO line by line.
        return Response(
            content=buf.getvalue(),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{label}"'},
        )

    # ── Packages (read) ─────────────────────────────────────

    @app.get("/v1/packages", response_model=PackageListResponse, tags=["packages"])
    async def list_packages(
        name: str = Query("", description="Filter by component name"),
        platform: str = Query("", description="Filter by platform"),
        arch: str = Query("", description="Filter by architecture"),
        build_type: str = Query("", description="Filter by build type (release/debug)"),
        link: str = Query("", description="Filter by link mode (shared/static)"),
        recipe_version: str = Query(
            "",
            description=(
                "Filter by recipe version (chain hash).  Enables exact-match cache lookups."
            ),
        ),
        release: str = Query(
            "",
            description=(
                "Filter by release tag (e.g. 'v1.3.0').  Use 'live' to see "
                "only packages not yet in any release."
            ),
        ),
        org: str = Query("", description="Filter by organization slug"),
        search: str = Query("", description="Full-text search across all attributes"),
        include_yanked: bool = Query(False, description="Include yanked packages in results"),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        # A mirror's catalog lives in the sync-maintained state.index, not the
        # DB (which mirror mode leaves empty even when one is configured) —
        # same split /healthz and /v1/catalog already make.  Without this
        # guard a DB-backed mirror lists 0 packages while serving a full
        # catalog (pkg.tx.wtf, 2026-08-02).
        if _use_db and not MIRROR_MODE:
            # 'live' is a virtual tag meaning release_tag == ""
            db_release = "" if release == "live" else release
            packages, total = await _db_packages.get_bundles(
                name=name,
                platform=platform,
                release=db_release,
                search=search,
                include_yanked=include_yanked,
                limit=limit,
                offset=offset,
                recipe_version=recipe_version,
                arch=arch,
                build_type=build_type,
                link=link,
                org_slug=org,
                caller_token_name=(caller.name if caller else ""),
            )
            if release == "live":
                # get_bundles with release="" returns all — filter to empty tag
                packages = [p for p in packages if not p.release_tag]
                total = len(packages)
            return PackageListResponse(total=total, packages=packages)
        state = _get_state()
        bundles = state.index.get("bundles", [])
        if not include_yanked:
            bundles = [b for b in bundles if not b.get("yanked", False)]
        if name:
            bundles = [b for b in bundles if b.get("name") == name]
        # A noarch bundle (platform=any/arch=noarch) is valid on every host, so a
        # platform/arch query must still surface it (platform_matches/arch_matches).
        from cvcpkg.platform import arch_matches, config_matches, link_matches, platform_matches

        if platform:
            bundles = [b for b in bundles if platform_matches(b.get("platform", ""), platform)]
        if arch:
            bundles = [b for b in bundles if arch_matches(b.get("arch", ""), arch)]
        if build_type:
            bundles = [b for b in bundles if config_matches(b.get("build_type", ""), build_type)]
        if link:
            bundles = [b for b in bundles if link_matches(b.get("link", ""), link)]
        if recipe_version:
            bundles = [b for b in bundles if b.get("recipe_version") == recipe_version]
        if org:
            bundles = [b for b in bundles if b.get("org") == org]
        if release == "live":
            bundles = [b for b in bundles if not b.get("release_tag")]
        elif release:
            bundles = [b for b in bundles if b.get("release_tag") == release]
        if search:
            bundles = _local_search_filter(bundles, search)
        total = len(bundles)
        page = bundles[offset : offset + limit]
        # Build a lookup for publisher emails
        _pub_emails: dict[str, str] = {}
        for b in page:
            pub = b.get("published_by", "")
            if pub and pub not in _pub_emails:
                rec = state.tokens.get_public_profile(pub)
                _pub_emails[pub] = rec.email if rec else ""
        packages = [
            _index_package_info(b, _pub_emails.get(b.get("published_by", ""), "")) for b in page
        ]
        return PackageListResponse(total=total, packages=packages)

    @app.get("/v1/search", response_model=SearchResponse, tags=["packages"])
    async def search_packages(
        q: str = Query("", description="Full-text substring search across name/tags/etc."),
        platform: str = Query("", description="Filter by platform"),
        arch: str = Query("", description="Filter by architecture"),
        build_type: str = Query("", description="Filter by build type (release/debug)"),
        link: str = Query("", description="Filter by link mode (shared/static)"),
        release: str = Query(
            "",
            description="Filter by release tag ('live' for unreleased builds).",
        ),
        org: str = Query("", description="Filter by organization slug"),
        tag: str = Query("", description="Filter by a single tag name"),
        recipe_version: str = Query("", description="Filter by recipe version"),
        include_yanked: bool = Query(False),
        limit: int = Query(50, ge=0, le=200),
        offset: int = Query(0, ge=0),
        include_facets: bool = Query(
            True,
            alias="facets",
            description="Compute facet buckets over the filtered result set.",
        ),
        group: str = Query(
            "build",
            pattern="^(build|package)$",
            description=(
                "What limit and offset count. 'build' (the default) pages bundle "
                "rows in `packages`; 'package' pages one summary per package "
                "(org/name) in `groups` and leaves `packages` empty."
            ),
        ),
        # Query inside Annotated, not as the default: with `= Query(...)`,
        # FastAPI silently skips the AfterValidator (an unknown key passed).
        sort: Annotated[
            str,
            Query(
                description=(
                    "Order the whole result by one key before limit/offset page "
                    "it; a leading '-' sorts descending (`sort=-size`). Empty: "
                    "best match first with a `q`, else by name. group=build "
                    "keys: name, version, platform, arch, build_type, link, "
                    "size (size_bytes), published (published_at), org. "
                    "group=package keys: name, org, version (the newest "
                    "matching one), builds, size (their total size_bytes). "
                    "Text compares case-insensitively; versions in version "
                    "order (1.10 after 1.9). Ties keep the default order, then "
                    "a unique id, so pages never repeat or skip a row. Facets "
                    "and totals do not depend on it. An unknown key is a 422."
                ),
            ),
            AfterValidator(validate_sort_param),
        ] = "",
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Search the package catalog with optional facets.

        Designed to back the search page: server-side text matching + filters +
        pagination + aggregated facet buckets so the client never needs to hold
        the full catalog in memory.  With a query, packages come best match
        first: the package named *q*, then names starting with it, names
        containing it, tags containing it, and last the packages that only
        mention it (``cvcpkg.server.search_rank``).  The search page asks for
        ``group=package`` so that each "Load more" adds whole packages.

        ``sort`` orders the whole result by one key instead, before it is
        paged (``cvcpkg.server.search_sort``), so a table sorted by a column
        header pages through every match in that order.
        """
        q = q.strip()
        db_release = "" if release == "live" else release
        by_package = group == "package"
        order = parse_sort(sort)
        try:
            check_sort_group(order, group)
        except ValueError as exc:
            raise RequestValidationError(
                [{"type": "value_error", "loc": ("query", "sort"), "msg": str(exc), "input": sort}]
            ) from None
        sort_echo = str(order) if order else ""

        def _facets_model(raw_facets: dict) -> SearchFacets:
            return SearchFacets(
                **{
                    key: [FacetBucket(value=v, count=c) for v, c in raw_facets[key]]
                    for key in (
                        "platforms",
                        "archs",
                        "build_types",
                        "links",
                        "releases",
                        "orgs",
                        "tags",
                        "licenses",
                    )
                }
            )

        def _apply_tag_filter(pkgs: list[PackageInfo]) -> list[PackageInfo]:
            if not tag:
                return pkgs
            needle = tag.strip().lower()
            return [
                p
                for p in pkgs
                if needle in {t.strip().lower() for t in (p.tags or "").split(",") if t.strip()}
            ]

        # Mirror mode: serve from the sync-maintained index, like /v1/packages.
        if _use_db and not MIRROR_MODE and by_package:
            groups, package_count, total, total_size_bytes = (
                await _db_packages.search_package_groups(
                    search=q,
                    platform=platform,
                    release=db_release,
                    live_only=(release == "live"),
                    tag=tag,
                    org_slug=org,
                    include_yanked=include_yanked,
                    recipe_version=recipe_version,
                    arch=arch,
                    build_type=build_type,
                    link=link,
                    caller_token_name=(caller.name if caller else ""),
                    limit=limit,
                    offset=offset,
                    sort=order,
                )
            )
            facets_model = SearchFacets()
            if include_facets:
                raw_facets, _, _, _ = await _db_packages.get_search_facets(
                    platform=platform,
                    release=db_release,
                    search=q,
                    include_yanked=include_yanked,
                    recipe_version=recipe_version,
                    arch=arch,
                    build_type=build_type,
                    link=link,
                    org_slug=org,
                    caller_token_name=(caller.name if caller else ""),
                )
                facets_model = _facets_model(raw_facets)
            return SearchResponse(
                total=total,
                package_count=package_count,
                total_size_bytes=total_size_bytes,
                packages=[],
                groups=[SearchPackageGroup(**g) for g in groups],
                group=group,
                sort=sort_echo,
                limit=limit,
                offset=offset,
                query=q,
                facets=facets_model,
            )

        if _use_db and not MIRROR_MODE:
            packages, total = await _db_packages.get_bundles(
                platform=platform,
                release=db_release,
                search=q,
                include_yanked=include_yanked,
                limit=limit,
                offset=offset,
                recipe_version=recipe_version,
                arch=arch,
                build_type=build_type,
                link=link,
                org_slug=org,
                caller_token_name=(caller.name if caller else ""),
                relevance=True,
                sort=order,
            )
            if release == "live":
                packages = [p for p in packages if not p.release_tag]
                total = len(packages)
            # Tag filter is applied post-fetch; we cannot filter at the SQL
            # level without pulling tags into a separate table, so we cap by
            # a slightly larger scan when a tag filter is present.
            if tag:
                # Re-query without pagination for tag filtering to be exact
                more, _ = await _db_packages.get_bundles(
                    platform=platform,
                    release=db_release,
                    search=q,
                    include_yanked=include_yanked,
                    limit=10_000,
                    offset=0,
                    recipe_version=recipe_version,
                    arch=arch,
                    build_type=build_type,
                    link=link,
                    org_slug=org,
                    caller_token_name=(caller.name if caller else ""),
                    relevance=True,
                    sort=order,
                )
                more = _apply_tag_filter(more)
                total = len(more)
                packages = more[offset : offset + limit]

            facets_model = SearchFacets()
            package_count = 0
            total_size_bytes = 0
            if include_facets:
                (
                    raw_facets,
                    total_bundles,
                    distinct_names,
                    total_size,
                ) = await _db_packages.get_search_facets(
                    platform=platform,
                    release=db_release,
                    search=q,
                    include_yanked=include_yanked,
                    recipe_version=recipe_version,
                    arch=arch,
                    build_type=build_type,
                    link=link,
                    org_slug=org,
                    caller_token_name=(caller.name if caller else ""),
                )
                if release == "live" or tag:
                    # Facets from get_search_facets don't know about 'live'
                    # or the tag post-filter; skip counts and rely on total
                    # from the tag-filtered path above.
                    package_count = len({p.name for p in packages})
                    total_size_bytes = sum(p.size_bytes for p in packages)
                else:
                    package_count = distinct_names
                    total = total_bundles
                    total_size_bytes = total_size
                facets_model = _facets_model(raw_facets)
            else:
                package_count = len({p.name for p in packages})
                total_size_bytes = sum(p.size_bytes for p in packages)

            return SearchResponse(
                total=total,
                package_count=package_count,
                total_size_bytes=total_size_bytes,
                packages=packages,
                sort=sort_echo,
                limit=limit,
                offset=offset,
                query=q,
                facets=facets_model,
            )

        # ── Local / non-DB path (mirror or file-catalog mode) ──────────
        state = _get_state()
        bundles = list(state.index.get("bundles", []))
        if not include_yanked:
            bundles = [b for b in bundles if not b.get("yanked", False)]
        # noarch bundles (platform=any/arch=noarch) are valid on every host.
        from cvcpkg.platform import arch_matches, config_matches, link_matches, platform_matches

        if platform:
            bundles = [b for b in bundles if platform_matches(b.get("platform", ""), platform)]
        if arch:
            bundles = [b for b in bundles if arch_matches(b.get("arch", ""), arch)]
        if build_type:
            bundles = [b for b in bundles if config_matches(b.get("build_type", ""), build_type)]
        if link:
            bundles = [b for b in bundles if link_matches(b.get("link", ""), link)]
        if recipe_version:
            bundles = [b for b in bundles if b.get("recipe_version") == recipe_version]
        if org:
            bundles = [b for b in bundles if b.get("org") == org]
        if release == "live":
            bundles = [b for b in bundles if not b.get("release_tag")]
        elif release:
            bundles = [b for b in bundles if b.get("release_tag") == release]
        if tag:
            needle = tag.strip().lower()
            bundles = [
                b
                for b in bundles
                if needle
                in {t.strip().lower() for t in (b.get("tags") or "").split(",") if t.strip()}
            ]
        if q:
            bundles = _local_search_filter(bundles, q)
        if q or by_package:
            bundles = _local_rank_bundles(bundles, q)
        if order is not None and not by_package:
            # Stable: rows that tie on the key keep the order above, and then
            # their place in the index.
            bundles = sort_bundles(bundles, order)

        total = len(bundles)
        package_count = len({b.get("name", "") for b in bundles})
        total_size_bytes = sum(int(b.get("size_bytes") or 0) for b in bundles)
        packages: list[PackageInfo] = []
        groups: list[SearchPackageGroup] = []
        if by_package:
            by_key: dict[tuple[str, str], list[dict]] = {}
            for b in bundles:
                by_key.setdefault((b.get("org") or "", b.get("name") or ""), []).append(b)
            package_count = len(by_key)
            summaries: dict[tuple[str, str], dict] = {}

            def _summary(key: tuple[str, str]) -> dict:
                if key not in summaries:
                    summaries[key] = summarize_group(key[1], key[0], by_key[key])
                return summaries[key]

            ordered = list(by_key) if order is None else sort_groups(by_key, _summary, order)
            page_keys = ordered[offset : offset + limit] if limit else []
            groups = [SearchPackageGroup(**_summary(key)) for key in page_keys]
        else:
            page = bundles[offset : offset + limit] if limit else []
            packages = [_index_package_info(b) for b in page]

        facets_model = SearchFacets()
        if include_facets:
            facets_model = _facets_model(_local_compute_facets(bundles))

        return SearchResponse(
            total=total,
            package_count=package_count,
            total_size_bytes=total_size_bytes,
            packages=packages,
            groups=groups,
            group=group,
            sort=sort_echo,
            limit=limit,
            offset=offset,
            query=q,
            facets=facets_model,
        )

    @app.get("/v1/packages/{name}", response_model=PackageListResponse, tags=["packages"])
    async def get_package(
        name: str,
        org: str = Query("", description="Filter by organization slug"),
        include_yanked: bool = Query(False, description="Include yanked packages in results"),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        # Mirror mode: serve from the sync-maintained index, like /v1/packages.
        if _use_db and not MIRROR_MODE:
            packages, total = await _db_packages.get_bundles(
                name=name,
                org_slug=org,
                include_yanked=include_yanked,
                caller_token_name=(caller.name if caller else ""),
            )
            return PackageListResponse(total=total, packages=packages)
        state = _get_state()
        bundles = [b for b in state.index.get("bundles", []) if b.get("name") == name]
        if not include_yanked:
            bundles = [b for b in bundles if not b.get("yanked", False)]
        # Newest version first, like the DB path: the package page shows the
        # first bundle of each platform/arch/config as its latest revision.
        from cvcpkg.semver import version_sort_key

        bundles.sort(key=lambda b: version_sort_key(b.get("version", "")), reverse=True)
        packages = [_index_package_info(b) for b in bundles]
        return PackageListResponse(total=len(packages), packages=packages)

    def _index_package_info(b: dict, published_by_email: str | None = None) -> PackageInfo:
        """A ``state.index`` bundle dict as a PackageInfo (YAML / mirror backends).

        Every field the bundle carries, as the DB backend's rows do: /v1/packages,
        /v1/packages/{name}, /latest and /v1/search all build their rows here, so the
        backends answer alike.  *published_by_email* overrides the bundle's own.
        """
        return PackageInfo(
            name=b["name"],
            version=b["version"],
            platform=b.get("platform", ""),
            arch=b.get("arch", ""),
            build_type=b.get("build_type", ""),
            link=b.get("link", ""),
            sha256=b.get("sha256", ""),
            size_bytes=b.get("size_bytes", 0),
            archive_url=b.get("archive_url", ""),
            published_at=b.get("published_at", "1970-01-01T00:00:00+00:00"),
            yanked=b.get("yanked", False),
            published_by=b.get("published_by", ""),
            published_by_email=(
                b.get("published_by_email", "")
                if published_by_email is None
                else published_by_email
            ),
            org=b.get("org", ""),
            release_tag=b.get("release_tag", ""),
            recipe_version=b.get("recipe_version", ""),
            description=b.get("description", ""),
            homepage=b.get("homepage", ""),
            license=b.get("license", ""),
            maintainer=b.get("maintainer", ""),
            tags=b.get("tags", ""),
            signature=b.get("signature", ""),
            key_fingerprint=b.get("key_fingerprint", ""),
            required_deps=b.get("required_deps") or [],
            provides=b.get("provides") or [],
            requires_capabilities=b.get("requires_capabilities") or [],
            conflicts=b.get("conflicts") or [],
        )

    @app.get("/v1/packages/{name}/latest", response_model=PackageInfo, tags=["packages"])
    async def get_latest_package(
        name: str,
        platform: str = Query("", description="Target platform, e.g. 'linux'"),
        arch: str = Query("", description="Target architecture, e.g. 'x86_64'"),
        build_type: str = Query("release", description="Build type"),
        link: str = Query("", description="Link mode; empty matches any"),
        version: str = Query(
            "",
            description=(
                "Version constraint: '2.3.0' (any +cvc.N of it), '2.3.0+cvc.2', "
                "or a range like '>=2.2,<3'.  Empty means the newest stable "
                "version (pre-releases such as 2.3.0-rc.1 are skipped)."
            ),
        ),
        org: str = Query(
            "",
            description="Organization slug.  Empty means the official (unscoped) package.",
        ),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """The newest non-yanked bundle of *name* matching the filters; 404 if none.

        This is what ``/install.sh`` and ``/install.ps1`` ask for (name
        ``cvcpkg``), so they install this deployment's own build.  "Newest" is
        ``semver.version_sort_key`` -- not publish time, since a rebuild of an
        older revision lands after the newer one, and not a client-side sort,
        since the installers have no comparator that agrees with it on every
        shell they run under.

        Unlike ``/v1/packages/{name}``, an empty ``org`` means the unscoped
        package, not "any org": choosing ONE winner across orgs would let any
        org that publishes a same-named package at a higher version take over
        the answer, and the installers execute what this returns.
        """
        from cvcpkg.semver import Version, parse_range, satisfies, version_sort_key

        if version:
            try:
                parse_range(version)
            except ValueError as exc:
                raise HTTPException(422, f"invalid version constraint {version!r}: {exc}") from exc

        if _use_db and not MIRROR_MODE:
            candidates, _total = await _db_packages.get_bundles(
                name=name,
                platform=platform,
                arch=arch,
                build_type=build_type,
                link=link,
                org_slug=org,
                caller_token_name=(caller.name if caller else ""),
            )
        else:
            candidates = [
                _index_package_info(b)
                for b in _get_state().index.get("bundles", [])
                if b.get("name") == name
                and not b.get("yanked", False)
                and (not platform or b.get("platform", "") == platform)
                and (not arch or b.get("arch", "") == arch)
                and (not build_type or b.get("build_type", "") == build_type)
                and (not link or b.get("link", "") == link)
            ]
        # get_bundles treats an empty org_slug as "no filter"; here it is a value.
        candidates = [p for p in candidates if (p.org or "") == org]

        def _matches(v: str) -> bool:
            try:
                if version:
                    return satisfies(v, version)
                # Unpinned: stable only, as GitHub's "latest" skips -rc tags.
                return not Version.parse(v).pre
            except ValueError:  # unparseable: cannot match a pin; still stable-ish
                return not version

        candidates = [p for p in candidates if _matches(p.version)]
        if not candidates:
            want = " ".join(x for x in (platform, arch, build_type, link) if x)
            raise HTTPException(
                404,
                f"no {name}{' ' + version if version else ''} published"
                f"{' for ' + want if want else ''}",
            )
        return max(candidates, key=lambda p: version_sort_key(p.version))

    # ── Cache status probe ──────────────────────────────────

    @app.get(
        "/v1/cache/status",
        response_model=CacheStatusResponse,
        tags=["cache"],
    )
    async def cache_status(
        name: str = Query(..., description="Component name"),
        chain_hash: str = Query(..., description="Chain hash (recipe version)"),
        platform: str = Query(..., description="Target platform"),
        arch: str = Query("", description="Architecture"),
        build_type: str = Query("", description="Build type (release/debug)"),
        link: str = Query("", description="Link mode (shared/static)"),
        org: str = Query("", description="Organization slug"),
        authorization: str | None = Header(None),
    ):
        miss = CacheStatusResponse(hit=False)

        # Private-org ACL: require auth + membership
        if org and _use_db and _db_orgs is not None:
            org_info = await _db_orgs.get(org)
            if org_info is None:
                return miss
            if org_info.is_private:
                actor = await optional_token(authorization)
                if actor is None or not await _db_orgs.is_member(org, actor.name):
                    raise HTTPException(403, f"authentication required for private org '{org}'")

        if _use_db:
            packages, _total = await _db_packages.get_bundles(
                name=name,
                platform=platform,
                recipe_version=chain_hash,
                arch=arch,
                build_type=build_type,
                link=link,
                org_slug=org,
                release="",
                search="",
                include_yanked=False,
                limit=1,
                offset=0,
            )
            if packages:
                p = packages[0]
                return CacheStatusResponse(
                    hit=True,
                    name=p.name,
                    version=p.version,
                    chain_hash=chain_hash,
                    platform=p.platform,
                    arch=p.arch,
                    build_type=p.build_type,
                    link=p.link,
                    archive_url=p.archive_url,
                    sha256=p.sha256,
                    size_bytes=p.size_bytes,
                    org=p.org,
                    published_at=p.published_at,
                )
            return miss

        # YAML / in-memory path
        state = _get_state()
        for b in state.index.get("bundles", []):
            if b.get("yanked", False):
                continue
            if b.get("name") != name or b.get("platform") != platform:
                continue
            if b.get("recipe_version") != chain_hash:
                continue
            if arch and b.get("arch") != arch:
                continue
            if build_type and b.get("build_type") != build_type:
                continue
            if link and b.get("link") != link:
                continue
            if org and b.get("org") != org:
                continue
            return CacheStatusResponse(
                hit=True,
                name=b["name"],
                version=b["version"],
                chain_hash=chain_hash,
                platform=b.get("platform", ""),
                arch=b.get("arch", ""),
                build_type=b.get("build_type", ""),
                link=b.get("link", ""),
                archive_url=b.get("archive_url", ""),
                sha256=b.get("sha256", ""),
                size_bytes=b.get("size_bytes", 0),
                org=b.get("org", ""),
                published_at=b.get("published_at"),
            )
        return miss

    # ── Cache listing, stats & GC ──────────────────────────────

    @app.get("/v1/cache", response_model=PackageListResponse, tags=["cache"])
    async def list_cache_entries(
        name: str = Query("", description="Filter by component name"),
        platform: str = Query("", description="Filter by platform"),
        arch: str = Query("", description="Filter by architecture"),
        older_than: str = Query(
            "",
            description="Age filter, e.g. '14d' for 14 days",
        ),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """List non-release cache entries (packages with empty release_tag)."""
        if _use_db:
            packages, total = await _db_packages.get_bundles(
                name=name,
                platform=platform,
                arch=arch,
                release="",
                include_yanked=False,
                limit=limit,
                offset=offset,
                caller_token_name=(None if actor.role == TokenRole.admin else actor.name),
            )
            # get_bundles with release="" returns ALL; filter to empty release_tag
            packages = [p for p in packages if not p.release_tag]
            total = len(packages)
        else:
            state = _get_state()
            bundles = state.index.get("bundles", [])
            bundles = [b for b in bundles if not b.get("yanked") and not b.get("release_tag")]
            if name:
                bundles = [b for b in bundles if b.get("name") == name]
            if platform:
                bundles = [b for b in bundles if b.get("platform") == platform]
            if arch:
                bundles = [b for b in bundles if b.get("arch") == arch]
            total = len(bundles)
            page = bundles[offset : offset + limit]
            packages = [
                PackageInfo(
                    name=b["name"],
                    version=b["version"],
                    platform=b.get("platform", ""),
                    arch=b.get("arch", ""),
                    build_type=b.get("build_type", ""),
                    link=b.get("link", ""),
                    sha256=b.get("sha256", ""),
                    size_bytes=b.get("size_bytes", 0),
                    archive_url=b.get("archive_url", ""),
                    published_at=b.get("published_at", "1970-01-01T00:00:00+00:00"),
                    org=b.get("org", ""),
                )
                for b in page
            ]
        return PackageListResponse(total=total, packages=packages)

    @app.delete("/v1/cache", tags=["cache"])
    async def delete_cache_entries(
        request: Request,
        older_than: str = Query(
            "",
            description="Delete entries older than this duration (e.g. '14d')",
        ),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Bulk-purge non-release cache entries (admin-only).

        Use ``older_than`` to restrict deletion by age.  Without a filter
        every non-release package is removed except the newest bundle of each
        coordinate (``gc_by_storage(0)``).  Archives and tombstones go with
        the rows, as in ``POST /v1/cache/gc``.
        """
        if not _use_db:
            raise HTTPException(501, "Bulk cache deletion requires database backend")

        state = _get_state()
        secs = _parse_duration(older_than) if older_than else None
        deleted: list[dict] = []
        async with _audit_txn(
            AuditAction.cache_gc,
            actor.name,
            "cache",
        ) as ac:
            if secs is not None:
                deleted = await _db_packages.gc_by_age(
                    secs, storage_uri=state.storage_uri, removed_by=actor.name
                )
            else:
                deleted = await _db_packages.gc_by_storage(
                    0, storage_uri=state.storage_uri, removed_by=actor.name
                )
            await _release_org_storage(deleted)
            ac.detail = f"bulk_delete deleted={len(deleted)} older_than={older_than!r}"
        await emit_package_events("package.deleted", deleted, actor=actor.name, reason="gc")
        return {"deleted_count": len(deleted), "deleted": deleted}

    @app.get("/v1/cache/stats", tags=["cache"])
    async def cache_stats(
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Return storage statistics: total, per-org, and package counts."""
        if not _use_db:
            # YAML backend — simple stats
            state = _get_state()
            bundles = [b for b in state.index.get("bundles", []) if not b.get("yanked")]
            total_bytes = sum(b.get("size_bytes", 0) for b in bundles)
            return {
                "total_packages": len(bundles),
                "total_size_bytes": total_bytes,
                "orgs": {},
            }
        result = await _db_packages.cache_stats()
        # Redact the per-org breakdown for non-admins: the full map would expose
        # every org's name + storage, including private orgs. Members keep their
        # own orgs; admins see all.
        if actor.role != TokenRole.admin and isinstance(result, dict) and _db_orgs is not None:
            member = await _db_orgs.member_org_slugs(actor.name)
            orgs = result.get("orgs")
            if isinstance(orgs, dict):
                result = {**result, "orgs": {k: v for k, v in orgs.items() if k in member}}
        return result

    @app.post("/v1/cache/gc", tags=["cache"])
    async def cache_gc(
        request: Request,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Run garbage collection on cached packages (admin-only).

        Accepts a JSON body with one or more of:
        - ``max_age_seconds``: delete non-release packages older than this
        - ``max_storage_bytes``: evict oldest non-release packages to fit,
          never the newest bundle of a coordinate (name, platform, arch,
          build type, link, org)
        - ``valid_chain_hashes``: list of current chain hashes; entries
          whose ``recipe_version`` is not in this set are stale and removed
        and optionally ``dry_run: true`` to get the list without deleting.

        Each evicted bundle loses its row and its archive, and gets a
        tombstone (reason ``gc``), so its download answers 410.
        """
        if not _use_db:
            raise HTTPException(501, "GC requires database backend")

        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "body must be a JSON object")

        # Validate everything before deleting anything: a 422 raised after an
        # earlier rule ran would roll its rows back but not its archives.
        age: float | None = None
        cap: int | None = None
        hashes: list | None = None
        if "max_age_seconds" in body:
            age = float(body["max_age_seconds"])
            if age <= 0:
                raise HTTPException(422, "max_age_seconds must be > 0")
        if "max_storage_bytes" in body:
            cap = int(body["max_storage_bytes"])
            if cap < 0:
                raise HTTPException(422, "max_storage_bytes must be >= 0")
        if "valid_chain_hashes" in body:
            hashes = body["valid_chain_hashes"]
            if not isinstance(hashes, list):
                raise HTTPException(422, "valid_chain_hashes must be a list of strings")
        if age is None and cap is None and hashes is None:
            raise HTTPException(
                422, "specify max_age_seconds, max_storage_bytes, and/or valid_chain_hashes"
            )
        dry_run = body.get("dry_run", False)
        if not isinstance(dry_run, bool):
            raise HTTPException(422, "dry_run must be a boolean")

        state = _get_state()
        rules = dict(
            max_age_seconds=age,
            max_storage_bytes=cap,
            valid_chain_hashes=hashes,
            storage_uri=state.storage_uri,
            removed_by=actor.name,
        )
        if dry_run:
            deleted = await _db_packages.gc(dry_run=True, **rules)
        else:
            async with _audit_txn(
                AuditAction.cache_gc,
                actor.name,
                "cache",
            ) as ac:
                deleted = await _db_packages.gc(**rules)
                await _release_org_storage(deleted)
                params = {k: v for k, v in body.items() if k != "valid_chain_hashes"}
                if hashes is not None:
                    params["valid_chain_hashes"] = f"<{len(hashes)} hashes>"
                archives = sum(1 for d in deleted if d["archive_deleted"])
                ac.detail = f"deleted={len(deleted)} archives_deleted={archives} params={params}"
            await emit_package_events("package.deleted", deleted, actor=actor.name, reason="gc")
        return {
            "dry_run": dry_run,
            "deleted_count": len(deleted),
            "deleted_bytes": sum(d["size_bytes"] for d in deleted),
            "deleted": deleted,
        }

    # ── Download (read) ─────────────────────────────────────

    async def _archive_is_visible(caller: TokenRecord | None, safe_name: str) -> bool:
        """True if *caller* may download the archive *safe_name*. Private-org
        archives require admin or membership; public/base archives are open.
        Resolves via a direct, unbounded, yank-inclusive query (no truncation)."""
        if not (_use_db and _db_packages is not None and _db_orgs is not None):
            return True
        org = await _db_packages.get_archive_org(safe_name)
        if not org:  # None (no package row) or "" (public namespace)
            return True
        org_info = await _db_orgs.get(org)
        if org_info is None or not org_info.is_private:
            return True
        return caller is not None and (
            caller.role == TokenRole.admin or await _db_orgs.is_member(org, caller.name)
        )

    async def _archive_cache_headers(caller: TokenRecord | None, safe_name: str) -> dict[str, str]:
        """A download's cache headers: its sha256 as a strong ETag, revalidated each time.

        Not ``immutable``.  A name keeps its bytes for as long as a row has it,
        yanked rows included (a publish that would reuse it gets a sha-qualified
        name), but a nuke deletes the rows, and a later publish of the variant
        can store new bytes under the name.  A client holding the old bytes for
        a year would keep the nuked build.  Revalidating costs a bodiless 304;
        the bytes still cross the wire once.
        """
        headers = {"Cache-Control": "private, no-cache" if caller else "no-cache"}
        if _use_db and _db_packages is not None:
            sha256 = await _db_packages.get_archive_sha256(safe_name)
            if sha256:
                headers["ETag"] = f'"{sha256}"'
        return headers

    @app.head("/v1/download/{filename}", tags=["packages"])
    async def head_download_archive(
        filename: str,
        request: Request,
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """HEAD support so clients can check size before downloading."""
        state = _get_state()
        safe_name = Path(filename).name
        # Mirror GET's verdict: a client that probes with HEAD before fetching
        # must not be told 200 for something GET will refuse with 410.
        if _use_db and _db_packages is not None:
            ts = await _db_packages.get_tombstone_by_filename(safe_name)
            if ts is not None and await _db_packages.get_archive_is_yanked(safe_name) is not False:
                when = str(ts.get("nuked_at", ""))[:10]
                raise HTTPException(
                    410,
                    f"{ts['name']}=={ts['version']} was nuked "
                    f"({ts['reason']}) on {when}; the archive is gone.",
                )
        if not archive_store.exists(state.storage_uri, safe_name):
            raise HTTPException(404, f"archive not found: {safe_name}")
        if not await _archive_is_visible(caller, safe_name):
            raise HTTPException(404, f"archive not found: {safe_name}")
        cache = await _archive_cache_headers(caller, safe_name)
        tag = cache.get("ETag")
        if tag and etag_matches(request.headers.get("if-none-match", ""), tag):
            return Response(status_code=304, headers=cache)
        headers = {"Content-Type": "application/octet-stream", **cache}
        archive_size = archive_store.size(state.storage_uri, safe_name)
        if archive_size >= 0:
            headers["Content-Length"] = str(archive_size)
        return Response(status_code=200, headers=headers)

    @app.get("/v1/download/{filename}", tags=["packages"])
    async def download_archive(
        filename: str,
        request: Request,
        caller: TokenRecord | None = Depends(optional_token),
    ):
        state = _get_state()
        # Sanitise filename to prevent path traversal
        safe_name = Path(filename).name
        # Resolve the archive through the configured storage backend: a local
        # file for file:// (served straight from disk), or a streamed object
        # for a remote backend (s3://…) after a storage migration.
        # A nuked/purged archive gets 410 Gone (with why + when), not a bare
        # 404 -- a consumer that pinned it should learn it was retired, not
        # that it never existed.
        #
        # This is checked even when the bytes are still on disk.  A local nuke
        # deletes them outright, but a nuke inherited from upstream deliberately
        # leaves them to the ordinary yank-retention GC -- so gating the lookup
        # on absence let a mirror keep serving a bundle its upstream had nuked,
        # which is precisely what upstream authority is supposed to prevent.
        if _use_db and _db_packages is not None:
            ts = await _db_packages.get_tombstone_by_filename(safe_name)
            if ts is not None:
                # Unless the variant has since been published again: a live,
                # un-yanked row means this is a new incarnation and the old
                # tombstone no longer describes what is being served.
                yanked = await _db_packages.get_archive_is_yanked(safe_name)
                if yanked is not False:
                    when = str(ts.get("nuked_at", ""))[:10]
                    raise HTTPException(
                        410,
                        f"{ts['name']}=={ts['version']} was nuked "
                        f"({ts['reason']}) on {when}; the archive is gone.",
                    )
        if not archive_store.exists(state.storage_uri, safe_name):
            raise HTTPException(404, f"archive not found: {safe_name}")
        archive_size = archive_store.size(state.storage_uri, safe_name)

        # Enforce org visibility on the archive: a PRIVATE org's archive is
        # downloadable only by a member (or admin). Resolve the archive to its
        # package row, then gate on membership. 404 (not 403) so the endpoint
        # never confirms a private archive's existence to an outsider.
        if not await _archive_is_visible(caller, safe_name):
            raise HTTPException(404, f"archive not found: {safe_name}")

        # A client that holds these bytes (its If-None-Match names the sha256)
        # gets a bodiless 304, and it is not counted as a download.
        cache = await _archive_cache_headers(caller, safe_name)
        tag = cache.get("ETag")
        if tag and etag_matches(request.headers.get("if-none-match", ""), tag):
            return Response(status_code=304, headers=cache)

        # Record download event for analytics
        if _use_db and _db_downloads is not None:
            # Resolve the file to its package row by exact archive name, yanked
            # rows included.  This used to scan the first 1,000 live rows of
            # get_bundles, which recorded every yanked bundle (and every live one
            # past row 1,000) with no version: 80% of cvcpkg.org's events in
            # Oct 2026.  The filename is parsed only when no row has the file.
            coords = None
            if _db_packages is not None:
                coords = await _db_packages.get_archive_coords(safe_name)
            if coords is None:
                coords = _archive_coords_from_name(safe_name)
            pkg_name = coords["name"]
            pkg_version = coords["version"]
            pkg_platform = coords["platform"]
            pkg_arch = coords["arch"]

            # Privacy: store a salted hash of the client address — never the
            # plain IP.  Salt = the server's token HMAC key (stable across
            # restarts so aggregates stay consistent, but the address is not
            # recoverable without the server secret).
            client_ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
            if not client_ip and request.client:
                client_ip = request.client.host or ""
            ip_hash = ""
            if client_ip:
                salt = getattr(getattr(state, "tokens", None), "_hmac_key", b"") or b"cvcpkg"
                ip_hash = hashlib.sha256(salt + client_ip.encode()).hexdigest()

            user_agent = request.headers.get("user-agent", "")
            # cvcpkg clients identify via X-Cvcpkg-Version or a
            # "cvcpkg/x.y.z" User-Agent prefix.
            cvcpkg_version = request.headers.get("x-cvcpkg-version", "")
            if not cvcpkg_version and user_agent.startswith("cvcpkg/"):
                cvcpkg_version = user_agent.split(" ", 1)[0].removeprefix("cvcpkg/")

            await _db_downloads.record(
                pkg_name,
                pkg_version,
                pkg_platform,
                arch=pkg_arch,
                client_ip_hash=ip_hash,
                user_agent=user_agent,
                cvcpkg_version=cvcpkg_version,
                bytes_sent=archive_size,
            )

        def _stream():
            # 1 MiB chunks: each chunk is a thread-pool hop plus a socket write on the one
            # worker, and at 64 KiB that overhead was a third of a download burst's CPU.
            with archive_store.open_stream(state.storage_uri, safe_name) as f:
                while chunk := f.read(1 << 20):
                    yield chunk

        headers = {"Content-Disposition": f'attachment; filename="{safe_name}"', **cache}
        if archive_size >= 0:
            headers["Content-Length"] = str(archive_size)
        return StreamingResponse(
            _stream(),
            media_type="application/octet-stream",
            headers=headers,
        )

    # ── Publish (write) ─────────────────────────────────────

    @app.post("/v1/publish", response_model=PublishResponse, tags=["publish"])
    async def publish(
        request: Request,
        file: UploadFile,
        name: str = Query(..., description="Component name"),
        version: str = Query(..., description="Component version"),
        platform: str = Query("", description="Target platform"),
        arch: str = Query("", description="Target architecture"),
        build_type: str = Query("release"),
        link: str = Query("shared"),
        signature: str = Query("", description="Base64url Ed25519 signature"),
        key_fingerprint: str = Query("", description="SHA-256 fingerprint of signing key"),
        release_tag: str = Query(
            "",
            description=(
                "cvcpkg release tag (e.g. 'v1.3.0').  Leave empty for live/updated builds."
            ),
        ),
        recipe_version: str = Query(
            "",
            description=("Recipe revision that produced this build (commit SHA or recipe hash)."),
        ),
        description: str = Query("", description="Short description of the component"),
        homepage: str = Query("", description="Upstream project homepage URL"),
        pkg_license: str = Query("", alias="license", description="SPDX license identifier"),
        maintainer: str = Query("", description="Package maintainer"),
        pkg_tags: str = Query("", alias="tags", description="Comma-separated tags"),
        org: str = Query(
            "",
            description="Organization slug. Empty for official/public packages.",
        ),
        required_deps: str = Query(
            "[]",
            description="JSON-encoded list of runtime dependency dicts [{name, version}, ...]",
        ),
        provides: str = Query(
            "[]",
            description="JSON-encoded list of virtual slot names this package fills",
        ),
        requires_capabilities: str = Query(
            "[]",
            description="JSON-encoded list of host capabilities the bundle needs, e.g. ['cuda']",
        ),
        conflicts: str = Query(
            "[]",
            description="JSON-encoded list of packages this one may not share a prefix with",
        ),
        required_deps_form: str | None = Form(
            None,
            alias="required_deps",
            description="required_deps as a multipart field; wins over the query parameter",
        ),
        provides_form: str | None = Form(
            None,
            alias="provides",
            description="provides as a multipart field; wins over the query parameter",
        ),
        requires_capabilities_form: str | None = Form(
            None,
            alias="requires_capabilities",
            description=(
                "requires_capabilities as a multipart field; wins over the query parameter"
            ),
        ),
        conflicts_form: str | None = Form(
            None,
            alias="conflicts",
            description="conflicts as a multipart field; wins over the query parameter",
        ),
        actor: TokenRecord = Depends(
            require_role(TokenRole.publisher, TokenRole.admin, allow_grace=True)
        ),
    ):
        if MIRROR_MODE:
            raise HTTPException(
                403,
                "this server is running in mirror mode and does not accept publishes",
            )
        required_deps = _json_list_param("required_deps", required_deps, required_deps_form)
        provides = _json_list_param("provides", provides, provides_form)
        requires_capabilities = _capability_list_param(
            requires_capabilities, requires_capabilities_form
        )
        conflicts = _conflicts_list_param(conflicts, conflicts_form)
        edge_warning = _edge_public_publish_warning(org)
        if edge_warning:
            logger.warning("publish %s==%s (public): %s", name, version, edge_warning)
        _reject_noncanonical_platform_arch(platform, arch)
        build_type, link = _neutral_variant(platform, arch, build_type, link)
        _reject_overlong_package_fields(
            name=name,
            version=version,
            build_type=build_type,
            link=link,
            key_fingerprint=key_fingerprint,
            release_tag=release_tag,
            recipe_version=recipe_version,
            homepage=homepage,
            license=pkg_license,
            maintainer=maintainer,
            org_slug=org,
        )
        _check_rate_limit(request)
        state = _get_state()

        # Validate org slug format
        if org:
            from cvcpkg.server.models import validate_org_slug

            err = validate_org_slug(org)
            if err:
                raise HTTPException(422, err)

        blocked = await _not_redistributable({name}, org)
        if blocked:
            raise HTTPException(403, _not_redistributable_detail(blocked))

        # Validate org membership and storage limit if publishing to an org
        if org and _use_db and _db_orgs is not None:
            org_info = await _db_orgs.get(org)
            if org_info is None:
                raise HTTPException(404, f"organization '{org}' not found")
            if not await _db_orgs.is_member(org, actor.name):
                raise HTTPException(403, f"you are not a member of organization '{org}'")

        # Auto-create stub tag rows before the duplicate check so tags
        # are populated even when the package already exists.
        if _use_db and pkg_tags and _db_tags is not None:
            await _db_tags.ensure_tags(tags_csv=pkg_tags, org_slug=org, created_by=actor.name)

        # Check for duplicates
        if _use_db:
            if await _db_packages.check_duplicate(name, version, platform, arch, build_type, link):
                raise HTTPException(
                    409,
                    f"{name}=={version} ({platform}/{arch}/{build_type}/{link}) already published. "
                    "Publish a new revision, or ask an admin to nuke the existing bundle "
                    "first.",
                )
        else:
            for b in state.index.get("bundles", []):
                if (
                    b["name"] == name
                    and b["version"] == version
                    and b.get("platform") == platform
                    and b.get("arch") == arch
                    and b.get("build_type") == build_type
                    and b.get("link") == link
                ):
                    raise HTTPException(
                        409,
                        f"{name}=={version} ({platform}/{arch}/{build_type}"
                        f"/{link}) already published. "
                        "Publish a new revision, or ask an admin to nuke the "
                        "existing bundle first.",
                    )

        # Read and hash the upload — stream to disk to avoid holding
        # large archives in memory.
        h = hashlib.sha256()
        total_size = 0
        safe_filename = _safe_archive_filename(name, version, platform, arch, build_type, link)
        # Write to a temp file first.  It is committed to the storage backend
        # (archive_store.store) only AFTER the catalog row is written: the DB
        # unique index (or the file-backed dup check) is the arbiter between
        # racing duplicate publishes, and the loser must never touch the
        # stored archive.  Historically the rename happened before
        # add_package(), so a racing duplicate overwrote the winner's archive
        # and then 409'd — leaving the stored bytes different from the row's
        # sha256/size (7 catalog variants were corrupted this way in July 2026).
        fd, tmp_path_str = tempfile.mkstemp(dir=state.archives_dir(), suffix=".upload")
        tmp_path = Path(tmp_path_str)
        try:
            with os.fdopen(fd, "wb") as tmp_f:
                while True:
                    chunk = await file.read(1 << 16)  # 64 KiB chunks
                    if not chunk:
                        break
                    total_size += len(chunk)
                    if total_size > MAX_UPLOAD_BYTES:
                        raise HTTPException(
                            413,
                            f"upload exceeds maximum size of {MAX_UPLOAD_BYTES} bytes",
                        )
                    h.update(chunk)
                    tmp_f.write(chunk)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        sha256 = h.hexdigest()
        size_bytes = total_size

        # Update the index
        import datetime

        archive_url = f"/v1/download/{safe_filename}"

        if _use_db:
            # Check global cache storage limit
            global_cap = await _server_setting("global_cache_storage_limit_bytes")
            if global_cap > 0:
                total_used = await _db_packages.total_storage_bytes()
                if total_used + size_bytes > global_cap:
                    tmp_path.unlink(missing_ok=True)
                    raise HTTPException(413, "global cache storage limit exceeded")

            # Check org storage limit before registering
            if org and _db_orgs is not None:
                if not await _db_orgs.check_storage_limit(org, size_bytes):
                    tmp_path.unlink(missing_ok=True)
                    raise HTTPException(413, f"organization '{org}' storage limit exceeded")

            # Catalog row + org-storage stat + audit commit as one unit of
            # work.  The archive itself is a non-transactional side effect
            # and is materialized only AFTER that commit, so the DB row
            # stays the sole arbiter between racing duplicate publishes and
            # the loser never overwrites the winner's stored archive.
            async with _audit_txn(
                AuditAction.publish,
                actor.name,
                f"{name}=={version}",
                (
                    f"platform={platform} arch={arch}"
                    f" sha256={sha256} release={release_tag or 'live'}"
                    f" org={org or 'public'}"
                ),
            ):
                # Never the file another row stores.  Decided before the insert,
                # so the row's archive_url names the file, and inside the
                # transaction: its audit lock serializes this worker's
                # publishes, so a concurrent one's committed row is seen.
                stored_as = await _publish_archive_filename(safe_filename, sha256)
                if stored_as is None:
                    tmp_path.unlink(missing_ok=True)
                    raise HTTPException(
                        409,
                        f"{name}=={version} ({platform}/{arch}/{build_type}/{link}): "
                        f"{safe_filename} and its sha-qualified name are both other "
                        "packages' archives",
                    )
                safe_filename = stored_as
                archive_url = f"/v1/download/{safe_filename}"
                try:
                    await _db_packages.add_package(
                        name=name,
                        version=version,
                        platform=platform,
                        arch=arch,
                        build_type=build_type,
                        link=link,
                        sha256=sha256,
                        size_bytes=size_bytes,
                        archive_url=archive_url,
                        signature=signature,
                        key_fingerprint=key_fingerprint,
                        release_tag=release_tag,
                        recipe_version=recipe_version,
                        description=description,
                        homepage=homepage,
                        pkg_license=pkg_license,
                        maintainer=maintainer,
                        tags=pkg_tags,
                        org_slug=org,
                        published_by=actor.name,
                        required_deps=required_deps,
                        provides=provides,
                        requires_capabilities=requires_capabilities,
                        conflicts=conflicts,
                    )
                except ValueError as exc:
                    # Lost the race to a concurrent publish of the same
                    # variant — roll back, discard our temp; winner's
                    # archive stays.
                    tmp_path.unlink(missing_ok=True)
                    raise HTTPException(409, str(exc)) from exc

                # Track org storage usage in the same transaction.
                if org and _db_orgs is not None:
                    await _db_orgs.update_storage_used(org, size_bytes)

            # Row committed — this request owns the variant; materialize the
            # archive in the configured storage backend (a local move for
            # file://, an upload for a remote backend such as s3://).
            archive_store.store(state.storage_uri, safe_filename, tmp_path)
        else:
            bundle = {
                "name": name,
                "version": version,
                "platform": platform,
                "arch": arch,
                "build_type": build_type,
                "link": link,
                "sha256": sha256,
                "size_bytes": size_bytes,
                "archive_url": archive_url,
                "published_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "yanked": False,
                "signature": signature,
                "key_fingerprint": key_fingerprint,
                "release_tag": release_tag,
                "recipe_version": recipe_version,
                "description": description,
                "homepage": homepage,
                "license": pkg_license,
                "maintainer": maintainer,
                "tags": pkg_tags,
                "published_by": actor.name,
                "org": org,
                "required_deps": json.loads(required_deps),
                "provides": json.loads(provides),
                "requires_capabilities": json.loads(requires_capabilities),
                "conflicts": json.loads(conflicts),
            }
            async with _audit_txn(
                AuditAction.publish,
                actor.name,
                f"{name}=={version}",
                (
                    f"platform={platform} arch={arch}"
                    f" sha256={sha256} release={release_tag or 'live'}"
                ),
            ):
                state.index.setdefault("bundles", []).append(bundle)
                state.save_index()
                # YAML has no transaction, so materialize the archive INSIDE
                # the block: a store failure must skip the audit rather than
                # leave a publish entry claiming success with no archive
                # (the audit fires at block exit). The DB path stores after
                # commit because there the row is the race arbiter.
                archive_store.store(state.storage_uri, safe_filename, tmp_path)

        _metrics["publishes_total"] += 1
        _metrics["bytes_uploaded_total"] += size_bytes

        await emit_webhook_event(
            "package.published",
            {
                "name": name,
                "version": version,
                "platform": platform,
                "arch": arch,
                "org": org or "",
            },
            org_slug=org or "",
        )

        return PublishResponse(
            name=name,
            version=version,
            sha256=sha256,
            archive_url=archive_url,
            warning=edge_warning,
        )

    # ── Chunked / resumable upload ──────────────────────────

    @app.post("/v1/upload/init", tags=["upload"])
    async def upload_init(
        request: Request,
        name: str = Query(..., description="Component name"),
        version: str = Query(..., description="Component version"),
        platform: str = Query("", description="Target platform"),
        arch: str = Query("", description="Target architecture"),
        build_type: str = Query("release"),
        link: str = Query("shared"),
        total_size: int = Query(0, description="Total file size in bytes (0 = unknown)"),
        signature: str = Query(""),
        key_fingerprint: str = Query(""),
        release_tag: str = Query(""),
        recipe_version: str = Query(""),
        description: str = Query(""),
        homepage: str = Query(""),
        pkg_license: str = Query("", alias="license"),
        maintainer: str = Query(""),
        pkg_tags: str = Query("", alias="tags"),
        required_deps: str = Query("[]", description="JSON-encoded runtime deps"),
        provides: str = Query("[]", description="JSON-encoded virtual slot names"),
        requires_capabilities: str = Query(
            "[]", description="JSON-encoded host capabilities the bundle needs"
        ),
        conflicts: str = Query(
            "[]", description="JSON-encoded packages this one may not share a prefix with"
        ),
        org: str = Query(
            "",
            description="Organization slug. Empty for official/public packages.",
        ),
        metadata: UploadInitMetadata | None = Body(None),
        actor: TokenRecord = Depends(
            require_role(TokenRole.publisher, TokenRole.admin, allow_grace=True)
        ),
    ):
        """Initialise a chunked upload session.

        Returns an ``upload_id`` and recommended ``chunk_size``.
        Upload chunks with ``PATCH /v1/upload/{upload_id}``, then
        finalise with ``POST /v1/upload/{upload_id}/complete``.
        """
        if MIRROR_MODE:
            raise HTTPException(
                403,
                "this server is running in mirror mode and does not accept publishes",
            )
        required_deps = _json_list_param(
            "required_deps", required_deps, metadata.required_deps if metadata else None
        )
        provides = _json_list_param("provides", provides, metadata.provides if metadata else None)
        requires_capabilities = _capability_list_param(
            requires_capabilities, metadata.requires_capabilities if metadata else None
        )
        conflicts = _conflicts_list_param(conflicts, metadata.conflicts if metadata else None)
        # Strict-mode edges reject here (fail before the upload); non-strict
        # edges accept and surface the divergence warning at /complete.
        _edge_public_publish_warning(org)
        _reject_noncanonical_platform_arch(platform, arch)
        build_type, link = _neutral_variant(platform, arch, build_type, link)
        _reject_overlong_package_fields(
            name=name,
            version=version,
            build_type=build_type,
            link=link,
            key_fingerprint=key_fingerprint,
            release_tag=release_tag,
            recipe_version=recipe_version,
            homepage=homepage,
            license=pkg_license,
            maintainer=maintainer,
            org_slug=org,
        )
        if org:
            from cvcpkg.server.models import validate_org_slug

            err = validate_org_slug(org)
            if err:
                raise HTTPException(422, err)
            if _use_db and _db_orgs is not None:
                org_info = await _db_orgs.get(org)
                if org_info is None:
                    raise HTTPException(404, f"organization '{org}' not found")
                if not await _db_orgs.is_member(org, actor.name):
                    raise HTTPException(403, f"you are not a member of organization '{org}'")
        _check_rate_limit(request)
        _purge_expired_sessions()
        state = _get_state()

        if total_size > MAX_UPLOAD_BYTES:
            raise HTTPException(
                413, f"declared size {total_size} exceeds maximum {MAX_UPLOAD_BYTES} bytes"
            )

        # Auto-create stub tag rows before the duplicate check so tags
        # are populated even when the package already exists.
        if _use_db and pkg_tags and _db_tags is not None:
            await _db_tags.ensure_tags(tags_csv=pkg_tags, org_slug=org, created_by=actor.name)

        # Check for duplicates
        if _use_db:
            if await _db_packages.check_duplicate(name, version, platform, arch, build_type, link):
                raise HTTPException(
                    409,
                    f"{name}=={version} ({platform}/{arch}/{build_type}/{link}) already published.",
                )
        else:
            for b in state.index.get("bundles", []):
                if (
                    b["name"] == name
                    and b["version"] == version
                    and b.get("platform") == platform
                    and b.get("arch") == arch
                    and b.get("build_type") == build_type
                    and b.get("link") == link
                ):
                    raise HTTPException(
                        409,
                        f"{name}=={version} ({platform}/{arch}/{build_type}"
                        f"/{link}) already published.",
                    )

        upload_id = secrets.token_urlsafe(32)
        fd, tmp_path_str = tempfile.mkstemp(dir=state.archives_dir(), suffix=".chunk")
        os.close(fd)
        tmp_path = Path(tmp_path_str)

        _upload_sessions[upload_id] = UploadSession(
            upload_id=upload_id,
            name=name,
            version=version,
            platform=platform,
            arch=arch,
            build_type=build_type,
            link=link,
            signature=signature,
            key_fingerprint=key_fingerprint,
            release_tag=release_tag,
            recipe_version=recipe_version,
            description=description,
            homepage=homepage,
            pkg_license=pkg_license,
            maintainer=maintainer,
            tags=pkg_tags,
            required_deps=required_deps,
            provides=provides,
            requires_capabilities=requires_capabilities,
            conflicts=conflicts,
            actor_name=actor.name,
            temp_path=tmp_path,
            total_size=total_size,
            org=org,
        )

        return JSONResponse(
            {
                "upload_id": upload_id,
                "chunk_size": CHUNK_SIZE,
                "max_size": MAX_UPLOAD_BYTES,
                "expires_in": UPLOAD_SESSION_TTL,
            },
            status_code=201,
        )

    @app.get("/v1/upload/{upload_id}", tags=["upload"])
    async def upload_status(
        upload_id: str,
        _actor: TokenRecord = Depends(
            require_role(TokenRole.publisher, TokenRole.admin, allow_grace=True)
        ),
    ):
        """Return current status of a chunked upload (bytes received so far)."""
        session = _upload_sessions.get(upload_id)
        if not session:
            raise HTTPException(404, "upload session not found or expired")
        return {
            "upload_id": upload_id,
            "bytes_received": session.bytes_received,
            "total_size": session.total_size,
            "name": session.name,
            "version": session.version,
        }

    @app.patch("/v1/upload/{upload_id}", tags=["upload"])
    async def upload_chunk(
        upload_id: str,
        request: Request,
        actor: TokenRecord = Depends(
            require_role(TokenRole.publisher, TokenRole.admin, allow_grace=True)
        ),
    ):
        """Append a chunk to an in-progress upload.

        Send the raw chunk bytes as the request body
        (``Content-Type: application/octet-stream``).
        Include ``Content-Range: bytes {start}-{end}/{total}``
        for resume safety — the server verifies that ``start``
        matches ``bytes_received``.
        """
        session = _upload_sessions.get(upload_id)
        if not session:
            raise HTTPException(404, "upload session not found or expired")
        if session.actor_name != actor.name:
            raise HTTPException(403, "upload session belongs to a different actor")

        # Parse Content-Range if provided for resume verification
        content_range = request.headers.get("content-range", "")
        if content_range:
            # Format: bytes start-end/total
            try:
                range_spec = content_range.split(" ", 1)[1]  # drop "bytes"
                range_part, total_part = range_spec.split("/")
                range_start = int(range_part.split("-")[0])
            except (IndexError, ValueError) as exc:
                raise HTTPException(400, f"malformed Content-Range: {content_range}") from exc
            if range_start != session.bytes_received:
                raise HTTPException(
                    409,
                    f"offset mismatch: server has {session.bytes_received} bytes, "
                    f"chunk starts at {range_start}. Resume from {session.bytes_received}.",
                )

        # Stream chunk to disk
        chunk_bytes = 0
        with open(session.temp_path, "ab") as f:
            async for body_chunk in request.stream():
                chunk_bytes += len(body_chunk)
                if session.bytes_received + chunk_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        413,
                        f"upload would exceed maximum size of {MAX_UPLOAD_BYTES} bytes",
                    )
                session.hasher.update(body_chunk)
                f.write(body_chunk)

        session.bytes_received += chunk_bytes

        return {
            "upload_id": upload_id,
            "bytes_received": session.bytes_received,
            "total_size": session.total_size,
        }

    @app.post("/v1/upload/{upload_id}/complete", response_model=PublishResponse, tags=["upload"])
    async def upload_complete(
        upload_id: str,
        request: Request,
        expected_sha256: str = Query("", description="Expected SHA-256 for verification"),
        actor: TokenRecord = Depends(
            require_role(TokenRole.publisher, TokenRole.admin, allow_grace=True)
        ),
    ):
        """Finalise a chunked upload — verify integrity and register the package."""
        _check_rate_limit(request)
        session = _upload_sessions.get(upload_id)
        if not session:
            raise HTTPException(404, "upload session not found or expired")
        if session.actor_name != actor.name:
            raise HTTPException(403, "upload session belongs to a different actor")
        if session.bytes_received == 0:
            raise HTTPException(400, "no data uploaded")

        sha256 = session.hasher.hexdigest()
        if expected_sha256 and sha256 != expected_sha256:
            # Integrity mismatch — discard
            session.temp_path.unlink(missing_ok=True)
            _upload_sessions.pop(upload_id, None)
            raise HTTPException(
                422,
                f"SHA-256 mismatch: expected {expected_sha256}, got {sha256}",
            )

        state = _get_state()

        # Re-check for duplicates: another publish may have raced with this
        # session between /v1/upload/init and /v1/upload/{id}/complete. Without
        # this guard the temp→dest rename below silently clobbers the existing
        # archive on disk while the subsequent add_package() fails on the
        # unique index, leaving the DB sha256/size out of sync with disk.
        if _use_db:
            dup = await _db_packages.check_duplicate(
                session.name,
                session.version,
                session.platform,
                session.arch,
                session.build_type,
                session.link,
            )
        else:
            dup = any(
                b["name"] == session.name
                and b["version"] == session.version
                and b.get("platform") == session.platform
                and b.get("arch") == session.arch
                and b.get("build_type") == session.build_type
                and b.get("link") == session.link
                for b in state.index.get("bundles", [])
            )
        if dup:
            session.temp_path.unlink(missing_ok=True)
            _upload_sessions.pop(upload_id, None)
            raise HTTPException(
                409,
                f"{session.name}=={session.version} ({session.platform}/{session.arch}"
                f"/{session.build_type}/{session.link}) already published.",
            )

        # Build the safe filename.  The temp file is renamed onto the
        # destination only AFTER the catalog row is committed — the DB
        # unique index is the arbiter between racing duplicate publishes,
        # and the loser must never touch (or delete) the winner's archive.
        safe_filename = _safe_archive_filename(
            session.name,
            session.version,
            session.platform,
            session.arch,
            session.build_type,
            session.link,
        )
        dest = state.archives_dir() / safe_filename

        archive_url = f"/v1/download/{safe_filename}"
        size_bytes = session.bytes_received

        import datetime

        _publish_detail = (
            f"platform={session.platform} arch={session.arch} "
            f"sha256={sha256} release={session.release_tag or 'live'} chunked=yes"
        )
        _publish_target = f"{session.name}=={session.version}"
        if _use_db:
            # Enforce storage limits now that the real (assembled) size is
            # known — parity with /v1/publish.  The chunked path previously
            # skipped these, so large org uploads bypassed the org quota (and
            # the global cap) and went unaccounted in org storage usage.
            global_cap = await _server_setting("global_cache_storage_limit_bytes")
            if global_cap > 0:
                total_used = await _db_packages.total_storage_bytes()
                if total_used + size_bytes > global_cap:
                    session.temp_path.unlink(missing_ok=True)
                    _upload_sessions.pop(upload_id, None)
                    raise HTTPException(413, "global cache storage limit exceeded")
            if session.org and _db_orgs is not None:
                if not await _db_orgs.check_storage_limit(session.org, size_bytes):
                    session.temp_path.unlink(missing_ok=True)
                    _upload_sessions.pop(upload_id, None)
                    raise HTTPException(413, f"organization '{session.org}' storage limit exceeded")

            async with _audit_txn(
                AuditAction.publish, actor.name, _publish_target, _publish_detail
            ):
                # Never the file another row stores (as in /v1/publish).
                stored_as = await _publish_archive_filename(safe_filename, sha256)
                if stored_as is None:
                    session.temp_path.unlink(missing_ok=True)
                    _upload_sessions.pop(upload_id, None)
                    raise HTTPException(
                        409,
                        f"{session.name}=={session.version} ({session.platform}/"
                        f"{session.arch}/{session.build_type}/{session.link}): "
                        f"{safe_filename} and its sha-qualified name are both other "
                        "packages' archives",
                    )
                safe_filename = stored_as
                dest = state.archives_dir() / safe_filename
                archive_url = f"/v1/download/{safe_filename}"
                try:
                    await _db_packages.add_package(
                        name=session.name,
                        version=session.version,
                        platform=session.platform,
                        arch=session.arch,
                        build_type=session.build_type,
                        link=session.link,
                        sha256=sha256,
                        size_bytes=size_bytes,
                        archive_url=archive_url,
                        signature=session.signature,
                        key_fingerprint=session.key_fingerprint,
                        release_tag=session.release_tag,
                        recipe_version=session.recipe_version,
                        description=session.description,
                        homepage=session.homepage,
                        pkg_license=session.pkg_license,
                        maintainer=session.maintainer,
                        tags=session.tags,
                        org_slug=session.org,
                        published_by=actor.name,
                        required_deps=session.required_deps,
                        provides=session.provides,
                        requires_capabilities=session.requires_capabilities,
                        conflicts=session.conflicts,
                    )
                except ValueError as exc:
                    # Lost the race to a concurrent publish — roll back,
                    # discard our temp; the winner's archive stays untouched.
                    session.temp_path.unlink(missing_ok=True)
                    _upload_sessions.pop(upload_id, None)
                    raise HTTPException(409, str(exc)) from exc

                # Track org storage usage in the same transaction (parity with
                # /v1/publish).
                if session.org and _db_orgs is not None:
                    await _db_orgs.update_storage_used(session.org, size_bytes)

            # Row committed — materialize the archive at its final name.
            session.temp_path.replace(dest)  # overwrite-safe on Windows
        else:
            bundle = {
                "name": session.name,
                "version": session.version,
                "platform": session.platform,
                "arch": session.arch,
                "build_type": session.build_type,
                "link": session.link,
                "sha256": sha256,
                "size_bytes": size_bytes,
                "archive_url": archive_url,
                "published_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "yanked": False,
                "signature": session.signature,
                "key_fingerprint": session.key_fingerprint,
                "release_tag": session.release_tag,
                "recipe_version": session.recipe_version,
                "description": session.description,
                "homepage": session.homepage,
                "license": session.pkg_license,
                "maintainer": session.maintainer,
                "tags": session.tags,
                "published_by": actor.name,
                "org": session.org,
                "required_deps": json.loads(session.required_deps),
                "provides": json.loads(session.provides),
                "requires_capabilities": json.loads(session.requires_capabilities),
                "conflicts": json.loads(session.conflicts),
            }
            async with _audit_txn(
                AuditAction.publish, actor.name, _publish_target, _publish_detail
            ):
                state.index.setdefault("bundles", []).append(bundle)
                state.save_index()
                # YAML has no transaction: materialize the archive inside the
                # block so a failed move skips the audit (DB path replaces
                # after commit, where the row is the arbiter).
                session.temp_path.replace(dest)  # overwrite-safe on Windows

        _metrics["publishes_total"] += 1
        _metrics["bytes_uploaded_total"] += size_bytes
        _upload_sessions.pop(upload_id, None)

        await emit_webhook_event(
            "package.published",
            {
                "name": session.name,
                "version": session.version,
                "platform": session.platform,
                "arch": session.arch,
                "org": getattr(session, "org", "") or "",
            },
            # Scoped like the single-shot publish: without it an org's chunked
            # publish went to the GLOBAL webhooks (a private org's included)
            # and never to the org's own.
            org_slug=getattr(session, "org", "") or "",
        )

        edge_warning = _edge_public_publish_warning(getattr(session, "org", "") or "")
        if edge_warning:
            logger.warning(
                "publish %s==%s (public, chunked): %s",
                session.name,
                session.version,
                edge_warning,
            )

        return PublishResponse(
            name=session.name,
            version=session.version,
            sha256=sha256,
            archive_url=archive_url,
            warning=edge_warning,
        )

    @app.delete("/v1/upload/{upload_id}", tags=["upload"], status_code=204)
    async def upload_cancel(
        upload_id: str,
        actor: TokenRecord = Depends(
            require_role(TokenRole.publisher, TokenRole.admin, allow_grace=True)
        ),
    ):
        """Cancel and discard an in-progress upload session."""
        session = _upload_sessions.get(upload_id)
        if not session:
            raise HTTPException(404, "upload session not found or expired")
        if session.actor_name != actor.name:
            raise HTTPException(403, "upload session belongs to a different actor")
        session.temp_path.unlink(missing_ok=True)
        _upload_sessions.pop(upload_id, None)

    # ── Yank / Unyank (write) ──────────────────────────────

    @app.post("/v1/packages/{name}/{version}/yank", tags=["publish"])
    async def yank(
        name: str,
        version: str,
        platform: str | None = Query(None, description="Only yank bundles for this platform"),
        arch: str | None = Query(None, description="Only yank bundles for this arch"),
        link: str | None = Query(
            None, description="Only yank bundles for this link mode (shared/static)"
        ),
        build_type: str | None = Query(
            None, description="Only yank bundles for this build type (release/debug)"
        ),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        # Ownership: only the package's publisher, a member of its org, or an
        # admin may yank it -- a publisher must not yank someone else's package.
        if actor.role != TokenRole.admin and _use_db and _db_packages is not None:
            _yk, _ = await _db_packages.get_bundles(name=name, include_yanked=True, limit=1)
            if _yk:
                _yp = _yk[0]
                _owns = _yp.published_by == actor.name
                _in_org = (
                    bool(_yp.org)
                    and _db_orgs is not None
                    and await _db_orgs.is_member(_yp.org, actor.name)
                )
                if not (_owns or _in_org):
                    raise HTTPException(
                        403,
                        "you may only yank packages you published or that belong "
                        "to an organization you are a member of",
                    )
        scope_parts = [
            f"{k}={v}"
            for k, v in (
                ("platform", platform),
                ("arch", arch),
                ("link", link),
                ("build_type", build_type),
            )
            if v is not None
        ]
        scope_detail = ",".join(scope_parts) if scope_parts else None
        target = f"{name}=={version}"
        if scope_detail:
            target = f"{target} [{scope_detail}]"
        changed: list[dict] = []
        async with _audit_txn(AuditAction.yank, actor.name, target):
            if _use_db:
                scope = dict(platform=platform, arch=arch, link=link, build_type=build_type)
                # Read first: only the bundles this call changes go in the webhook.
                changed = [
                    b
                    for b in await _db_packages.variants(name, version, **scope)
                    if not b["yanked"]
                ]
                n = await _db_packages.yank(name, version, **scope, actor=actor.name)
            else:
                state = _get_state()
                n = 0
                for b in state.index.get("bundles", []):
                    if b["name"] != name or b["version"] != version:
                        continue
                    if platform is not None and b.get("platform") != platform:
                        continue
                    if arch is not None and b.get("arch") != arch:
                        continue
                    if link is not None and b.get("link") != link:
                        continue
                    if build_type is not None and b.get("build_type") != build_type:
                        continue
                    b["yanked"] = True
                    n += 1
                state.save_index()
        await emit_package_events("package.yanked", changed, actor=actor.name)
        return {"message": f"yanked {target}", "count": n}

    @app.post("/v1/packages/{name}/{version}/unyank", tags=["publish"])
    async def unyank(
        name: str,
        version: str,
        platform: str | None = Query(None),
        arch: str | None = Query(None),
        link: str | None = Query(None),
        build_type: str | None = Query(None),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        scope_parts = [
            f"{k}={v}"
            for k, v in (
                ("platform", platform),
                ("arch", arch),
                ("link", link),
                ("build_type", build_type),
            )
            if v is not None
        ]
        scope_detail = ",".join(scope_parts) if scope_parts else None
        target = f"{name}=={version}"
        if scope_detail:
            target = f"{target} [{scope_detail}]"
        changed: list[dict] = []
        async with _audit_txn(AuditAction.unyank, actor.name, target):
            if _use_db:
                scope = dict(platform=platform, arch=arch, link=link, build_type=build_type)
                # Read first: only the bundles this call changes go in the webhook.
                changed = [
                    b for b in await _db_packages.variants(name, version, **scope) if b["yanked"]
                ]
                n = await _db_packages.unyank(name, version, **scope, actor=actor.name)
            else:
                state = _get_state()
                n = 0
                for b in state.index.get("bundles", []):
                    if b["name"] != name or b["version"] != version:
                        continue
                    if platform is not None and b.get("platform") != platform:
                        continue
                    if arch is not None and b.get("arch") != arch:
                        continue
                    if link is not None and b.get("link") != link:
                        continue
                    if build_type is not None and b.get("build_type") != build_type:
                        continue
                    b["yanked"] = False
                    n += 1
                state.save_index()
        await emit_package_events("package.unyanked", changed, actor=actor.name)
        return {"message": f"unyanked {target}", "count": n}

    @app.post("/v1/admin/packages/{name}/{version}/backfill-deps", tags=["admin"])
    async def backfill_deps(
        name: str,
        version: str,
        body: BackfillDepsRequest,
        platform: str = Query(..., description="Variant platform"),
        arch: str = Query(..., description="Variant arch"),
        build_type: str = Query(..., description="Variant build type (release/debug)"),
        link: str = Query(..., description="Variant link mode (shared/static)"),
        org: str = Query("", description="Owning org slug ('' for the public namespace)"),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Fill one published variant's EMPTY required_deps / provides /
        requires_capabilities / conflicts.

        Rows published before #152 reached the catalog with no edges, so the
        resolver installs them without their runtime dependencies; rows
        published before migration 037 lack requires_capabilities, so the
        resolver picks a CUDA-only provider on hosts without CUDA; rows
        published before migration 038 lack conflicts, so ``cvcpkg install``
        lets a conflicting pair share a prefix.  This fills
        a column only while it is still ``[]`` -- a row that records its edges
        is never rewritten -- and addresses exactly one variant: every key is
        required, so no request can touch more than the variant it names.

        With ``expect_required_deps`` it corrects a backfill instead: the row's
        required_deps is replaced (possibly by ``[]``) only while it records
        exactly the expected entries, so a row anything else has changed since
        is left alone.
        """
        for dep in [*body.required_deps, *(body.expect_required_deps or [])]:
            if not dep.get("name") or set(dep) - {"name", "org", "version"}:
                raise HTTPException(
                    422, f"required_deps entries are {{name, org?, version?}}, got {dep!r}"
                )
        if any(not p for p in body.provides):
            raise HTTPException(422, "provides entries must be non-empty names")
        if any(not c for c in body.requires_capabilities):
            raise HTTPException(422, "requires_capabilities entries must be non-empty names")
        if any(not c for c in body.conflicts):
            raise HTTPException(422, "conflicts entries must be non-empty names")
        required_json = json.dumps(body.required_deps)
        provides_json = json.dumps(body.provides)
        caps_json = json.dumps(body.requires_capabilities)
        conflicts_json = json.dumps(body.conflicts)
        expect_json = (
            None if body.expect_required_deps is None else json.dumps(body.expect_required_deps)
        )
        target = (
            f"{name}=={version} [platform={platform},arch={arch},"
            f"build_type={build_type},link={link}{',org=' + org if org else ''}]"
        )
        async with _audit_txn(
            AuditAction.backfill_deps,
            actor.name,
            target,
            f"required_deps={required_json} provides={provides_json}"
            + (f" requires_capabilities={caps_json}" if body.requires_capabilities else "")
            + (f" conflicts={conflicts_json}" if body.conflicts else "")
            + ("" if expect_json is None else f" expect_required_deps={expect_json}"),
        ):
            if _use_db:
                counts = await _db_packages.backfill_deps(
                    name,
                    version,
                    platform=platform,
                    arch=arch,
                    build_type=build_type,
                    link=link,
                    org_slug=org,
                    required_deps=required_json,
                    provides=provides_json,
                    requires_capabilities=caps_json,
                    conflicts=conflicts_json,
                    expect_required_deps=expect_json,
                )
            else:
                state = _get_state()
                counts = {
                    "required_deps": 0,
                    "provides": 0,
                    "requires_capabilities": 0,
                    "conflicts": 0,
                }
                for b in state.index.get("bundles", []):
                    if (
                        b.get("name"),
                        b.get("version"),
                        b.get("platform"),
                        b.get("arch"),
                        b.get("build_type"),
                        b.get("link"),
                        b.get("org") or "",
                    ) != (name, version, platform, arch, build_type, link, org):
                        continue
                    if body.expect_required_deps is not None:
                        if (b.get("required_deps") or []) == body.expect_required_deps:
                            b["required_deps"] = body.required_deps
                            counts["required_deps"] += 1
                    elif body.required_deps and not b.get("required_deps"):
                        b["required_deps"] = body.required_deps
                        counts["required_deps"] += 1
                    if body.provides and not b.get("provides"):
                        b["provides"] = body.provides
                        counts["provides"] += 1
                    if body.requires_capabilities and not b.get("requires_capabilities"):
                        b["requires_capabilities"] = body.requires_capabilities
                        counts["requires_capabilities"] += 1
                    if body.conflicts and not b.get("conflicts"):
                        b["conflicts"] = body.conflicts
                        counts["conflicts"] += 1
                state.save_index()
        return {"message": f"backfilled {target}", "count": counts}

    @app.post("/v1/packages/{name}/{version}/nuke", tags=["publish"])
    async def nuke(
        name: str,
        version: str,
        platform: str | None = Query(None, description="Only nuke bundles for this platform"),
        arch: str | None = Query(None, description="Only nuke bundles for this arch"),
        link: str | None = Query(None, description="Only nuke bundles with this link mode"),
        build_type: str | None = Query(None, description="Only nuke bundles for this build type"),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Irreversibly delete a yanked bundle's row AND archive bytes.

        A new endpoint rather than a reshaping of DELETE, whose scope contract
        (platform/link only) is already shipped and may have external callers.
        This carries the safe semantics explicitly: full four-way scope, and it
        refuses a bundle that is not yanked so nuke only accelerates retention.
        Admin only, matching unyank and DELETE.
        """
        if not _use_db or _db_packages is None:
            raise HTTPException(501, "nuke requires the database backend")

        scope_parts = [
            f"{k}={v}"
            for k, v in (
                ("platform", platform),
                ("arch", arch),
                ("link", link),
                ("build_type", build_type),
            )
            if v is not None
        ]
        target = f"{name}=={version}"
        if scope_parts:
            target = f"{target} [{','.join(scope_parts)}]"

        async with _audit_txn(AuditAction.nuke, actor.name, target) as ac:
            try:
                result = await _db_packages.nuke_bundles(
                    name,
                    version,
                    platform=platform,
                    arch=arch,
                    link=link,
                    build_type=build_type,
                    require_yanked=True,
                    storage_uri=_get_state().storage_uri,
                    nuked_by=actor.name,
                    reason="manual",
                )
            except ValueError as exc:
                # Not yanked -> 409, the same class as the publish-conflict 409.
                raise HTTPException(409, str(exc)) from exc

            if result["count"] == 0:
                raise HTTPException(404, f"{target} not found")

            await _release_org_storage(result["nuked"])
            ac.detail = f"nuked={result['count']}"
        await emit_package_events(
            "package.nuked", result["nuked"], actor=actor.name, reason="manual"
        )
        return {"message": f"nuked {target}", "count": result["count"]}

    @app.get("/v1/packages/{name}/tombstones", tags=["packages"])
    async def package_tombstones(
        name: str,
        version: str = Query("", description="Narrow to one version."),
        platform: str = Query(""),
        arch: str = Query(""),
        build_type: str = Query(""),
        link: str = Query(""),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Records of variants of *name* that were nuked, newest first.

        Each carries ``reason`` (``manual`` = an admin's ``cvcpkg nuke``,
        ``retention`` = fell off the yank-retention schedule), ``nuked_by``,
        ``nuked_at``, and forensic context.  This is how you learn a bundle was
        retired-and-purged rather than never-published.
        """
        if not _use_db or _db_packages is None:
            return {"tombstones": [], "count": 0}
        tombstones = await _db_packages.get_tombstones(
            name,
            version,
            platform=platform,
            arch=arch,
            build_type=build_type,
            link=link,
        )
        # Private-org tombstones are visible only to a member or admin -- the
        # same rule as the package itself, so a purge doesn't become an info leak.
        visible = []
        for t in tombstones:
            org = t.get("org_slug", "")
            if org and _db_orgs is not None:
                org_info = await _db_orgs.get(org)
                if org_info is not None and org_info.is_private:
                    if caller is None or not (
                        caller.role == TokenRole.admin or await _db_orgs.is_member(org, caller.name)
                    ):
                        continue
            visible.append(t)
        return {"tombstones": visible, "count": len(visible)}

    # ── Delete (admin only) ─────────────────────────────────

    def _yaml_delete_bundles(state: ServerState, doomed) -> tuple[int, int]:
        """YAML backend: drop index entries matching *doomed*, then their archives.

        Returns ``(bundles removed, archives deleted)``.  An archive another
        remaining entry still references is kept.
        """
        bundles = state.index.get("bundles", [])
        gone = [b for b in bundles if doomed(b)]
        if not gone:
            return 0, 0
        state.index["bundles"] = [b for b in bundles if not doomed(b)]
        state.save_index()
        still = {(b.get("archive_url") or "").rsplit("/", 1)[-1] for b in state.index["bundles"]}
        archives = 0
        for b in gone:
            fname = (b.get("archive_url") or "").rsplit("/", 1)[-1]
            if fname and fname not in still and archive_store.delete(state.storage_uri, fname):
                archives += 1
        return len(gone), archives

    @app.delete("/v1/packages/{name}/{version}", tags=["publish"])
    async def delete_package(
        name: str,
        version: str,
        platform: str | None = Query(None, description="Only delete bundles for this platform"),
        link: str | None = Query(None, description="Only delete bundles with this link mode"),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Delete a package's bundles: rows, archives, and a tombstone each.

        Legacy scope (platform/link only; see ``nuke``).  The download of a
        deleted bundle answers 410 with reason ``deleted``.
        """
        state = _get_state()
        deleted: list[dict] = []
        async with _audit_txn(AuditAction.delete, actor.name, f"{name}=={version}") as ac:
            if _use_db:
                deleted = await _db_packages.delete(
                    name,
                    version,
                    platform=platform,
                    link=link,
                    storage_uri=state.storage_uri,
                    deleted_by=actor.name,
                )
                if not deleted:
                    raise HTTPException(404, f"{name}=={version} not found")
                await _release_org_storage(deleted)
                removed = len(deleted)
                archives = sum(1 for d in deleted if d["archive_deleted"])
                scope = f"platform={platform} link={link} " if platform or link else ""
                ac.detail = f"{scope}archives_deleted={archives}"
            else:

                def _matches(b: dict) -> bool:
                    if b["name"] != name or b["version"] != version:
                        return False
                    if platform and b.get("platform") != platform:
                        return False
                    return not (link and b.get("link") != link)

                removed, archives = _yaml_delete_bundles(state, _matches)
                if not removed:
                    raise HTTPException(404, f"{name}=={version} not found")
        await emit_package_events("package.deleted", deleted, actor=actor.name, reason="deleted")
        return {
            "message": f"deleted {name}=={version}",
            "removed": removed,
            "archives_deleted": archives,
        }

    @app.delete("/v1/packages/by-link/{platform}/{link}", tags=["publish"])
    async def delete_packages_by_link(
        platform: str,
        link: str,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Delete all bundles matching a platform and link mode (admin only).

        Rows, archives, and a tombstone each, like ``DELETE
        /v1/packages/{name}/{version}``.
        """
        state = _get_state()
        deleted: list[dict] = []
        async with _audit_txn(
            AuditAction.delete,
            actor.name,
            f"platform={platform}/link={link}",
        ) as ac:
            if _use_db:
                deleted = await _db_packages.delete_by_link(
                    platform, link, storage_uri=state.storage_uri, deleted_by=actor.name
                )
                if not deleted:
                    raise HTTPException(404, f"no {platform}/{link} bundles found")
                await _release_org_storage(deleted)
                removed = len(deleted)
                archives = sum(1 for d in deleted if d["archive_deleted"])
            else:
                removed, archives = _yaml_delete_bundles(
                    state, lambda b: b.get("platform") == platform and b.get("link") == link
                )
                if not removed:
                    raise HTTPException(404, f"no {platform}/{link} bundles found")
            ac.detail = f"{removed} bundles, archives_deleted={archives}"
        await emit_package_events("package.deleted", deleted, actor=actor.name, reason="deleted")
        return {
            "message": f"deleted {platform}/{link} bundles",
            "removed": removed,
            "archives_deleted": archives,
        }

    # ── Token management (admin) ────────────────────────────

    @app.post("/v1/tokens", response_model=TokenCreateResponse, tags=["tokens"])
    async def create_token(
        req: TokenCreateRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if not _is_valid_identifier(req.name):
            raise HTTPException(
                422,
                f"invalid token name '{req.name}': must be a valid C identifier "
                "(start with a letter or underscore, followed by"
                " letters, digits, underscores, or hyphens)",
            )
        state = _get_state()
        async with _audit_txn(
            AuditAction.token_create,
            actor.name,
            req.name,
            f"role={req.role.value}",
        ):
            try:
                if _use_db:
                    raw = await _db_tokens.create(
                        name=req.name,
                        role=req.role,
                        expires_in_days=req.expires_in_days,
                        email=req.email,
                        description=req.description,
                        metadata=req.metadata,
                    )
                else:
                    raw = state.tokens.create(
                        name=req.name,
                        role=req.role,
                        expires_in_days=req.expires_in_days,
                        email=req.email,
                        description=req.description,
                        metadata=req.metadata,
                    )
            except ValueError:
                raise HTTPException(
                    409,
                    f"token name '{req.name}' is already taken",
                ) from None
        record = await _db_tokens.verify(raw) if _use_db else state.tokens.verify(raw)
        return TokenCreateResponse(
            name=req.name,
            role=req.role,
            token=raw,
            expires_at=record.expires_at if record else None,
        )

    @app.delete("/v1/tokens/{name}", tags=["tokens"])
    async def revoke_token(
        name: str,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        state = _get_state()
        async with _audit_txn(AuditAction.token_revoke, actor.name, name):
            if _use_db:
                if not await _db_tokens.revoke(name):
                    raise HTTPException(404, f"token '{name}' not found")
            else:
                if not state.tokens.revoke(name):
                    raise HTTPException(404, f"token '{name}' not found")
        return {"message": f"revoked token '{name}'"}

    @app.get("/v1/tokens", tags=["tokens"])
    async def list_tokens(
        _actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if _use_db:
            tokens = await _db_tokens.list_tokens()
        else:
            state = _get_state()
            tokens = state.tokens.list_tokens()
        return {
            "tokens": [
                {
                    "name": t.name,
                    "role": t.role.value,
                    "email": t.email,
                    "description": t.description,
                    "metadata": t.metadata,
                    "created_at": t.created_at.isoformat(),
                    "expires_at": t.expires_at.isoformat() if t.expires_at else None,
                    "revoked": t.revoked,
                }
                for t in tokens
            ]
        }

    @app.patch("/v1/tokens/{name}/email", tags=["tokens"])
    async def update_token_email(
        name: str,
        req: EmailUpdateRequest,
        authorization: str | None = Header(None),
    ):
        """Update a token's email.

        Admins can update any token's email.  Non-admin users can only
        update their own token's email.
        """
        state = _get_state()
        raw = _extract_token(authorization)
        if raw is None:
            raise HTTPException(401, "missing Authorization header")
        if _use_db:
            actor = await _db_tokens.verify(raw)
        else:
            actor = state.tokens.verify(raw)
        if actor is None:
            raise HTTPException(401, "invalid or expired token")
        _reject_grace_secret(actor)
        # Non-admins can only update their own email
        if actor.role != TokenRole.admin and not _acts_as(actor, name):
            raise HTTPException(403, "you can only update your own token's email")

        async with _audit_txn(
            AuditAction.token_update_email,
            actor.name,
            name,
            f"email={req.email}",
        ):
            if _use_db:
                if not await _db_tokens.update_email(name, req.email):
                    raise HTTPException(404, f"token '{name}' not found")
            else:
                if not state.tokens.update_email(name, req.email):
                    raise HTTPException(404, f"token '{name}' not found")
        return {"message": f"email for '{name}' updated"}

    @app.patch("/v1/tokens/{name}/profile", tags=["tokens"])
    async def update_token_profile(
        name: str,
        req: ProfileUpdateRequest,
        authorization: str | None = Header(None),
    ):
        """Update a token's profile (description and/or metadata).

        Admins can update any token's profile.  Non-admin users can only
        update their own.
        """
        state = _get_state()
        raw = _extract_token(authorization)
        if raw is None:
            raise HTTPException(401, "missing Authorization header")
        if _use_db:
            actor = await _db_tokens.verify(raw)
        else:
            actor = state.tokens.verify(raw)
        if actor is None:
            raise HTTPException(401, "invalid or expired token")
        _reject_grace_secret(actor)
        if actor.role != TokenRole.admin and not _acts_as(actor, name):
            raise HTTPException(403, "you can only update your own profile")

        async with _audit_txn(
            AuditAction.token_update_profile,
            actor.name,
            name,
            f"fields={'description' if req.description is not None else ''}"
            f"{',metadata' if req.metadata is not None else ''}",
        ):
            if _use_db:
                if not await _db_tokens.update_profile(
                    name, description=req.description, metadata=req.metadata
                ):
                    raise HTTPException(404, f"token '{name}' not found")
            else:
                if not state.tokens.update_profile(
                    name, description=req.description, metadata=req.metadata
                ):
                    raise HTTPException(404, f"token '{name}' not found")
        return {"message": f"profile for '{name}' updated"}

    @app.post(
        "/v1/tokens/{name}/rotate",
        response_model=TokenRotateResponse,
        tags=["tokens"],
    )
    async def rotate_token(
        name: str,
        req: TokenRotateRequest | None = None,
        authorization: str | None = Header(None),
    ):
        """Rotate a token's secret in place.

        The token keeps its name, role, expiry, and org memberships —
        only the secret changes.  ``grace_minutes`` lets the old secret
        keep working while stored copies are updated.  Admins can rotate
        any token; non-admins can only rotate their own.
        """
        state = _get_state()
        raw_actor = _extract_token(authorization)
        if raw_actor is None:
            raise HTTPException(401, "missing Authorization header")
        if _use_db:
            actor = await _db_tokens.verify(raw_actor)
        else:
            actor = state.tokens.verify(raw_actor)
        if actor is None:
            raise HTTPException(401, "invalid or expired token")
        if actor.role != TokenRole.admin and not _acts_as(actor, name):
            raise HTTPException(403, "you can only rotate your own token")
        # A pre-rotation grace secret must not rotate: a leaked old secret
        # could otherwise re-rotate inside the window, mint itself a fresh
        # permanent secret, and lock out the owner — defeating rotation as
        # a leak remediation.
        _reject_grace_secret(actor)

        grace_minutes = req.grace_minutes if req is not None else 0
        async with _audit_txn(
            AuditAction.token_rotate,
            actor.name,
            name,
        ) as ac:
            if _use_db:
                raw = await _db_tokens.rotate(name, grace_minutes=grace_minutes)
            else:
                raw = state.tokens.rotate(name, grace_minutes=grace_minutes)
            if raw is None:
                raise HTTPException(404, f"token '{name}' not found")

            record = await _db_tokens.verify(raw) if _use_db else state.tokens.verify(raw)
            # Record the EFFECTIVE window end (rotate() clamps it to the token's
            # own expiry), not the requested minutes, so the audit trail shows
            # how long the old secret actually lived.
            previous_valid_until = (
                record.previous_hash_expires_at if record and grace_minutes > 0 else None
            )
            window = (
                previous_valid_until.isoformat() if previous_valid_until is not None else "none"
            )
            ac.detail = f"grace_minutes={grace_minutes} previous_valid_until={window}"
        return TokenRotateResponse(
            name=name,
            role=record.role if record else actor.role,
            token=raw,
            expires_at=record.expires_at if record else None,
            previous_valid_until=previous_valid_until,
        )

    @app.get(
        "/v1/users",
        response_model=UserListResponse,
        tags=["users"],
    )
    async def list_users(
        name: str = Query("", description="Filter by username (substring match)"),
        email: str = Query("", description="Filter by email (substring match)"),
        role: str = Query("", description="Filter by role (reader/publisher/admin)"),
        org: str = Query("", description="Filter by organization membership"),
        has_published: bool | None = Query(
            None,
            description="Filter by whether user has published packages",
        ),
        sort: str = Query("name", description="Sort field: name, email, or packages_published"),
        order: str = Query("asc", description="Sort order: asc or desc"),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        """List user profiles with pagination and optional filters.

        Supports filtering by email (substring match), role, organization
        membership, and whether the user has published packages.
        Sorting by ``name``, ``email``, or ``packages_published``.
        Does not require authentication.
        """
        if sort not in ("name", "email", "packages_published"):
            raise HTTPException(422, f"invalid sort field: {sort}")
        if order not in ("asc", "desc"):
            raise HTTPException(422, f"invalid sort order: {order}")
        if _use_db:
            users, total = await _db_tokens.search_users(
                name=name,
                email=email,
                role=role,
                org=org,
                has_published=has_published,
                sort_by=sort,
                sort_order=order,
                limit=limit,
                offset=offset,
            )
            return UserListResponse(users=users, total=total)
        # YAML backend
        state = _get_state()
        # Get all matching users (no pagination at store level)
        records, _total = state.tokens.search_users(
            name=name,
            email=email,
            role=role,
            limit=10000,
            offset=0,
        )
        bundles = state.index.get("bundles", [])
        users = []
        for r in records:
            pkg_count = sum(1 for b in bundles if b.get("published_by") == r.name)
            if has_published is True and pkg_count == 0:
                continue
            if has_published is False and pkg_count > 0:
                continue
            users.append(
                UserProfileResponse(
                    name=r.name,
                    role=r.role.value,
                    email=r.email,
                    description=r.description,
                    metadata=r.metadata,
                    packages_published=pkg_count,
                    created_at=r.created_at,
                )
            )
        # Apply sorting for YAML backend
        if sort == "packages_published":
            users.sort(key=lambda u: u.packages_published, reverse=(order == "desc"))
        elif sort == "email":
            users.sort(key=lambda u: u.email, reverse=(order == "desc"))
        else:
            users.sort(key=lambda u: u.name, reverse=(order == "desc"))
        actual_total = len(users)
        page = users[offset : offset + limit]
        return UserListResponse(users=page, total=actual_total)

    @app.get(
        "/v1/users/by-email/{email:path}",
        response_model=UserProfileResponse,
        tags=["users"],
    )
    async def get_user_by_email(email: str):
        """Look up a user's public profile by email address.

        Returns the first active user matching the given email.
        Does not require authentication.
        """
        if _use_db:
            profile = await _db_tokens.get_profile_by_email(email)
        else:
            state = _get_state()
            record = state.tokens.get_profile_by_email(email)
            if record is not None:
                bundles = state.index.get("bundles", [])
                pkg_count = sum(1 for b in bundles if b.get("published_by") == record.name)
                profile = UserProfileResponse(
                    name=record.name,
                    role=record.role.value,
                    email=record.email,
                    description=record.description,
                    metadata=record.metadata,
                    packages_published=pkg_count,
                    created_at=record.created_at,
                )
            else:
                profile = None
        if profile is None:
            raise HTTPException(404, f"no user with email '{email}' found")
        return profile

    @app.get(
        "/v1/users/{name}",
        response_model=UserProfileResponse,
        tags=["users"],
    )
    async def get_user_profile(name: str):
        """Look up a user's public profile by name.

        Returns their name, role, email, description, metadata, and
        account creation date.  Does not require authentication.
        """
        if _use_db:
            profile = await _db_tokens.get_public_profile(name)
        else:
            state = _get_state()
            record = state.tokens.get_public_profile(name)
            if record is not None:
                bundles = state.index.get("bundles", [])
                pkg_count = sum(1 for b in bundles if b.get("published_by") == record.name)
                profile = UserProfileResponse(
                    name=record.name,
                    role=record.role.value,
                    email=record.email,
                    description=record.description,
                    metadata=record.metadata,
                    packages_published=pkg_count,
                    created_at=record.created_at,
                )
            else:
                profile = None
        if profile is None:
            raise HTTPException(404, f"user '{name}' not found")
        return profile

    # ── Registration (public) ──────────────────────────────

    @app.post("/v1/register", response_model=RegistrationResponse, tags=["registration"])
    async def register(req: RegistrationRequest, request: Request):
        """Self-service token registration.

        In ``open`` mode the token is created immediately and returned.
        In ``admin-gated`` mode a pending request is recorded for admin
        approval.
        """
        _check_rate_limit(request)
        if not req.name or not req.name.strip():
            raise HTTPException(422, "name is required")
        if not _is_valid_identifier(req.name):
            raise HTTPException(
                422,
                f"invalid username '{req.name}': must be a valid C identifier "
                "(start with a letter or underscore, followed by letters, digits, or underscores)",
            )
        if not req.email or not req.email.strip():
            raise HTTPException(422, "email is required for registration")

        if RegistrationMode.open == REGISTRATION_MODE:
            state = _get_state()
            async with _audit_txn(
                AuditAction.registration_request,
                req.name,
                req.name,
                f"role={req.role.value} email={req.email} mode=open auto_approved",
            ):
                try:
                    if _use_db:
                        raw = await _db_tokens.create(
                            name=req.name,
                            role=TokenRole.reader,  # open self-registration is reader-only
                            email=req.email,
                            description=req.description,
                            metadata=req.metadata,
                        )
                    else:
                        raw = state.tokens.create(
                            name=req.name,
                            role=TokenRole.reader,  # open self-registration is reader-only
                            email=req.email,
                            description=req.description,
                            metadata=req.metadata,
                        )
                except ValueError:
                    raise HTTPException(
                        409,
                        f"username '{req.name}' is already taken",
                    ) from None
            return RegistrationResponse(
                message="Token created. Save it — it will not be shown again.",
                token=raw,
            )
        else:
            # admin-gated: create a pending request
            if not _use_db:
                raise HTTPException(
                    501,
                    "admin-gated registration requires a database backend",
                )
            async with _audit_txn(
                AuditAction.registration_request,
                req.name,
                req.name,
            ) as ac:
                request_record = await _db_token_requests.create(
                    name=req.name, email=req.email, role=req.role
                )
                ac.detail = (
                    f"role={req.role.value} email={req.email}"
                    f" mode=admin-gated request_id={request_record.id}"
                )
            return RegistrationResponse(
                message="Registration request submitted. An admin will review it.",
                request_id=request_record.id,
            )

    # ── Token request management (admin) ────────────────────

    @app.get(
        "/v1/token-requests",
        response_model=TokenRequestListResponse,
        tags=["registration"],
    )
    async def list_token_requests(
        status: TokenRequestStatus | None = Query(None),
        _actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if not _use_db:
            raise HTTPException(501, "token requests require a database backend")
        requests = await _db_token_requests.list_requests(status=status)
        return TokenRequestListResponse(requests=requests, total=len(requests))

    @app.post("/v1/token-requests/{request_id}/approve", tags=["registration"])
    async def approve_token_request(
        request_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if not _use_db:
            raise HTTPException(501, "token requests require a database backend")
        tr = await _db_token_requests.get(request_id)
        if tr is None:
            raise HTTPException(404, f"token request {request_id} not found")
        if tr.status != TokenRequestStatus.pending:
            raise HTTPException(409, f"token request {request_id} already {tr.status.value}")
        async with _audit_txn(
            AuditAction.registration_approve,
            actor.name,
            tr.name,
            f"request_id={request_id} role={tr.role.value}",
        ):
            if not await _db_token_requests.resolve(
                request_id, TokenRequestStatus.approved, actor.name
            ):
                raise HTTPException(409, "request already resolved")
            raw = await _db_tokens.create(name=tr.name, role=tr.role, email=tr.email)
        return {
            "message": f"approved request {request_id} — token created for '{tr.name}'",
            "token": raw,
        }

    @app.post("/v1/token-requests/{request_id}/deny", tags=["registration"])
    async def deny_token_request(
        request_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if not _use_db:
            raise HTTPException(501, "token requests require a database backend")
        tr = await _db_token_requests.get(request_id)
        if tr is None:
            raise HTTPException(404, f"token request {request_id} not found")
        if tr.status != TokenRequestStatus.pending:
            raise HTTPException(409, f"token request {request_id} already {tr.status.value}")
        async with _audit_txn(
            AuditAction.registration_deny,
            actor.name,
            tr.name,
            f"request_id={request_id}",
        ):
            if not await _db_token_requests.resolve(
                request_id, TokenRequestStatus.denied, actor.name
            ):
                raise HTTPException(409, "request already resolved")
        return {"message": f"denied token request {request_id}"}

    # ── Activity feed (publishes, yanks, ...) ──────────────

    def _require_db_events() -> None:
        if not _use_db or _db_events is None:
            raise HTTPException(503, "the activity feed requires the database backend")

    async def _hidden_orgs(caller: TokenRecord | None) -> set[str]:
        """Private orgs whose events and builders *caller* may not see."""
        if _db_orgs is None or (caller is not None and caller.role == TokenRole.admin):
            return set()
        hidden = await _db_orgs.private_slugs()
        if hidden and caller is not None:
            hidden -= await _db_orgs.member_org_slugs(caller.name)
        return hidden

    @app.get("/v1/activity", response_model=ActivityResponse, tags=["activity"])
    async def get_activity(
        kind: list[PackageEventKind] = Query(
            default=[], description="Only these kinds (repeatable); none = all"
        ),
        name: str = Query("", max_length=255, description="Package name contains"),
        org: str | None = Query(None, max_length=255, description="Only this org ('' = none)"),
        platform: str = Query("", max_length=64),
        arch: str = Query("", max_length=64),
        actor: str = Query("", max_length=255, description="Actor name contains"),
        max_id: int | None = Query(
            None, ge=0, description="Page through events up to this id (a stable snapshot)"
        ),
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Recent publishes, yanks, unyanks, deletes and nukes, newest first.

        One event per bundle variant.  Events of a private org are shown only
        to its members and admins; everything else is public.  ``/v1/live/ws``
        pushes new events as they happen.
        """
        _require_db_events()
        events, total, snapshot = await _db_events.list_events(
            kinds=[k.value for k in kind],
            name=name.strip(),
            org_slug=org,
            platform=platform.strip(),
            arch=arch.strip(),
            actor=actor.strip(),
            exclude_orgs=await _hidden_orgs(caller),
            max_id=max_id,
            limit=limit,
            offset=offset,
        )
        return ActivityResponse(events=events, total=total, max_id=snapshot)

    @app.websocket("/v1/live/ws")
    async def live_ws(websocket: WebSocket):
        """Push activity-feed events and builder changes to a browser page.

        The page's first frame is ``{"type": "hello", "topics": [...],
        "token": "...", "log": {"job": N, "offset": B}}``.  Topics are
        ``activity``, ``builders`` and ``builds``; the token is optional and
        only widens what a private org's member sees; ``log`` (optional) tails
        build job N's log from byte B for this connection.  The token rides in
        a frame rather than the URL so it stays out of access logs.  See
        :mod:`cvcpkg.server.live` for the messages.
        """
        from cvcpkg.server import live as _live

        await websocket.accept()
        if not _use_db or _live_hub is None:
            await websocket.close(code=4004, reason="live updates require the database backend")
            return
        try:
            hello = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        except (asyncio.TimeoutError, WebSocketDisconnect, ValueError, KeyError):
            await websocket.close(code=4000, reason="expected a hello frame")
            return
        if not isinstance(hello, dict) or hello.get("type") != "hello":
            await websocket.close(code=4000, reason="expected a hello frame")
            return
        token = str(hello.get("token") or "")
        caller: TokenRecord | None = None
        if token:
            caller = await _authenticate_token(token)
            if caller is None:
                await websocket.close(code=4001, reason="invalid or expired token")
                return
        elif _get_state().require_auth_for_reads:
            await websocket.close(code=4001, reason="this server requires authentication for reads")
            return
        topics = {t for t in (hello.get("topics") or []) if t in _live.TOPICS}
        log_req = hello.get("log") if isinstance(hello.get("log"), dict) else None
        log_job: int | None = None
        if log_req is not None:
            try:
                log_job = int(log_req.get("job"))
                log_offset = max(0, int(log_req.get("offset") or 0))
            except (TypeError, ValueError):
                await websocket.close(code=4000, reason="bad log request")
                return
        if not topics and log_job is None:
            await websocket.close(code=4000, reason="no known topics")
            return

        sub = _live.Subscriber(topics=frozenset(topics))
        viewer: dict[str, TokenRecord | None] = {"who": caller}

        async def _see_as(who: TokenRecord | None) -> None:
            viewer["who"] = who
            sub.is_admin = who is not None and who.role == TokenRole.admin
            sub.member_orgs = frozenset(
                await _db_orgs.member_org_slugs(who.name)
                if who is not None and _db_orgs is not None
                else ()
            )

        await _see_as(caller)

        async def _pump() -> None:
            while True:
                await websocket.send_json(await sub.queue.get())

        async def _drain() -> None:
            # Nothing a page sends after hello matters; read only to see it go.
            while True:
                if (await websocket.receive())["type"] == "websocket.disconnect":
                    return

        async def _reauth() -> None:
            # Membership and tokens change under a long-lived page: re-check on
            # the builder socket's cadence, and drop a token that stopped working.
            while True:
                await asyncio.sleep(_WS_REAUTH_INTERVAL_SECONDS)
                if not token:
                    continue
                who = await _authenticate_token(token)
                if who is None:
                    await websocket.close(code=4001, reason="invalid or expired token")
                    return
                await _see_as(who)

        async def _tail_log() -> None:
            # A build job's log, from the requested byte offset, until the job
            # has finished and nothing more was written.  Sent through the same
            # queue as the topics so frames never interleave on the socket.
            import codecs

            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            offset = log_offset
            logs_dir = _get_state().logs_dir()
            checked = 0.0
            while True:
                info = await _db_build_jobs.get(log_job)
                now = time.monotonic()
                try:
                    if info is None:
                        raise HTTPException(404)
                    if now - checked >= _WS_REAUTH_INTERVAL_SECONDS:
                        await _assert_build_visible(viewer["who"], info)
                        checked = now
                except HTTPException:
                    sub.offer({"type": "log_end", "job": log_job, "status": "not_found"})
                    return
                wrote = False
                path = await _db_build_jobs.get_log_path(log_job, logs_dir=logs_dir)
                if path is not None:
                    size = path.stat().st_size
                    if size < offset:
                        offset = 0  # the log was replaced (a retried job)
                        decoder.reset()
                        sub.offer({"type": "log_reset", "job": log_job})
                    if size > offset:
                        # Back-pressure: let the socket drain before reading
                        # more, or a long log would overflow the queue (which
                        # trades the backlog for a lossy resync).
                        while sub.queue.qsize() > _live.QUEUE_MAX // 2:
                            await asyncio.sleep(0.05)
                        with open(path, "rb") as f:
                            f.seek(offset)
                            chunk = f.read(_LIVE_LOG_CHUNK)
                        sub.offer(
                            {
                                "type": "log",
                                "job": log_job,
                                "offset": offset,
                                "next": offset + len(chunk),
                                "data": decoder.decode(chunk),
                            }
                        )
                        offset += len(chunk)
                        wrote = True
                if wrote:
                    await asyncio.sleep(0)  # more may be waiting; read it now
                    continue
                if info.status in _TERMINAL_JOB_STATUSES:
                    tail = decoder.decode(b"", final=True)
                    if tail:
                        sub.offer(
                            {
                                "type": "log",
                                "job": log_job,
                                "offset": offset,
                                "next": offset,
                                "data": tail,
                            }
                        )
                    sub.offer({"type": "log_end", "job": log_job, "status": info.status})
                    return
                await asyncio.sleep(_LIVE_LOG_POLL_SECONDS)

        if topics:
            try:
                await _live_hub.subscribe(sub)
            except _live.HubFullError:
                await websocket.close(code=1013, reason="too many live viewers; try again later")
                return
        else:
            sub.offer({"type": "ready", "topics": [], "latest_id": 0})
        tasks = [asyncio.create_task(c()) for c in (_pump, _drain, _reauth)]
        # The tail ending (the job finished) must not close the socket: the
        # page keeps its topics.  So it is cancelled with the rest, but not
        # waited on.
        log_task = None
        if log_job is not None:
            if not _use_db or _db_build_jobs is None:
                sub.offer({"type": "log_end", "job": log_job, "status": "not_found"})
            else:
                log_task = asyncio.create_task(_tail_log())
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            _live_hub.unsubscribe(sub)
            if log_task is not None:
                tasks.append(log_task)
            for t in tasks:
                t.cancel()
            for t in tasks:
                try:
                    await t
                except (asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                    pass
                except Exception:  # noqa: BLE001 - a closed socket's send
                    logger.debug("live socket task ended", exc_info=True)

    # ── Audit trail (admin) ─────────────────────────────────

    @app.get("/v1/audit", response_model=AuditLogResponse, tags=["audit"])
    async def get_audit_log(
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        action: AuditAction | None = Query(None),
        target: str = Query(""),
        _actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if _use_db:
            entries, total = await _db_audit.entries(
                limit=limit, offset=offset, action=action, target=target
            )
        else:
            state = _get_state()
            entries, total = state.audit.entries(
                limit=limit, offset=offset, action=action, target=target
            )
        return AuditLogResponse(entries=entries, total=total)

    @app.get("/v1/audit/verify", tags=["audit"])
    async def verify_audit_chain(
        _actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        if _use_db:
            ok, message = await _db_audit.verify_chain()
        else:
            state = _get_state()
            ok, message = state.audit.verify_chain()
        return {"ok": ok, "message": message}

    # ── Organizations ───────────────────────────────────────

    async def _annotate_members(members: list) -> list:
        """Fill ``OrgMember.kind`` (user / token / orphan) for a member list.

        Two set lookups, not one query per member: a member name is either an
        SSO principal (a person), a live machine token, or an orphan grant on a
        name nobody holds.
        """
        if not members or not _use_db:
            return members
        people = await _db_principals.principal_names() if _db_principals is not None else set()
        tokens = await _db_tokens.active_bare_names() if _db_tokens is not None else set()
        for m in members:
            if m.token_name in people:
                m.kind = "user"
            elif m.token_name in tokens:
                m.kind = "token"
            else:
                m.kind = "orphan"
        return members

    async def _validate_new_member(name: str, kind: str) -> None:
        """Enforce must-exist-first when adding an org member.

        ``kind`` is the caller's intent — ``user`` (an SSO principal),
        ``token`` (a machine token), or ``auto`` (either).  A name that is
        neither is refused: it is precisely the orphan grant the admin
        principals page can otherwise only flag after the fact, and — because
        membership is keyed on a bare name — a claimable handle to a private
        org.  A person is added by their principal name (their delegated tokens
        and browser session all present as it); a machine token by its own name.
        """
        if not _use_db:
            return
        principal = await _db_principals.by_name(name) if _db_principals is not None else None
        is_live_token = _db_tokens is not None and await _db_tokens.active_bare_by_name(name)
        if kind == "user":
            if principal is None:
                raise HTTPException(
                    404, f"no SSO principal named '{name}' — they must sign in once first"
                )
            if principal.disabled:
                raise HTTPException(409, f"principal '{name}' is disabled")
            return
        if kind == "token":
            if not is_live_token:
                raise HTTPException(404, f"no live machine token named '{name}'")
            return
        # auto: accept a live principal or a live machine token; refuse orphans.
        if principal is not None and principal.disabled:
            raise HTTPException(409, f"principal '{name}' is disabled")
        if principal is None and not is_live_token:
            raise HTTPException(
                404,
                f"'{name}' is neither an SSO principal nor a live machine token; "
                f"the person must sign in once, or the token must be created, first",
            )

    @app.post("/v1/orgs", response_model=OrgInfo, tags=["organizations"])
    async def create_org(
        body: OrgCreateRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        if not _use_db or _db_orgs is None:
            raise HTTPException(501, "organizations require database backend")

        # Pydantic regex validates char set; also reject consecutive hyphens.
        from cvcpkg.server.models import validate_org_slug

        err = validate_org_slug(body.slug)
        if err:
            raise HTTPException(422, err)
        for _field, _val in (("logo_url", body.logo_url), ("homepage", body.homepage)):
            if _val and not _val.startswith(("http://", "https://", "/")):
                raise HTTPException(422, f"{_field} must be an http(s) URL or a relative path")

        async with _audit_txn(
            AuditAction.org_create,
            actor.name,
            body.slug,
            f"display_name={body.display_name}",
        ):
            try:
                org = await _db_orgs.create(
                    slug=body.slug,
                    display_name=body.display_name,
                    description=body.description,
                    logo_url=body.logo_url,
                    homepage=body.homepage,
                    is_private=body.is_private,
                    created_by=actor.name,
                    storage_limit_bytes=await _server_setting("org_storage_limit_bytes"),
                )
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        return org

    @app.get("/v1/orgs", response_model=OrgListResponse, tags=["organizations"])
    async def list_orgs(
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        if not _use_db or _db_orgs is None:
            return OrgListResponse(total=0, organizations=[])
        is_admin = caller is not None and caller.role == TokenRole.admin
        caller_name = caller.name if caller else ""
        orgs, total = await _db_orgs.list_orgs(
            limit=limit,
            offset=offset,
            include_private=is_admin,
            caller_token_name=caller_name,
        )
        # Storage figures are member/super-admin-only.
        if not is_admin:
            member_slugs = await _db_orgs.member_org_slugs(caller_name)
            orgs = [o if o.slug in member_slugs else _redact_org_storage(o) for o in orgs]
        return OrgListResponse(total=total, organizations=orgs)

    @app.get("/v1/orgs/{slug}", response_model=OrgDetailResponse, tags=["organizations"])
    async def get_org(
        slug: str,
        caller: TokenRecord | None = Depends(optional_token),
    ):
        if not _use_db or _db_orgs is None:
            raise HTTPException(404, "organization not found")
        org = await _db_orgs.get(slug)
        if org is None:
            raise HTTPException(404, f"organization '{slug}' not found")
        # Determine caller's access level
        caller_name = caller.name if caller else None
        is_admin = caller is not None and caller.role == TokenRole.admin
        is_member = caller_name is not None and await _db_orgs.is_member(slug, caller_name)
        # Private orgs are only visible to members and admins
        if org.is_private and not is_admin and not is_member:
            raise HTTPException(404, f"organization '{slug}' not found")
        # Only members and admins can see the member list
        if is_admin or is_member:
            members = await _annotate_members(await _db_orgs.get_members(slug))
        else:
            members = []
            # Storage figures are member/super-admin-only.
            org = _redact_org_storage(org)
        packages, _ = await _db_packages.get_bundles(
            org_slug=slug, caller_token_name=(caller_name or "")
        )
        return OrgDetailResponse(org=org, members=members, packages=packages)

    @app.patch("/v1/orgs/{slug}", response_model=OrgInfo, tags=["organizations"])
    async def update_org(
        slug: str,
        body: OrgUpdateRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        if not _use_db or _db_orgs is None:
            raise HTTPException(501, "organizations require database backend")
        if not await _db_orgs.is_owner(slug, actor.name) and actor.role != TokenRole.admin:
            raise HTTPException(403, "only org owners or admins can update organization settings")
        # storage_limit_bytes is admin-only
        if body.storage_limit_bytes is not None and actor.role != TokenRole.admin:
            raise HTTPException(403, "only admins can change storage limits")
        for _field, _val in (("logo_url", body.logo_url), ("homepage", body.homepage)):
            if _val and not _val.startswith(("http://", "https://", "/")):
                raise HTTPException(422, f"{_field} must be an http(s) URL or a relative path")
        async with _audit_txn(
            AuditAction.org_update,
            actor.name,
            slug,
        ):
            updated = await _db_orgs.update(
                slug,
                display_name=body.display_name,
                description=body.description,
                logo_url=body.logo_url,
                homepage=body.homepage,
                is_private=body.is_private,
                storage_limit_bytes=body.storage_limit_bytes,
            )
            if updated is None:
                raise HTTPException(404, f"organization '{slug}' not found")
        return updated

    @app.post("/v1/orgs/{slug}/logo", tags=["organizations"])
    async def upload_org_logo(
        slug: str,
        file: UploadFile,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Upload an organization logo image (PNG, JPEG, SVG, WebP; max 512 KB)."""
        if not _use_db or _db_orgs is None:
            raise HTTPException(501, "organizations require database backend")
        if not await _db_orgs.is_owner(slug, actor.name) and actor.role != TokenRole.admin:
            raise HTTPException(403, "only org owners or admins can update the logo")
        org = await _db_orgs.get(slug)
        if org is None:
            raise HTTPException(404, f"organization '{slug}' not found")

        # Validate content type
        allowed = {"image/png", "image/jpeg", "image/svg+xml", "image/webp"}
        ct = (file.content_type or "").lower()
        if ct not in allowed:
            raise HTTPException(
                400, f"unsupported image type '{ct}'; allowed: {', '.join(sorted(allowed))}"
            )
        ext_map = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/svg+xml": ".svg",
            "image/webp": ".webp",
        }
        ext = ext_map.get(ct, ".png")

        # Read and validate size (512 KB max)
        data = await file.read()
        if len(data) > 512 * 1024:
            raise HTTPException(400, "logo must be 512 KB or smaller")

        # Save to state_dir/logos/<slug>.<ext>
        logos_dir = _get_state().state_dir / "logos"
        logos_dir.mkdir(parents=True, exist_ok=True)
        # Remove any existing logo for this org
        for old in logos_dir.glob(f"{slug}.*"):
            old.unlink(missing_ok=True)
        logo_path = logos_dir / f"{slug}{ext}"
        logo_path.write_bytes(data)

        # Update the org's logo_url to the serve endpoint
        logo_url = f"/v1/orgs/{slug}/logo"
        async with _audit_txn(
            AuditAction.org_update,
            actor.name,
            slug,
            "logo uploaded",
        ):
            await _db_orgs.update(slug, logo_url=logo_url)
        return {"message": "logo uploaded", "logo_url": logo_url}

    @app.get("/v1/orgs/{slug}/logo", tags=["organizations"])
    async def serve_org_logo(slug: str):
        """Serve the uploaded logo for an organization."""
        logos_dir = _get_state().state_dir / "logos"
        for candidate in logos_dir.glob(f"{slug}.*"):
            if candidate.is_file():
                ct_map = {
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".svg": "image/svg+xml",
                    ".webp": "image/webp",
                }
                content_type = ct_map.get(candidate.suffix.lower(), "application/octet-stream")
                return FileResponse(candidate, media_type=content_type)
        raise HTTPException(404, "no logo found")

    @app.post("/v1/orgs/{slug}/members", tags=["organizations"])
    async def add_org_member(
        slug: str,
        token_name: str = Query(
            ..., description="Member name: an SSO username (principal) or a machine-token name"
        ),
        role: OrgRole = Query(OrgRole.member, description="member, or owner (org admin)"),
        principal_kind: str = Query(
            "auto",
            description=(
                "How to resolve token_name: 'user' (SSO principal), 'token' "
                "(machine token), or 'auto' (either). The name must already exist."
            ),
        ),
        # Any valid (non-grace) token: authorization is by *org* role below, so
        # an org owner who is only a global reader can still manage their org.
        actor: TokenRecord = Depends(
            require_role(TokenRole.reader, TokenRole.publisher, TokenRole.admin)
        ),
    ):
        if not _use_db or _db_orgs is None:
            raise HTTPException(501, "organizations require database backend")
        if principal_kind not in ("auto", "user", "token"):
            raise HTTPException(422, "principal_kind must be 'user', 'token' or 'auto'")
        if not await _db_orgs.is_owner(slug, actor.name) and actor.role != TokenRole.admin:
            raise HTTPException(403, "only org owners or admins can manage members")
        # Must-exist-first: refuse an orphan grant on a claimable name.
        await _validate_new_member(token_name, principal_kind)
        async with _audit_txn(
            AuditAction.org_add_member,
            actor.name,
            slug,
            f"member={token_name} role={role.value} kind={principal_kind}",
        ):
            try:
                added = await _db_orgs.add_member(slug, token_name, role)
            except ValueError as exc:
                raise HTTPException(404, str(exc)) from exc
            if not added:
                raise HTTPException(409, f"'{token_name}' is already a member of '{slug}'")
        return {"message": f"added '{token_name}' to '{slug}' as {role.value}"}

    @app.delete("/v1/orgs/{slug}/members/{token_name}", tags=["organizations"])
    async def remove_org_member(
        slug: str,
        token_name: str,
        actor: TokenRecord = Depends(
            require_role(TokenRole.reader, TokenRole.publisher, TokenRole.admin)
        ),
    ):
        if not _use_db or _db_orgs is None:
            raise HTTPException(501, "organizations require database backend")
        if not await _db_orgs.is_owner(slug, actor.name) and actor.role != TokenRole.admin:
            raise HTTPException(403, "only org owners or admins can manage members")
        async with _audit_txn(
            AuditAction.org_remove_member,
            actor.name,
            slug,
            f"member={token_name}",
        ):
            try:
                removed = await _db_orgs.remove_member(slug, token_name)
            except ValueError as exc:
                # "last owner" is a conflict (409); a missing org is 404.
                status = 409 if "last owner" in str(exc) else 404
                raise HTTPException(status, str(exc)) from exc
            if not removed:
                raise HTTPException(404, f"'{token_name}' is not a member of '{slug}'")
        return {"message": f"removed '{token_name}' from '{slug}'"}

    # ── RSS Feed ────────────────────────────────────────────

    @app.get("/v1/feed.xml", tags=["feed"], response_class=Response)
    async def rss_feed(
        limit: int = Query(50, ge=1, le=200, description="Number of items in the feed"),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """RSS 2.0 feed of the latest published packages."""
        import xml.etree.ElementTree as ET

        if _use_db:
            packages, _ = await _db_packages.get_bundles(
                limit=limit, offset=0, caller_token_name=(caller.name if caller else "")
            )
        else:
            state = _get_state()
            bundles = state.index.get("bundles", [])
            bundles = [b for b in bundles if not b.get("yanked", False)]
            bundles = sorted(
                bundles,
                key=lambda b: b.get("published_at", ""),
                reverse=True,
            )[:limit]
            packages = [
                PackageInfo(
                    name=b["name"],
                    version=b["version"],
                    platform=b.get("platform", ""),
                    arch=b.get("arch", ""),
                    build_type=b.get("build_type", ""),
                    link=b.get("link", ""),
                    sha256=b.get("sha256", ""),
                    size_bytes=b.get("size_bytes", 0),
                    archive_url=b.get("archive_url", ""),
                    published_at=b.get("published_at", "1970-01-01T00:00:00+00:00"),
                    description=b.get("description", ""),
                    homepage=b.get("homepage", ""),
                    license=b.get("license", ""),
                    maintainer=b.get("maintainer", ""),
                )
                for b in bundles
            ]

        # Sort by published_at descending for the feed
        packages.sort(key=lambda p: p.published_at, reverse=True)

        rss = ET.Element("rss", version="2.0")
        channel = ET.SubElement(rss, "channel")
        site_title = os.environ.get("CVCPKG_SITE_TITLE", "cvcpkg")
        github_url = f"https://github.com/{os.environ.get('CVCPKG_GITHUB_REPO', 'cy-pca/cvcpkg')}"
        ET.SubElement(channel, "title").text = f"{site_title} — Latest Packages"
        ET.SubElement(channel, "link").text = github_url
        ET.SubElement(channel, "description").text = f"Latest packages published to {site_title}"
        ET.SubElement(channel, "language").text = "en"
        if packages:
            ET.SubElement(channel, "lastBuildDate").text = packages[0].published_at.strftime(
                "%a, %d %b %Y %H:%M:%S +0000"
            )

        for pkg in packages:
            item = ET.SubElement(channel, "item")
            title_text = f"{pkg.name} {pkg.version}"
            if pkg.platform:
                title_text += f" ({pkg.platform})"
            ET.SubElement(item, "title").text = title_text
            ET.SubElement(item, "link").text = github_url
            desc_parts = [f"Package: {pkg.name} v{pkg.version}"]
            if pkg.platform:
                desc_parts.append(f"Platform: {pkg.platform}/{pkg.arch}")
            if pkg.description:
                desc_parts.append(pkg.description)
            if pkg.size_bytes:
                size_mb = pkg.size_bytes / (1024 * 1024)
                desc_parts.append(f"Size: {size_mb:.1f} MB")
            ET.SubElement(item, "description").text = " — ".join(desc_parts)
            ET.SubElement(item, "pubDate").text = pkg.published_at.strftime(
                "%a, %d %b %Y %H:%M:%S +0000"
            )
            guid = ET.SubElement(item, "guid", isPermaLink="false")
            guid.text = (
                f"{pkg.name}-{pkg.version}-{pkg.platform}-{pkg.arch}-{pkg.build_type}-{pkg.link}"
            )

        xml_bytes = ET.tostring(rss, encoding="unicode", xml_declaration=False)
        xml_out = '<?xml version="1.0" encoding="UTF-8"?>\n' + xml_bytes
        return Response(content=xml_out, media_type="application/rss+xml; charset=utf-8")

    # ── Download stats ──────────────────────────────────────

    @app.get("/v1/downloads/stats", tags=["analytics"])
    async def download_stats(
        name: str = Query("", description="Filter by package name (empty = all packages)"),
        days: int = Query(
            DOWNLOAD_GRAPH_DAYS,
            ge=1,
            le=365,
            description="Number of days of history",
        ),
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """Get daily download counts for charting."""
        if not _use_db or _db_downloads is None:
            return JSONResponse(
                {
                    "total": 0,
                    "daily": [],
                    "config": {
                        "days": days,
                        "color": DOWNLOAD_GRAPH_COLOR,
                        "fill_color": DOWNLOAD_GRAPH_FILL_COLOR,
                        "height": DOWNLOAD_GRAPH_HEIGHT,
                    },
                }
            )
        # A per-name query must not become an existence/volume oracle for a
        # private package the caller cannot see.
        if name and _db_packages is not None:
            _vis, _ = await _db_packages.get_bundles(
                name=name,
                include_yanked=True,
                limit=1,
                caller_token_name=(
                    None
                    if (caller is not None and caller.role == TokenRole.admin)
                    else (caller.name if caller is not None else "")
                ),
            )
            if not _vis:
                return JSONResponse(
                    {
                        "total": 0,
                        "daily": [],
                        "config": {
                            "days": days,
                            "color": DOWNLOAD_GRAPH_COLOR,
                            "fill_color": DOWNLOAD_GRAPH_FILL_COLOR,
                            "height": DOWNLOAD_GRAPH_HEIGHT,
                        },
                    }
                )
        total = await _db_downloads.get_total_downloads(package_name=name)
        daily = await _db_downloads.get_daily_downloads(package_name=name, days=days)
        return JSONResponse(
            {
                "total": total,
                "daily": daily,
                "config": {
                    "days": days,
                    "color": DOWNLOAD_GRAPH_COLOR,
                    "fill_color": DOWNLOAD_GRAPH_FILL_COLOR,
                    "height": DOWNLOAD_GRAPH_HEIGHT,
                },
            }
        )

    # ── Analytics (admin) ───────────────────────────────────
    #
    # Phase 2 roadmap: aggregate download / bandwidth / platform /
    # trend analytics for administrators.  All data is aggregate —
    # client addresses are stored only as salted hashes.

    def _require_analytics():
        if not _use_db or _db_downloads is None:
            raise HTTPException(503, "analytics requires the database backend")

    @app.get("/v1/analytics/downloads", tags=["analytics"])
    async def analytics_downloads(
        name: str = Query("", description="Filter totals by package name"),
        days: int = Query(30, ge=1, le=365),
        limit: int = Query(20, ge=1, le=100, description="Top-package list size"),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Download counts: total, filtered total, and top packages."""
        _require_analytics()
        total = await _db_downloads.get_total_downloads()
        filtered = await _db_downloads.get_total_downloads(package_name=name) if name else total
        top = await _db_downloads.get_top_packages(days=days, limit=limit)
        return {
            "total_all_time": total,
            "total_filtered": filtered,
            "filter_name": name,
            "days": days,
            "top_packages": top,
        }

    @app.get("/v1/analytics/bandwidth", tags=["analytics"])
    async def analytics_bandwidth(
        name: str = Query("", description="Filter by package name"),
        days: int = Query(30, ge=1, le=365),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Bandwidth accounting: total bytes served + daily series."""
        _require_analytics()
        bw = await _db_downloads.get_bandwidth(package_name=name, days=days)
        return {"filter_name": name, "days": days, **bw}

    @app.get("/v1/analytics/platforms", tags=["analytics"])
    async def analytics_platforms(
        days: int = Query(30, ge=1, le=365),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Download distribution by (platform, arch) and by client version."""
        _require_analytics()
        platforms = await _db_downloads.get_platform_distribution(days=days)
        clients = await _db_downloads.get_client_versions(days=days)
        return {"days": days, "platforms": platforms, "client_versions": clients}

    @app.get("/v1/analytics/trends", tags=["analytics"])
    async def analytics_trends(
        name: str = Query("", description="Filter by package name"),
        days: int = Query(30, ge=1, le=365),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Time-series download counts (zero-filled daily buckets)."""
        _require_analytics()
        daily = await _db_downloads.get_daily_downloads(package_name=name, days=days)
        return {"filter_name": name, "days": days, "daily": daily}

    @app.post("/v1/telemetry", tags=["analytics"], status_code=204)
    async def submit_telemetry(payload: TelemetryPayload, request: Request):
        """Accept an opt-in, anonymous client telemetry ping.

        Clients only call this when CVCPKG_TELEMETRY=1 is set or the user
        runs ``cvcpkg telemetry send`` explicitly.  The payload carries no
        identifying information and nothing is derived from the connection
        (no address hash) -- see the Phase 2 privacy notes.
        """
        _check_rate_limit(request)
        if not _use_db or _db_telemetry is None:
            raise HTTPException(503, "telemetry requires the database backend")
        if len(payload.tools) > 16:
            raise HTTPException(422, "too many tool entries")
        await _db_telemetry.record(
            platform=payload.platform,
            arch=payload.arch,
            python_version=payload.python_version,
            cvcpkg_version=payload.cvcpkg_version,
            ci=payload.ci,
            tools=payload.tools,
        )
        return Response(status_code=204)

    @app.get("/v1/analytics/telemetry", tags=["analytics"])
    async def analytics_telemetry(
        days: int = Query(30, ge=1, le=365),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Aggregated opt-in telemetry: platform/python/client mix, CI share."""
        if not _use_db or _db_telemetry is None:
            raise HTTPException(503, "telemetry requires the database backend")
        summary = await _db_telemetry.get_summary(days=days)
        return {"days": days, **summary}

    # ── Admin dashboard UI (Phase 3) ────────────────────────

    # Per-process random fallback: if no real HMAC key is configured we must NOT
    # sign admin sessions with a publicly-known constant (that would let anyone
    # forge an admin cookie). A random per-process key keeps sessions valid
    # within a process while making forged cookies unverifiable.
    _fallback_admin_key = secrets.token_bytes(32)

    def _admin_session_key() -> bytes:
        state = _get_state()
        key = getattr(getattr(state, "tokens", None), "_hmac_key", b"")
        return key or _fallback_admin_key

    def _has_admin_session(request: Request) -> bool:
        from cvcpkg.server import admin_ui

        val = request.cookies.get(admin_ui._SESSION_COOKIE, "")
        return bool(val) and admin_ui.verify_session_value(_admin_session_key(), val)

    # ── OIDC provider registry (multi-issuer) ───────────────
    #
    # A cvcpkg instance can be an OIDC client of several issuers at once (tx.wtf
    # sites / federation rings).  The bare CVCPKG_OIDC_* vars are provider
    # "default" (back-compat); extras come from CVCPKG_OIDC_EXTRA_PROVIDERS
    # (JSON).  Identities are already namespaced by (issuer, subject), so this is
    # config + login-routing only.  Built once at startup — env does not change
    # under a running process.
    _oidc_providers_list = _oidc_load_providers()
    _oidc_providers_map = {p.id: p for p in _oidc_providers_list}

    def _oidc_enabled() -> bool:
        """True when at least one OIDC provider is fully configured (Phase 13)."""
        return bool(_oidc_providers_map)

    def _oidc_provider(pid: str):
        """Look up a configured provider by id, or None."""
        return _oidc_providers_map.get(pid)

    def _oidc_provider_choices() -> list[dict]:
        """``[{id, display_name, default}]`` for the picker / /v1/auth/providers.

        The default provider is listed FIRST and carries ``default: true``; the
        rest follow id-ordered.  The default is the conventional ``default``
        slug (the bare ``CVCPKG_OIDC_*`` provider), else the first configured
        provider.  ``cvcpkg login`` makes the marked provider the numeric prompt
        default, so pressing Enter picks the server's real default issuer
        instead of whichever id happens to sort first — without the marker the
        client cannot tell which provider is the default.
        """
        if not _oidc_providers_list:
            return []
        default_id = next(
            (p.id for p in _oidc_providers_list if p.id == "default"),
            _oidc_providers_list[0].id,
        )
        ordered = sorted(_oidc_providers_list, key=lambda p: (p.id != default_id, p.id))
        return [
            {"id": p.id, "display_name": p.display_name, "default": p.id == default_id}
            for p in ordered
        ]

    # Fail at construction, not at the first login.  A group map that grants a
    # role to a group every account already holds is not a login bug — it is a
    # server that is open to anyone who can sign up on the IdP, and it would
    # look completely healthy until someone tried it.  Registry validation also
    # refuses two providers that share an issuer (ambiguous callback routing).
    _oidc_problems = _oidc_validate_registry(_oidc_providers_list)
    if _oidc_problems:
        raise RuntimeError(
            "refusing to start — unsafe OIDC configuration:\n  " + "\n  ".join(_oidc_problems)
        )
    if _oidc_providers_list:
        for _p in _oidc_providers_list:
            logger.info(
                "OIDC provider %r enabled: issuer=%s client_id=%s default_role=%s",
                _p.id,
                _p.issuer,
                _p.client_id,
                _p.default_role or "(refuse)",
            )
    else:
        _bare = _OidcConfig.from_env()
        _missing = [
            var
            for var, val in (
                ("CVCPKG_OIDC_ISSUER", _bare.issuer),
                ("CVCPKG_OIDC_CLIENT_ID", _bare.client_id),
                ("CVCPKG_OIDC_CLIENT_SECRET", _bare.client_secret),
                ("CVCPKG_OIDC_REDIRECT_URL", _bare.redirect_url),
            )
            if not val
        ]
        # Only worth a line when it is half-configured — a deployment that has
        # set none of them has simply not opted in.
        if len(_missing) < 4:
            logger.warning(
                "OIDC login is DORMANT (/admin/oidc/login will 404): missing %s",
                ", ".join(_missing),
            )

    @app.get("/admin", tags=["admin"], response_class=HTMLResponse)
    async def admin_dashboard(request: Request):
        """Server-rendered admin overview (login page when unauthenticated)."""
        from cvcpkg import __version__ as _server_version
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )

        days = 30
        data: dict = {"days": days, "stats": {"version": _server_version, "packages_count": 0}}
        if _use_db:
            if _db_packages is not None:
                _pkgs, total_pkgs = await _db_packages.get_bundles(limit=1)
                data["stats"]["packages_count"] = total_pkgs
            if _db_downloads is not None:
                data["downloads"] = {
                    "total_all_time": await _db_downloads.get_total_downloads(),
                    "top_packages": await _db_downloads.get_top_packages(days=days, limit=15),
                }
                data["bandwidth"] = await _db_downloads.get_bandwidth(days=days)
                data["platforms"] = {
                    "platforms": await _db_downloads.get_platform_distribution(days=days),
                    "client_versions": await _db_downloads.get_client_versions(days=days),
                }
                data["trend_daily"] = await _db_downloads.get_daily_downloads(days=days)
            if _db_telemetry is not None:
                data["telemetry"] = await _db_telemetry.get_summary(days=days)
        return HTMLResponse(admin_ui.dashboard_html(data))

    @app.post("/admin/login", tags=["admin"], response_class=HTMLResponse)
    async def admin_login(request: Request, token: str = Form("")):
        """Exchange an admin API token for a signed session cookie."""
        from cvcpkg.server import admin_ui

        record = None
        if _use_db and _db_tokens is not None:
            record = await _db_tokens.verify(token)
        else:
            state = _get_state()
            record = state.tokens.verify(token)

        # A pre-rotation grace secret must not mint an admin session: the
        # cookie is a durable control-plane credential that outlives the
        # grace window, so accepting the old secret here would defeat
        # rotation as a leak remediation (the bearer-token control-plane
        # guards already reject grace secrets).
        if record is None or record.role != TokenRole.admin or record.via_previous_hash:
            return HTMLResponse(
                admin_ui.login_html(
                    error="Invalid token or not an admin token.", oidc_enabled=_oidc_enabled()
                ),
                status_code=401,
            )

        if _use_db and _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.login,
                actor=record.name,
                target="admin-ui",
                detail="admin dashboard login (bearer token)",
            )

        resp = RedirectResponse("/admin", status_code=303)
        resp.set_cookie(
            admin_ui._SESSION_COOKIE,
            admin_ui.make_session_value(_admin_session_key()),
            max_age=admin_ui._session_ttl_seconds(),
            **admin_ui.session_cookie_kwargs(request=request),
        )
        return resp

    # ── OIDC login (Phase 13) ───────────────────────────────
    #
    # Human users authenticate against an external OIDC provider; the
    # callback maps their claims onto a cvcpkg role and mints the same
    # signed admin session cookie the token login uses.  HMAC tokens stay
    # the mechanism for machines.

    def _resolve_login_provider(pid: str):
        """Pick the OIDC provider for a login leg.

        Returns ``(provider, picker_needed)``.  ``picker_needed`` is True only
        when several providers are configured and the caller named none — the
        route then renders a chooser instead of guessing.  An explicit but
        unknown id is a hard 400 (never a silent fall-through to ``default``).
        """
        pid = (pid or "").strip()
        if pid:
            p = _oidc_provider(pid)
            if p is None:
                raise HTTPException(400, f"unknown OIDC provider {pid!r}")
            return p, False
        if len(_oidc_providers_list) == 1:
            return _oidc_providers_list[0], False
        return None, True

    @app.get("/admin/oidc/login", tags=["admin"])
    async def admin_oidc_login(request: Request, next: str = "/admin", provider: str = Query("")):
        """Begin the OIDC authorization-code flow (state + nonce + PKCE)."""
        import secrets as _secrets

        from cvcpkg.server import admin_ui
        from cvcpkg.server import oidc as _oidc

        if not _oidc_enabled():
            raise HTTPException(404, "OIDC is not configured on this server")

        cfg, picker_needed = _resolve_login_provider(provider)
        if picker_needed:
            # >1 provider and none chosen — let the human pick which ring.
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=True,
                    providers=_oidc_provider_choices(),
                    next=_safe_next(next),
                )
            )

        try:
            doc = await _oidc.discover(cfg)
        except Exception as exc:
            raise HTTPException(502, f"OIDC discovery failed: {exc}") from exc
        authorize = doc.get("authorization_endpoint")
        if not authorize:
            raise HTTPException(502, "OIDC discovery document has no authorization_endpoint")

        verifier, challenge = _oidc.new_pkce_pair()
        state = _secrets.token_urlsafe(16)
        nonce = _secrets.token_urlsafe(16)
        # `next` rides inside the SIGNED transaction cookie, and is validated
        # against a two-entry allow-list on the way out — never echoed from the
        # query string, which would make this an open redirect.  `provider` also
        # rides in the SIGNED txn: the callback picks the issuer from the cookie,
        # never from its own query, so an attacker cannot pair issuer A's code
        # with provider B's client secret (an OAuth mix-up).
        txn = _oidc.sign_txn(
            _admin_session_key(),
            {
                "state": state,
                "verifier": verifier,
                "nonce": nonce,
                "next": _safe_next(next),
                "provider": cfg.id,
            },
        )

        url = _oidc.build_authorize_url(
            authorize, cfg, state=state, nonce=nonce, challenge=challenge
        )
        resp = RedirectResponse(url, status_code=303)
        # The PKCE verifier must never ride in `state` (visible to the IdP and
        # the address bar) — keep it in an HttpOnly transaction cookie.
        resp.set_cookie(
            _oidc._TXN_COOKIE,
            txn,
            max_age=_oidc._TXN_TTL_SECONDS,
            **admin_ui.session_cookie_kwargs(path="/", request=request),
        )
        return resp

    @app.get("/admin/oidc/callback", tags=["admin"], response_class=HTMLResponse)
    async def admin_oidc_callback(
        request: Request,
        code: str = Query(""),
        state: str = Query(""),
        error: str = Query(""),
    ):
        """Complete the OIDC flow and establish an admin session."""
        from cvcpkg.server import admin_ui
        from cvcpkg.server import oidc as _oidc

        if not _oidc_enabled():
            raise HTTPException(404, "OIDC is not configured on this server")

        if error:
            return HTMLResponse(
                admin_ui.login_html(error=f"identity provider returned: {error}"),
                status_code=401,
            )

        txn = _oidc.verify_txn(_admin_session_key(), request.cookies.get(_oidc._TXN_COOKIE, ""))
        if not txn:
            return HTMLResponse(
                admin_ui.login_html(error="login session expired — please try again."),
                status_code=400,
            )
        # CSRF: the state echoed by the IdP must match the one we signed.
        if not code or not state or not secrets.compare_digest(state, str(txn.get("state", ""))):
            return HTMLResponse(
                admin_ui.login_html(error="invalid OIDC state — login refused."),
                status_code=400,
            )
        # Which issuer this code belongs to comes ONLY from the signed txn — see
        # the mix-up note on admin_oidc_login.  Pre-multi-issuer txns have no
        # "provider" key and resolve to "default".
        cfg = _oidc_provider(str(txn.get("provider") or "default"))
        if cfg is None:
            return HTMLResponse(
                admin_ui.login_html(
                    error="login provider is no longer configured — please try again.",
                    oidc_enabled=True,
                ),
                status_code=400,
            )

        try:
            doc = await _oidc.discover(cfg)
            tokens = await _oidc.exchange_code(
                doc["token_endpoint"], cfg, code=code, verifier=str(txn.get("verifier", ""))
            )
            claims = await _oidc.fetch_userinfo(
                doc["userinfo_endpoint"], tokens.get("access_token", "")
            )
        except Exception as exc:
            return HTMLResponse(
                admin_ui.login_html(error=f"OIDC exchange failed: {exc}"),
                status_code=502,
            )

        # The nonce was minted on the authorize leg and carried in the signed
        # txn cookie.  It is enforce-if-present: an IdP that echoes a nonce must
        # echo ours (a different one is a refused mix-up), but one that returns
        # no nonce is not refused on that basis — the state nonce + single-use
        # signed txn cookie + PKCE already bind this callback to this attempt.
        # Some OpenID providers never carry a nonce back (tx.wtf's daggerhart OP
        # is one); fail-closed here would refuse every otherwise-valid login.
        # See oidc.nonce_ok for what this does and does not prove.
        if not _oidc.nonce_ok(tokens.get("id_token", ""), str(txn.get("nonce", ""))):
            return HTMLResponse(
                admin_ui.login_html(error="OIDC nonce mismatch — login refused."),
                status_code=400,
            )

        role = _oidc.map_claims_to_role(claims, cfg)
        subject = _oidc.claims_subject(claims)
        if role is None:
            # Authenticated with the IdP, entitled to nothing here.  Only
            # reachable when CVCPKG_OIDC_DEFAULT_ROLE is unset, which is the
            # refuse-by-default posture.
            return HTMLResponse(
                admin_ui.login_html(
                    error=(
                        f"{subject or 'this account'} is not authorized for cvcpkg "
                        "(no group mapping, and no default role is configured)."
                    ),
                    oidc_enabled=_oidc_enabled(),
                    providers=_oidc_provider_choices(),
                ),
                status_code=403,
            )

        # Every authenticated principal gets a *user* session, whatever their
        # role.  This is what makes publisher and reader mean something in a
        # browser instead of only on the server.
        principal = None
        if _use_db and _db_principals is not None:
            principal, email_changed = await _db_principals.upsert_from_claims(
                cfg.issuer, str(claims.get("sub") or subject), claims, role
            )
            # Refuse here, ahead of the audit row, the session mint and BOTH
            # cookies.  Without this a disabled principal completes the login:
            # a non-admin loops silently between /account and /login with a
            # success row in the audit log, and a disabled ADMIN gets the
            # dashboard back — the admin cookie is subject-less, so nothing
            # downstream rechecks — and can re-enable themselves.
            if principal.disabled:
                if _db_audit is not None:
                    await _db_audit.record(
                        action=AuditAction.login,
                        actor=principal.name,
                        target="account",
                        detail=f"OIDC login REFUSED: principal disabled (role={role})",
                    )
                return HTMLResponse(
                    admin_ui.login_html(
                        error="This account has been disabled.",
                        oidc_enabled=_oidc_enabled(),
                        providers=_oidc_provider_choices(),
                    ),
                    status_code=403,
                )
            if _db_audit is not None:
                await _db_audit.record(
                    action=AuditAction.login,
                    actor=principal.name,
                    target="account",
                    detail=(
                        f"OIDC login role={role}"
                        + (" EMAIL-CHANGED-ON-EXISTING-SUBJECT" if email_changed else "")
                    ),
                )

        dest = _safe_next(str(txn.get("next", "") or "/account"))
        if role != "admin" and dest == "/admin":
            # Signed in fine, but the dashboard is admin-only.  Send them to
            # the surface they *can* use rather than a dead end.
            dest = "/account"

        resp = RedirectResponse(dest, status_code=303)

        if principal is not None and _db_sessions is not None:
            cookie = await _db_sessions.mint(
                principal,
                role,
                ttl_seconds=admin_ui._session_ttl_seconds(),
                device_label=(request.headers.get("user-agent") or "")[:128],
                ip=(request.client.host if request.client else ""),
            )
            resp.set_cookie(
                _sessions_mod.COOKIE_NAME,
                cookie,
                max_age=admin_ui._session_ttl_seconds(),
                **admin_ui.session_cookie_kwargs(path="/", request=request),
            )

        # The admin cookie is minted only for admins, and remains a separate
        # credential on its own path.  _has_admin_session never learned about
        # the user session, so a publisher holding one still cannot reach
        # /admin — the dashboard's gate is unchanged.
        if role == "admin":
            resp.set_cookie(
                admin_ui._SESSION_COOKIE,
                admin_ui.make_session_value(_admin_session_key()),
                max_age=admin_ui._session_ttl_seconds(),
                **admin_ui.session_cookie_kwargs(request=request),
            )
        resp.delete_cookie(_oidc._TXN_COOKIE, path="/admin")
        resp.delete_cookie(_oidc._TXN_COOKIE, path="/")
        return resp

    @app.post("/admin/logout", tags=["admin"])
    async def admin_logout():
        from cvcpkg.server import admin_ui

        resp = RedirectResponse("/admin", status_code=303)
        resp.delete_cookie(admin_ui._SESSION_COOKIE, path="/admin")
        return resp

    @app.get("/admin/packages", tags=["admin"], response_class=HTMLResponse)
    async def admin_packages_page(request: Request, q: str = Query("")):
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )
        pkgs: list = []
        total = 0
        if _use_db and _db_packages is not None:
            pkgs, total = await _db_packages.get_bundles(search=q, include_yanked=True, limit=200)
        return HTMLResponse(
            admin_ui.packages_html(pkgs, total, q=q, csrf_for=_csrf_for(_admin_csrf_sid(request)))
        )

    @app.post("/admin/packages/action", tags=["admin"])
    async def admin_packages_action(
        request: Request,
        action: str = Form(...),
        name: str = Form(...),
        version: str = Form(...),
        platform: str = Form(""),
        arch: str = Form(""),
        build_type: str = Form(""),
        link: str = Form(""),
    ):
        if not _has_admin_session(request):
            raise HTTPException(403, "admin session required")
        _check_csrf(
            request,
            _admin_csrf_sid(request),
            _csrf_mod.REF_ADMIN_PACKAGE_ACTION,
            str((await request.form()).get(_csrf_mod.FIELD, "")),
        )
        if not _use_db or _db_packages is None:
            raise HTTPException(503, "package management requires the database backend")
        if action not in ("yank", "unyank", "delete"):
            raise HTTPException(422, f"unknown action: {action}")

        kwargs = dict(
            platform=platform or None,
            arch=arch or None,
            build_type=build_type or None,
            link=link or None,
        )
        audit_action = {
            "yank": AuditAction.yank,
            "unyank": AuditAction.unyank,
            "delete": AuditAction.delete,
        }[action]
        async with _audit_txn(
            audit_action,
            "admin-ui",
            f"{name}=={version}",
            f"{platform}/{arch}/{build_type}/{link} via /admin",
        ):
            if action == "yank":
                changed = [
                    b
                    for b in await _db_packages.variants(name, version, **kwargs)
                    if not b["yanked"]
                ]
                await _db_packages.yank(name, version, actor="admin-ui", **kwargs)
            elif action == "unyank":
                changed = [
                    b for b in await _db_packages.variants(name, version, **kwargs) if b["yanked"]
                ]
                await _db_packages.unyank(name, version, actor="admin-ui", **kwargs)
            else:
                # delete() narrows by platform/link only (matches /v1 delete API).
                changed = await _db_packages.delete(
                    name,
                    version,
                    platform=platform or None,
                    link=link or None,
                    storage_uri=_get_state().storage_uri,
                    deleted_by="admin-ui",
                )
                await _release_org_storage(changed)
        await emit_package_events(
            {"yank": "package.yanked", "unyank": "package.unyanked"}.get(action, "package.deleted"),
            changed,
            actor="admin-ui",
            reason="deleted" if action == "delete" else "",
        )
        return RedirectResponse("/admin/packages", status_code=303)

    @app.get("/admin/tokens", tags=["admin"], response_class=HTMLResponse)
    async def admin_tokens_page(request: Request):
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )
        tokens: list = []
        if _use_db and _db_tokens is not None:
            tokens = await _db_tokens.list_tokens()
        return HTMLResponse(
            admin_ui.tokens_html(tokens, csrf_for=_csrf_for(_admin_csrf_sid(request)))
        )

    @app.post("/admin/tokens/create", tags=["admin"], response_class=HTMLResponse)
    async def admin_tokens_create(
        request: Request,
        name: str = Form(...),
        role: str = Form("publisher"),
    ):
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            raise HTTPException(403, "admin session required")
        _check_csrf(
            request,
            _admin_csrf_sid(request),
            _csrf_mod.REF_ADMIN_TOKEN_CREATE,
            str((await request.form()).get(_csrf_mod.FIELD, "")),
        )
        if not _use_db or _db_tokens is None:
            raise HTTPException(503, "token management requires the database backend")
        # The dashboard mint path applied only .strip(), while every other mint
        # path validates.  A token name is the org-membership key, so a name
        # with a space or a lookalike unicode character is an identity that
        # cannot be typed back into `cvcpkg org add-member`.
        if not _is_valid_identifier(name.strip()):
            tokens = await _db_tokens.list_tokens()
            return HTMLResponse(
                admin_ui.tokens_html(
                    tokens,
                    error=(
                        "invalid token name: must start with a letter or underscore "
                        "and contain only letters, digits, underscores or hyphens."
                    ),
                    csrf_for=_csrf_for(_admin_csrf_sid(request)),
                ),
                status_code=422,
            )
        try:
            role_val = TokenRole(role)
        except ValueError:
            raise HTTPException(422, f"unknown role: {role}") from None
        try:
            async with _audit_txn(
                AuditAction.token_create,
                "admin-ui",
                name.strip(),
                f"role={role_val.value} via /admin",
            ):
                raw = await _db_tokens.create(name.strip(), role_val)
        except Exception as exc:
            # create (or its atomic audit) failed — nothing committed.
            tokens = await _db_tokens.list_tokens()
            return HTMLResponse(
                admin_ui.tokens_html(
                    tokens,
                    error=f"create failed: {exc}",
                    csrf_for=_csrf_for(_admin_csrf_sid(request)),
                ),
                status_code=409,
            )
        tokens = await _db_tokens.list_tokens()
        return HTMLResponse(
            admin_ui.tokens_html(
                tokens,
                new_token=(name.strip(), raw),
                csrf_for=_csrf_for(_admin_csrf_sid(request)),
            )
        )

    @app.post("/admin/tokens/revoke", tags=["admin"])
    async def admin_tokens_revoke(request: Request, name: str = Form(...)):
        if not _has_admin_session(request):
            raise HTTPException(403, "admin session required")
        _check_csrf(
            request,
            _admin_csrf_sid(request),
            _csrf_mod.REF_ADMIN_TOKEN_REVOKE,
            str((await request.form()).get(_csrf_mod.FIELD, "")),
        )
        if not _use_db or _db_tokens is None:
            raise HTTPException(503, "token management requires the database backend")
        async with _audit_txn(AuditAction.token_revoke, "admin-ui", name, "via /admin") as ac:
            ok = await _db_tokens.revoke(name)
            if not ok:
                ac.skip = True  # nothing revoked → no audit entry (unchanged behaviour)
        return RedirectResponse("/admin/tokens", status_code=303)

    @app.get("/admin/audit", tags=["admin"], response_class=HTMLResponse)
    async def admin_audit_page(request: Request, verify: str = Query("")):
        from cvcpkg.server import admin_ui

        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )
        entries: list = []
        total = 0
        chain = None
        if _use_db and _db_audit is not None:
            entries, total = await _db_audit.entries(limit=100)
            # Show newest first regardless of the store's natural order.
            if entries and entries[0].id < entries[-1].id:
                entries = list(reversed(entries))
            if verify:
                chain = await _db_audit.verify_chain()
        return HTMLResponse(admin_ui.audit_html(entries, total, chain=chain))

    # ── Admin settings ──────────────────────────────────────

    async def _admin_settings_report() -> dict:
        """Each server-wide setting's value in force and where it came from."""
        stored = await _db_settings.get_all() if _settings_in_db() else {}
        settings: dict[str, dict] = {}
        for key, (_glob, env_var) in _SERVER_SETTINGS.items():
            fallback = {"value": _env_setting(key), "source": _SERVER_SETTING_SOURCES[key]}
            row = stored.get(key)
            if row is None:
                settings[key] = {**fallback, "env_var": env_var}
                continue
            settings[key] = {
                "value": row.value,
                "source": "db",
                "env_var": env_var,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                "updated_by": row.updated_by,
                # What applies again if the stored value is dropped (PATCH null).
                "fallback": fallback,
            }
        return {
            **{key: entry["value"] for key, entry in settings.items()},
            "max_upload_bytes": MAX_UPLOAD_BYTES,
            "rate_limit_rpm": RATE_LIMIT_RPM,
            "persistent": _settings_in_db(),
            "settings": settings,
        }

    @app.get("/v1/admin/settings", tags=["admin"])
    async def get_admin_settings(
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Return current server-wide settings (admin-only).

        The top-level keys keep their old shape (the value in force).
        ``settings`` adds, for each setting a PATCH can change, its ``source``:
        ``db`` (an admin stored it), ``env`` (its env var), ``default``, or
        ``runtime`` (changed in memory on a mirror or a server without the
        database).  ``persistent`` says whether a PATCH here is stored.
        """
        return await _admin_settings_report()

    @app.patch("/v1/admin/settings", tags=["admin"])
    async def update_admin_settings(
        request: Request,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Update server-wide settings (admin-only).

        Accepts a JSON object with one or more of
        ``global_cache_storage_limit_bytes`` and ``org_storage_limit_bytes``,
        each a byte count, a size such as ``"250GiB"``, or ``null`` to drop the
        stored value so the env var (or the default) applies again.

        On a server with the database that is not a mirror, the values are
        stored in ``server_settings``: they win over the env vars and survive
        restarts and deploys.  A mirror, or a server without the database,
        changes them in memory only, until the next restart, and refuses
        ``null``.
        """
        try:
            body = await request.json()
        except ValueError as exc:
            raise HTTPException(422, "request body must be a JSON object") from exc
        if not isinstance(body, dict):
            raise HTTPException(422, "request body must be a JSON object")
        unknown = sorted(set(body) - set(_SERVER_SETTINGS))
        if unknown:
            raise HTTPException(
                422,
                f"not a setting this endpoint changes: {', '.join(unknown)} "
                f"(it changes {', '.join(_SERVER_SETTINGS)})",
            )
        if not body:
            raise HTTPException(422, "no recognised settings in request body")
        persist = _settings_in_db()
        changed: dict[str, int | None] = {}
        for key, raw in body.items():
            if raw is None:
                if not persist:
                    raise HTTPException(
                        422,
                        f"{key}: null drops a stored value, and this server stores none "
                        "(it is a mirror or has no database)",
                    )
                changed[key] = None
            else:
                changed[key] = _parse_setting_value(key, raw)
        async with _audit_txn(
            AuditAction.admin_settings_update,
            actor.name,
            "settings",
        ) as ac:
            for key, val in changed.items():
                if not persist:
                    globals()[_SERVER_SETTINGS[key][0]] = val
                    _SERVER_SETTING_SOURCES[key] = "runtime"
                elif val is None:
                    await _db_settings.unset(key)
                else:
                    await _db_settings.set(key, val, actor.name)
            ac.detail = f"{changed} stored={'db' if persist else 'memory'}"
        return {"message": "settings updated", "updated": changed, "persisted": persist}

    # ── Org HTML pages ──────────────────────────────────────

    @app.get("/orgs", response_class=HTMLResponse, include_in_schema=False)
    async def orgs_listing_page():
        from cvcpkg.server.landing import orgs_listing_html

        return HTMLResponse(orgs_listing_html())

    @app.get("/org/{slug}", response_class=HTMLResponse, include_in_schema=False)
    async def org_detail_page(slug: str):
        from cvcpkg.server.landing import org_detail_html

        return HTMLResponse(org_detail_html(slug))

    async def _can_manage_org(slug: str, principal) -> bool:
        """True if *principal* owns *slug* or is a global admin.

        Org ownership is the authority here — a person who is only a global
        ``reader`` but an owner of this org may still manage its members.
        """
        if principal is None or not _use_db or _db_orgs is None:
            return False
        if str(principal.last_role) == TokenRole.admin.value:
            return True
        return await _db_orgs.is_owner(slug, principal.name)

    @app.get("/org/{slug}/manage", response_class=HTMLResponse, include_in_schema=False)
    async def org_manage_page(request: Request, slug: str):
        """Owner-facing member management (browser session; no bearer token)."""
        from cvcpkg.server import account_ui
        from cvcpkg.server.landing import org_manage_html

        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse(f"/login?next=/org/{slug}/manage", status_code=303)
        row, principal = resolved
        org = await _db_orgs.get(slug)
        if org is None:
            raise HTTPException(404, f"organization '{slug}' not found")
        if not await _can_manage_org(slug, principal):
            return HTMLResponse(
                account_ui.message_html(
                    "Not authorized",
                    f"You must be an owner of '{slug}' to manage its members.",
                ),
                status_code=403,
            )
        members = await _annotate_members(await _db_orgs.get_members(slug))
        # The autocomplete roster is a people-directory (roadmap §4.1/§6): only a
        # global admin sees the full principal list. A plain org owner types the
        # username, which _validate_new_member checks server-side.
        principals: list[str] = []
        if str(principal.last_role) == TokenRole.admin.value and _db_principals is not None:
            principals = [p.name for p in await _db_principals.list_all()]
        csrf_for = _csrf_for(str(row.id))
        return HTMLResponse(
            org_manage_html(
                slug,
                org=org,
                members=members,
                principals=principals,
                csrf_add=csrf_for(_csrf_mod.REF_ORG_ADD_MEMBER),
                csrf_remove=csrf_for(_csrf_mod.REF_ORG_REMOVE_MEMBER),
                field=_csrf_mod.FIELD,
                flash=account_ui.take_flash(str(row.id)),
            )
        )

    @app.post("/org/{slug}/members", include_in_schema=False)
    async def org_manage_add_member(
        request: Request,
        slug: str,
        token_name: str = Form(""),
        principal_kind: str = Form("auto"),
        role: str = Form("member"),
    ):
        from cvcpkg.server import account_ui

        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse(f"/login?next=/org/{slug}/manage", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_ORG_ADD_MEMBER, str(form.get(_csrf_mod.FIELD, ""))
        )
        if not await _can_manage_org(slug, principal):
            raise HTTPException(403, "only org owners or admins can manage members")

        member = (token_name or "").strip()
        kind = principal_kind if principal_kind in ("auto", "user", "token") else "auto"
        try:
            org_role = OrgRole(role)
        except ValueError:
            account_ui.put_flash(str(row.id), "is-danger is-light", f"Unknown role '{role}'.")
            return RedirectResponse(f"/org/{slug}/manage", status_code=303)
        try:
            await _validate_new_member(member, kind)
            async with _audit_txn(
                AuditAction.org_add_member,
                principal.name,
                slug,
                f"member={member} role={org_role.value} kind={kind} via /org/manage",
            ):
                added = await _db_orgs.add_member(slug, member, org_role)
            if not added:
                account_ui.put_flash(
                    str(row.id), "is-warning is-light", f"'{member}' is already a member."
                )
            else:
                account_ui.put_flash(
                    str(row.id), "is-success", f"Added '{member}' as {org_role.value}."
                )
        except HTTPException as exc:
            account_ui.put_flash(str(row.id), "is-danger is-light", _esc_text(exc.detail))
        except ValueError as exc:
            account_ui.put_flash(str(row.id), "is-danger is-light", _esc_text(str(exc)))
        return RedirectResponse(f"/org/{slug}/manage", status_code=303)

    @app.post("/org/{slug}/members/remove", include_in_schema=False)
    async def org_manage_remove_member(
        request: Request,
        slug: str,
        token_name: str = Form(""),
    ):
        from cvcpkg.server import account_ui

        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse(f"/login?next=/org/{slug}/manage", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request,
            str(row.id),
            _csrf_mod.REF_ORG_REMOVE_MEMBER,
            str(form.get(_csrf_mod.FIELD, "")),
        )
        if not await _can_manage_org(slug, principal):
            raise HTTPException(403, "only org owners or admins can manage members")
        member = (token_name or "").strip()
        try:
            async with _audit_txn(
                AuditAction.org_remove_member,
                principal.name,
                slug,
                f"member={member} via /org/manage",
            ):
                removed = await _db_orgs.remove_member(slug, member)
            if removed:
                account_ui.put_flash(str(row.id), "is-success", f"Removed '{member}'.")
            else:
                account_ui.put_flash(
                    str(row.id), "is-warning is-light", f"'{member}' is not a member."
                )
        except ValueError as exc:
            account_ui.put_flash(str(row.id), "is-danger is-light", _esc_text(str(exc)))
        return RedirectResponse(f"/org/{slug}/manage", status_code=303)

    # ── CLI login broker (roadmap Stage 3) ──────────────────────
    #
    # cvcpkg.org acts as a small first-party authorization server so interactive
    # users stop hand-cutting API tokens.  The CLI obtains an opaque ``cvcses_``
    # session by one of two grants — device pairing (headless) or loopback
    # authorization code (desktop) — both resolving to one principal identity.
    # Machines keep using ``cvctok_`` tokens, unchanged.

    def _cli_cfg() -> dict:
        def _int(name: str, default: int) -> int:
            try:
                return int(os.environ.get(name, "") or default)
            except ValueError:
                return default

        return {
            "access_ttl": _int("CVCPKG_SESSION_TTL_SECONDS", 12 * 3600),
            "refresh_ttl": _int("CVCPKG_REFRESH_TTL_SECONDS", 30 * 86400),
            "max_lifetime": _int("CVCPKG_SESSION_MAX_LIFETIME_SECONDS", 7 * 86400),
            "max_role": (os.environ.get("CVCPKG_CLI_MAX_ROLE", "admin") or "admin").strip(),
            "pairing_ttl": _int("CVCPKG_CLI_PAIRING_TTL_SECONDS", 600),
            "poll_interval": _int("CVCPKG_CLI_POLL_INTERVAL", 5),
        }

    def _cli_ceiling(principal_role: str) -> TokenRole:
        """The highest role a CLI session for this principal may hold."""
        try:
            base = TokenRole(principal_role)
        except ValueError:
            base = TokenRole.reader
        try:
            cap = TokenRole(_cli_cfg()["max_role"])
        except ValueError:
            cap = TokenRole.admin
        return _principals_mod.min_role(base, cap)

    def _clamp_cli_role(requested: str, principal_role: str) -> TokenRole:
        """Least privilege by default (roadmap §0/§9).

        An unspecified or unrecognised role yields the **floor** (``reader``),
        never the ceiling — a bare ``cvcpkg login`` must not silently mint an
        admin session for an admin-entitled principal.  An explicit role is
        honoured but only ever *narrowed* to the principal's ceiling.
        """
        if not requested:
            return TokenRole.reader
        try:
            want = TokenRole(requested)
        except ValueError:
            return TokenRole.reader
        return _principals_mod.min_role(want, _cli_ceiling(principal_role))

    def _allowed_cli_roles(principal_role: str) -> list[str]:
        ceiling = _cli_ceiling(principal_role)
        order = [TokenRole.reader, TokenRole.publisher, TokenRole.admin]
        rank = {TokenRole.reader: 0, TokenRole.publisher: 1, TokenRole.admin: 2}
        return [r.value for r in order if rank[r] <= rank[ceiling]]

    def _cli_token_response(minted, principal, *, device: str = "") -> dict:
        now = datetime.datetime.now(datetime.timezone.utc)
        return {
            "access_token": minted.access,
            "token_type": "Bearer",
            "expires_in": max(0, int((minted.expires_at - now).total_seconds())),
            "refresh_token": minted.refresh,
            # The role granted, as the OAuth scope (RFC 6749 §5.1: it may be
            # narrower than the one asked for).
            "scope": minted.role,
            "refresh_expires_in": max(0, int((minted.refresh_expires_at - now).total_seconds())),
            "max_lifetime_at": minted.max_lifetime_at.isoformat(),
            "principal": principal.name,
            "role": minted.role,
            "email": principal.email,
            "issuer": principal.issuer,
            "subject": principal.subject,
            "device": device,
            "session_id": minted.session_id,
        }

    def _require_broker_db():
        if not _use_db or _db_cli_auth is None or _db_sessions is None or _db_principals is None:
            raise HTTPException(501, "cvcpkg login requires the database backend")

    @app.post("/v1/auth/device", tags=["auth"])
    async def auth_device_start(body: DeviceAuthRequest, request: Request):
        """Begin a device-pairing login; returns a user code to approve."""
        _require_broker_db()
        if not _cli_auth_mod.CLI_CLIENTS.get(body.client_id, {}).get("pairing"):
            raise HTTPException(400, "unknown client_id")
        cfg = _cli_cfg()
        user_code = _pairing_mod.new_user_code()
        pairing_id = _pairing_mod.new_pairing_id()
        await _db_cli_auth.create_pairing(
            user_code=user_code,
            pairing_id=pairing_id,
            verifier_hash=body.verifier_hash,
            device_label=body.device_label,
            client_version=body.client_version,
            platform=body.platform,
            client_ip=(request.client.host if request.client else ""),
            requested_role=body.requested_role,
            ttl_seconds=cfg["pairing_ttl"],
            interval_seconds=cfg["poll_interval"],
        )
        base = os.environ.get("CVCPKG_PUBLIC_URL", "").rstrip("/")
        verification_uri = f"{base}/link" if base else "/link"
        return {
            "pairing_id": pairing_id,
            "user_code": user_code,
            "verification_uri": verification_uri,
            "verification_uri_complete": f"{verification_uri}?code={user_code}",
            "expires_in": cfg["pairing_ttl"],
            "interval": cfg["poll_interval"],
        }

    # RFC 6749 §5.1: a reply that carries (or refuses) tokens must not be cached.
    _no_store = {"Cache-Control": "no-store", "Pragma": "no-cache"}

    def _oauth_error(
        error: str,
        *,
        interval: int | None = None,
        status: int = 400,
        description: str = "",
    ):
        body: dict = {"error": error}
        if description:
            body["error_description"] = description
        if interval is not None:
            body["interval"] = interval
        return JSONResponse(status_code=status, content=body, headers=_no_store)

    @app.post("/v1/auth/device/token", tags=["auth"])
    async def auth_device_token(body: DevicePollRequest):
        """Poll for a paired session, or an OAuth-style pending/denied error."""
        _require_broker_db()
        row = await _db_cli_auth.pairing_by_id(body.pairing_id)
        if row is None:
            return _oauth_error("expired_token")
        # The verifier proves this poller is the device that started the pairing.
        if not _pairing_mod.verifier_matches(body.verifier, row.verifier_hash):
            return _oauth_error("access_denied")
        # The pairing TTL bounds the WHOLE window, approval included — an
        # approved-but-forgotten code must not be collectible days later.
        if _pairing_expired(row):
            return _oauth_error("expired_token")
        if row.status == "denied":
            return _oauth_error("access_denied")
        if row.status == "pending":
            # RFC 8628 §3.5: refuse polls faster than the interval, backing off.
            too_fast, interval = await _db_cli_auth.note_poll(row.id)
            return _oauth_error(
                "slow_down" if too_fast else "authorization_pending", interval=interval
            )
        if row.status != "approved":
            return _oauth_error("expired_token")
        # Approved: mint on collection, exactly once.
        if not await _db_cli_auth.collect_pairing(row.id):
            return _oauth_error("expired_token")
        principal = await _db_principals.by_id(row.principal_id)
        if principal is None or principal.disabled:
            return _oauth_error("access_denied")
        cfg = _cli_cfg()
        minted = await _db_sessions.mint_cli(
            principal,
            row.granted_role or "reader",
            ttl_seconds=cfg["access_ttl"],
            refresh_ttl_seconds=cfg["refresh_ttl"],
            max_lifetime_seconds=cfg["max_lifetime"],
            device_label=row.device_label,
            client_id="cvcpkg-cli",
            ip=row.client_ip,
        )
        if _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.login,
                actor=principal.name,
                target="cli",
                detail=f"device pairing collected (role={minted.role}, device={row.device_label})",
            )
        return _cli_token_response(minted, principal, device=row.device_label)

    @app.post("/v1/auth/device/cancel", tags=["auth"])
    async def auth_device_cancel(body: DevicePollRequest):
        _require_broker_db()
        row = await _db_cli_auth.pairing_by_id(body.pairing_id)
        if row is not None and _pairing_mod.verifier_matches(body.verifier, row.verifier_hash):
            await _db_cli_auth.deny_pairing(row.id)
        return Response(status_code=204)

    @app.get("/v1/auth/providers", tags=["auth"])
    async def auth_providers():
        """Enabled OIDC providers, so `cvcpkg login` can offer a `--provider` pick.

        ``[{id, display_name}]``; empty when the server is token-only.  No secrets
        or issuer URLs are exposed — just what a human needs to choose a ring.
        """
        return {"providers": _oidc_provider_choices()}

    def _oauth_issuer(request: Request) -> str:
        """This authorization server's issuer: ``CVCPKG_PUBLIC_URL``, else where it was reached.

        An OAuth client compares it, exactly, with the issuer it was given and
        with the ``iss`` of every authorization reply (RFC 8414 §3.3, RFC 9207),
        so a deployment sets ``CVCPKG_PUBLIC_URL``.
        """
        public = os.environ.get("CVCPKG_PUBLIC_URL", "").strip().rstrip("/")
        return public or str(request.base_url).rstrip("/")

    @app.get("/.well-known/oauth-authorization-server", tags=["auth"])
    @app.get("/.well-known/openid-configuration", tags=["auth"])
    async def oauth_metadata(request: Request):
        """OAuth 2.0 authorization server metadata (RFC 8414) for the CLI-login broker.

        The same document answers at ``openid-configuration``, where OpenID
        Connect clients look (Ariadne's ``oidc-sign-in`` among them; RFC 8414
        §5).  It is not an OpenID provider's: no ID token, no JWKS, no
        ``openid`` scope.  A client asks for a role as its scope instead.
        """
        if not (_use_db and _db_cli_auth is not None and _db_sessions is not None):
            raise HTTPException(404, "this server has no sign-in (it needs the database backend)")
        issuer = _oauth_issuer(request)
        return JSONResponse(
            {
                "issuer": issuer,
                "authorization_endpoint": f"{issuer}/v1/auth/authorize",
                "token_endpoint": f"{issuer}/v1/auth/token",
                "revocation_endpoint": f"{issuer}/v1/auth/token/revoke",
                "response_types_supported": ["code"],
                "response_modes_supported": ["query"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                "revocation_endpoint_auth_methods_supported": ["none"],
                "scopes_supported": list(_cli_auth_mod.SCOPES),
                "authorization_response_iss_parameter_supported": True,
            },
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.get("/v1/auth/authorize", tags=["auth"])
    async def auth_authorize(
        request: Request,
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        code_challenge: str = Query(...),
        code_challenge_method: str = Query("S256"),
        state: str = Query(""),
        response_type: str = Query("code"),
        scope: str = Query(""),
        role: str = Query(""),
        device: str = Query(""),
        provider: str = Query(""),
    ):
        """Loopback grant: park the request, then send the browser to sign in.

        ``role`` (the CLI's) or ``scope`` (an OAuth client's: the highest of
        ``reader``, ``publisher``, ``admin`` it names) picks the role asked
        for; ``role`` wins when both are given.
        """
        _require_broker_db()
        if client_id not in _cli_auth_mod.CLI_CLIENTS:
            raise HTTPException(400, "unknown client_id")
        if not _cli_auth_mod.redirect_ok(client_id, redirect_uri):
            raise HTTPException(
                400,
                "redirect_uri must be an http loopback-IP /callback, "
                "or a page registered for this client",
            )
        if code_challenge_method != "S256" or not _cli_auth_mod.valid_code_challenge(
            code_challenge
        ):
            raise HTTPException(400, "code_challenge must be S256 (43-char base64url)")
        # From here the redirect URI is known good, so errors go back to it
        # (RFC 6749 §4.1.2.1) and the client can say why.
        if response_type != "code":
            return _authorize_error(
                request,
                redirect_uri,
                state,
                "unsupported_response_type",
                "only 'code' is supported",
            )
        try:
            scope_role = _cli_auth_mod.role_from_scope(scope)
        except ValueError as exc:
            return _authorize_error(request, redirect_uri, state, "invalid_scope", str(exc))
        role = role or scope_role
        if role and role not in (r.value for r in TokenRole):
            raise HTTPException(400, f"unknown role: {role}")
        # A named provider is validated here so the CLI gets a clean 400 rather
        # than discovering the mistake mid-browser.  It rides the login-leg query
        # (and thence the signed OIDC txn); we do not persist it on the login txn.
        if provider and _oidc_provider(provider) is None:
            raise HTTPException(400, f"unknown OIDC provider {provider!r}")
        txn_id = _cli_auth_mod.new_txn_id()
        await _db_cli_auth.create_login_txn(
            txn_id=txn_id,
            client_id=client_id,
            redirect_uri=redirect_uri,
            cli_state=state,
            code_challenge=code_challenge,
            requested_role=role,
            device_label=device,
        )
        _login_next = f"/auth/oidc/login?next=/v1/auth/resume/{txn_id}"
        if provider:
            from urllib.parse import quote

            _login_next += f"&provider={quote(provider, safe='')}"
        return RedirectResponse(_login_next, status_code=303)

    def _authorize_error(request: Request, redirect_uri: str, state: str, error: str, why: str):
        """Send an authorization error back to a redirect URI already checked good."""
        from urllib.parse import urlencode

        params = {"error": error, "error_description": why}
        if state:
            params["state"] = state
        params["iss"] = _oauth_issuer(request)
        sep = "&" if "?" in redirect_uri else "?"
        return RedirectResponse(f"{redirect_uri}{sep}{urlencode(params)}", status_code=302)

    @app.get("/v1/auth/resume/{txn_id}", tags=["auth"])
    async def auth_resume(request: Request, txn_id: str):
        """After the browser signs in, issue the loopback code and bounce back."""
        _require_broker_db()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse(
                f"/auth/oidc/login?next=/v1/auth/resume/{txn_id}", status_code=303
            )
        _row, principal = resolved
        txn = await _db_cli_auth.take_login_txn(txn_id)
        if txn is None:
            raise HTTPException(400, "login request expired — run 'cvcpkg login' again")
        role = _clamp_cli_role(txn.requested_role, principal.last_role).value
        code = _cli_auth_mod.new_auth_code()
        await _db_cli_auth.create_auth_code(
            code=code,
            principal_id=principal.id,
            role=role,
            code_challenge=txn.code_challenge,
            redirect_uri=txn.redirect_uri,
            device_label=txn.device_label,
            client_id=txn.client_id,
        )
        from urllib.parse import urlencode

        sep = "&" if "?" in txn.redirect_uri else "?"
        # iss (RFC 9207) lets an OAuth client tell this server's reply from
        # another's; the metadata says it is always sent.
        params = urlencode({"code": code, "state": txn.cli_state, "iss": _oauth_issuer(request)})
        return RedirectResponse(f"{txn.redirect_uri}{sep}{params}", status_code=302)

    @app.post("/v1/auth/token", tags=["auth"])
    async def auth_token(
        grant_type: str = Form(...),
        code: str = Form(""),
        code_verifier: str = Form(""),
        client_id: str = Form(""),
        redirect_uri: str = Form(""),
        refresh_token: str = Form(""),
    ):
        """Exchange a loopback code, or rotate a refresh token, for a session.

        A public client names itself with ``client_id`` (no secret).  A code is
        redeemed only by the client it was issued to, and a refresh only by
        its session's client; a request without ``client_id`` is the CLI's.
        """
        _require_broker_db()
        if client_id and client_id not in _cli_auth_mod.CLI_CLIENTS:
            return _oauth_error("invalid_client", status=401, description="unknown client_id")
        cfg = _cli_cfg()
        if grant_type == "authorization_code":
            client_id = client_id or "cvcpkg-cli"
            row = await _db_cli_auth.redeem_auth_code(code)
            if row is None:
                return _oauth_error("invalid_grant")
            if not _cli_auth_mod.verify_pkce_s256(code_verifier, row.code_challenge):
                return _oauth_error("invalid_grant")
            if redirect_uri != row.redirect_uri:
                return _oauth_error("invalid_grant")
            if row.client_id and row.client_id != client_id:
                return _oauth_error("invalid_grant")
            principal = await _db_principals.by_id(row.principal_id)
            if principal is None or principal.disabled:
                return _oauth_error("invalid_grant")
            minted = await _db_sessions.mint_cli(
                principal,
                row.role,
                ttl_seconds=cfg["access_ttl"],
                refresh_ttl_seconds=cfg["refresh_ttl"],
                max_lifetime_seconds=cfg["max_lifetime"],
                device_label=row.device_label,
                client_id=client_id,
            )
            if _db_audit is not None:
                await _db_audit.record(
                    action=AuditAction.login,
                    actor=principal.name,
                    target="cli",
                    detail=(
                        f"loopback login (role={minted.role}, device={row.device_label}, "
                        f"client={client_id})"
                    ),
                )
            return JSONResponse(
                _cli_token_response(minted, principal, device=row.device_label),
                headers=_no_store,
            )
        if grant_type == "refresh_token":
            minted = await _db_sessions.rotate(
                refresh_token,
                ttl_seconds=cfg["access_ttl"],
                refresh_ttl_seconds=cfg["refresh_ttl"],
                client_id=client_id,
            )
            if minted is None:
                return _oauth_error("invalid_grant")
            principal = await _db_principals.by_name(minted.principal_name)
            if principal is None:
                return _oauth_error("invalid_grant")
            return JSONResponse(_cli_token_response(minted, principal), headers=_no_store)
        return _oauth_error("unsupported_grant_type")

    @app.post("/v1/auth/token/revoke", tags=["auth"])
    async def auth_token_revoke(
        token: str = Form(""),
        token_type_hint: str = Form(""),
        client_id: str = Form(""),
    ):
        """Revoke a sign-in by one of its tokens (RFC 7009), for a client signing out.

        The ``cvcses_`` access or ``cvcref_`` refresh token is the proof, as
        ``/v1/auth/revoke``'s bearer is; the whole sign-in goes (every rotation
        of it).  Any other token, or one already dead, answers 200 too
        (RFC 7009 §2.2): an API token is revoked on the account page.
        ``token_type_hint`` is accepted and not needed: the prefix says which.
        """
        _require_broker_db()
        del token_type_hint
        if client_id and client_id not in _cli_auth_mod.CLI_CLIENTS:
            return _oauth_error("invalid_client", status=401, description="unknown client_id")
        outcome = await _db_sessions.revoke_by_token(token, client_id=client_id)
        if outcome == "other_client":
            return _oauth_error(
                "unauthorized_client", description="the token was issued to another client"
            )
        return Response(status_code=200, headers=_no_store)

    @app.post("/v1/auth/revoke", tags=["auth"])
    async def auth_revoke(
        body: RevokeRequest,
        actor: TokenRecord = Depends(
            require_role(TokenRole.reader, TokenRole.publisher, TokenRole.admin)
        ),
    ):
        """Sign out: revoke this session, or every session for the principal."""
        _require_broker_db()
        if body.all and actor.principal_id is not None:
            n = await _db_sessions.revoke_all_for_principal(actor.principal_id)
            return {"revoked": n}
        if actor.session_id is not None:
            await _db_sessions.revoke(actor.session_id, principal_id=actor.principal_id)
        return Response(status_code=204)

    @app.get("/v1/auth/whoami", tags=["auth"])
    async def auth_whoami(
        actor: TokenRecord = Depends(
            require_role(TokenRole.reader, TokenRole.publisher, TokenRole.admin)
        ),
    ):
        """Identify the caller — the first consumer the reader role has ever had."""
        orgs: list[dict] = []
        if _use_db and _db_orgs is not None:
            for slug in sorted(await _db_orgs.member_org_slugs(actor.name)):
                is_owner = await _db_orgs.is_owner(slug, actor.name)
                orgs.append({"slug": slug, "role": "owner" if is_owner else "member"})
        issuer = subject = ""
        if actor.principal_id is not None and _use_db and _db_principals is not None:
            p = await _db_principals.by_id(actor.principal_id)
            if p is not None:
                issuer, subject = p.issuer, p.subject
        return {
            "name": actor.name,
            "role": actor.role.value,
            "kind": actor.credential_kind,
            "principal": actor.name if actor.credential_kind in ("session", "delegated") else "",
            "email": actor.email,
            "issuer": issuer,
            "subject": subject,
            "device": actor.credential_name if actor.credential_kind == "token" else "",
            "session_id": actor.session_id,
            "expires_at": actor.expires_at.isoformat() if actor.expires_at else "",
            "orgs": orgs,
        }

    @app.get("/v1/auth/devices", tags=["auth"])
    async def auth_devices(
        actor: TokenRecord = Depends(
            require_role(TokenRole.reader, TokenRole.publisher, TokenRole.admin)
        ),
    ):
        _require_broker_db()
        if actor.principal_id is None:
            return {"devices": []}
        rows = await _db_sessions.list_for_principal(actor.principal_id)
        return {
            "devices": [
                {
                    "session_id": r.id,
                    "device_label": r.device_label,
                    "client_id": r.client_id,
                    "ip_at_issue": r.ip_at_issue,
                    "issued_at": r.issued_at.isoformat() if r.issued_at else "",
                    "expires_at": r.expires_at.isoformat() if r.expires_at else "",
                    "current": r.id == actor.session_id,
                }
                for r in rows
            ]
        }

    @app.delete("/v1/auth/devices/{session_id}", tags=["auth"])
    async def auth_device_revoke(
        session_id: int,
        actor: TokenRecord = Depends(
            require_role(TokenRole.reader, TokenRole.publisher, TokenRole.admin)
        ),
    ):
        _require_broker_db()
        if actor.principal_id is None:
            raise HTTPException(403, "not a principal session")
        await _db_sessions.revoke(session_id, principal_id=actor.principal_id)
        return Response(status_code=204)

    # ── Browser approval pages for device pairing (/link) ───────

    def _elapsed_seconds(created) -> int:
        if created is None:
            return 0
        if created.tzinfo is None:
            created = created.replace(tzinfo=datetime.timezone.utc)
        return max(0, int((datetime.datetime.now(datetime.timezone.utc) - created).total_seconds()))

    def _client_ip(request: Request) -> str:
        return request.client.host if request.client else ""

    def _pairing_expired(pairing) -> bool:
        exp = pairing.expires_at
        if exp is not None and exp.tzinfo is None:
            exp = exp.replace(tzinfo=datetime.timezone.utc)
        return exp is not None and exp < datetime.datetime.now(datetime.timezone.utc)

    async def _link_lookup(client_ip: str, norm: str | None):
        """Resolve a user code to a pending pairing, enforcing brute-force lockout.

        Returns ``(pairing, error)`` where error is "" (ok), "locked" (429) or
        "invalid" (404).  EVERY user-code lookup — GET /link deep-link, submit,
        approve, deny — funnels through here, so the DB-backed lockout that
        justifies the deliberately short user code (roadmap §10) cannot be
        sidestepped by hitting a different endpoint.  A miss records a failure.
        """
        if await _db_cli_auth.is_locked_out(client_ip):
            return None, "locked"
        pairing = await _db_cli_auth.pairing_by_user_code(norm) if norm else None
        if pairing is None or pairing.status != "pending" or _pairing_expired(pairing):
            await _db_cli_auth.record_failure(client_ip)
            return None, "invalid"
        return pairing, ""

    def _render_confirm(row, principal, pairing, norm):
        csrf_for = _csrf_for(str(row.id))
        return HTMLResponse(
            link_ui.confirm_html(
                csrf=csrf_for(_csrf_mod.REF_LINK_APPROVE),
                field=_csrf_mod.FIELD,
                user_code=norm,
                device_label=pairing.device_label,
                platform=pairing.platform,
                client_version=pairing.client_version,
                client_ip=pairing.client_ip,
                requested_role=pairing.requested_role,
                allowed_roles=_allowed_cli_roles(principal.last_role),
                elapsed_seconds=_elapsed_seconds(pairing.created_at),
            )
        )

    def _render_code_entry(row, *, prefill: str = "", error: str = "", status: int = 200):
        csrf_for = _csrf_for(str(row.id))
        return HTMLResponse(
            link_ui.code_entry_html(
                csrf=csrf_for(_csrf_mod.REF_LINK_SUBMIT),
                field=_csrf_mod.FIELD,
                prefill=prefill,
                error=error,
            ),
            status_code=status,
        )

    _locked_msg = "Too many attempts — wait a few minutes and try again."

    @app.get("/link", response_class=HTMLResponse, include_in_schema=False)
    async def link_page(request: Request, code: str = Query("")):
        _require_db_account()
        resolved = await _current_session(request)
        norm = _pairing_mod.normalize_user_code(code) if code else None
        if resolved is None:
            # Carry the (normalised) code across the sign-in round-trip so the
            # one-click verification_uri_complete deep-link is not lost.
            from urllib.parse import quote

            nxt = f"/link?code={norm}" if norm else "/link"
            return RedirectResponse(f"/auth/oidc/login?next={quote(nxt, safe='')}", status_code=303)
        row, principal = resolved
        if norm:
            pairing, err = await _link_lookup(_client_ip(request), norm)
            if err == "locked":
                return _render_code_entry(row, error=_locked_msg, status=429)
            if pairing is not None:
                return _render_confirm(row, principal, pairing, norm)
            return _render_code_entry(
                row, prefill=code, error="That code is not valid or has expired.", status=404
            )
        return _render_code_entry(row)

    @app.post("/link/submit", response_class=HTMLResponse, include_in_schema=False)
    async def link_submit(request: Request, user_code: str = Form("")):
        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/auth/oidc/login?next=/link", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_LINK_SUBMIT, str(form.get(_csrf_mod.FIELD, ""))
        )
        norm = _pairing_mod.normalize_user_code(user_code)
        pairing, err = await _link_lookup(_client_ip(request), norm)
        if err == "locked":
            return _render_code_entry(row, error=_locked_msg, status=429)
        if pairing is None:
            return _render_code_entry(
                row, prefill=user_code, error="That code is not valid or has expired.", status=404
            )
        return _render_confirm(row, principal, pairing, norm)

    @app.post("/link/approve", response_class=HTMLResponse, include_in_schema=False)
    async def link_approve(request: Request, user_code: str = Form(""), role: str = Form("")):
        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/auth/oidc/login?next=/link", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_LINK_APPROVE, str(form.get(_csrf_mod.FIELD, ""))
        )
        client_ip = _client_ip(request)
        norm = _pairing_mod.normalize_user_code(user_code)
        pairing, err = await _link_lookup(client_ip, norm)
        if err == "locked":
            return HTMLResponse(
                link_ui.result_html("Too many attempts", _locked_msg, kind="is-danger is-light"),
                status_code=429,
            )
        if pairing is None:
            return HTMLResponse(
                link_ui.result_html(
                    "Nothing to approve",
                    "That code is no longer pending.",
                    kind="is-warning is-light",
                ),
                status_code=404,
            )
        granted = _clamp_cli_role(role, principal.last_role).value
        await _db_cli_auth.approve_pairing(pairing.id, principal.id, granted)
        await _db_cli_auth.clear_failures(client_ip)
        if _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.login,
                actor=principal.name,
                target="cli",
                detail=f"device pairing APPROVED (role={granted}, device={pairing.device_label})",
            )
        return HTMLResponse(
            link_ui.result_html(
                "Device approved",
                f"'{pairing.device_label or 'the device'}' can finish signing in as "
                f"{principal.name} ({granted}). You can close this tab.",
            )
        )

    @app.post("/link/deny", response_class=HTMLResponse, include_in_schema=False)
    async def link_deny(request: Request, user_code: str = Form("")):
        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/auth/oidc/login?next=/link", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_LINK_DENY, str(form.get(_csrf_mod.FIELD, ""))
        )
        client_ip = _client_ip(request)
        norm = _pairing_mod.normalize_user_code(user_code)
        pairing, err = await _link_lookup(client_ip, norm)
        if err == "locked":
            return HTMLResponse(
                link_ui.result_html("Too many attempts", _locked_msg, kind="is-danger is-light"),
                status_code=429,
            )
        if pairing is not None:
            await _db_cli_auth.deny_pairing(pairing.id)
            await _db_cli_auth.clear_failures(client_ip)
        return HTMLResponse(
            link_ui.result_html(
                "Device denied", "The pairing request was denied.", kind="is-danger is-light"
            )
        )

    @app.get("/auth/oidc/login", include_in_schema=False)
    async def auth_oidc_login(request: Request, next: str = "/account", provider: str = Query("")):
        """Public alias for the OIDC login leg.

        The dashboard route keeps working so an identity provider still
        configured with the old redirect URI is not broken by this change.
        """
        return await admin_oidc_login(request, next=next, provider=provider)

    @app.get("/auth/oidc/callback", response_class=HTMLResponse, include_in_schema=False)
    async def auth_oidc_callback(
        request: Request,
        code: str = Query(""),
        state: str = Query(""),
        error: str = Query(""),
    ):
        return await admin_oidc_callback(request, code=code, state=state, error=error)

    # ── Admin: principals ───────────────────────────────────

    async def _orphan_memberships() -> list[dict]:
        """org_members rows naming neither a live token nor a principal.

        Each one is a grant attached to a name nobody holds — and precisely
        the set that a new identity must never be allotted.  The operator has
        had no way to see these at all until now.
        """
        if not _use_db:
            return []
        from sqlalchemy import select

        from cvcpkg.server.db import (
            OrganizationRow,
            OrgMemberRow,
            PrincipalRow,
            TokenRow,
            get_session,
        )

        async with get_session() as session:
            tokens = {str(r) for (r,) in await session.execute(select(TokenRow.name)) if r}
            people = {str(r) for (r,) in await session.execute(select(PrincipalRow.name)) if r}
            rows = await session.execute(
                select(OrgMemberRow.token_name, OrganizationRow.slug).join(
                    OrganizationRow, OrganizationRow.id == OrgMemberRow.org_id
                )
            )
            return [
                {"token_name": str(name), "org_slug": str(slug)}
                for name, slug in rows
                if name and str(name) not in tokens and str(name) not in people
            ]

    @app.get("/admin/principals", tags=["admin"], response_class=HTMLResponse)
    async def admin_principals_page(request: Request, q: str = Query("")):
        if not _has_admin_session(request):
            return HTMLResponse(
                admin_ui.login_html(
                    oidc_enabled=_oidc_enabled(), providers=_oidc_provider_choices()
                )
            )
        if not _use_db or _db_principals is None:
            return HTMLResponse(
                admin_ui.principals_html([], error="Principals require a database backend."),
                status_code=501,
            )
        people = await _db_principals.list_all(q=q)
        rows = []
        for p in people:
            rows.append(
                {
                    "name": p.name,
                    "issuer": p.issuer,
                    "subject": p.subject,
                    "email": p.email,
                    "email_changed": bool(
                        p.email and p.first_seen_email and p.email != p.first_seen_email
                    ),
                    "last_role": p.last_role,
                    "disabled": p.disabled,
                    "sessions": await _db_sessions.count_active_for_principal(p.id),
                    "tokens": len(await _db_tokens.tokens_for_principal(p.id)),
                }
            )
        return HTMLResponse(
            admin_ui.principals_html(
                rows,
                orphan_memberships=await _orphan_memberships(),
                q=q,
                csrf_for=_csrf_for(_admin_csrf_sid(request)),
            )
        )

    @app.post("/admin/principals/{name}/disable", tags=["admin"], include_in_schema=False)
    async def admin_principal_disable(request: Request, name: str):
        return await _admin_principal_action(request, name, disable=True)

    @app.post("/admin/principals/{name}/enable", tags=["admin"], include_in_schema=False)
    async def admin_principal_enable(request: Request, name: str):
        return await _admin_principal_action(request, name, disable=False)

    async def _admin_principal_action(request: Request, name: str, *, disable: bool):
        if not _has_admin_session(request):
            raise HTTPException(403, "admin session required")
        form = await request.form()
        ref = _csrf_mod.REF_PRINCIPAL_DISABLE if disable else _csrf_mod.REF_PRINCIPAL_ENABLE
        _check_csrf(request, _admin_csrf_sid(request), ref, str(form.get(_csrf_mod.FIELD, "")))
        if not _use_db or _db_principals is None:
            raise HTTPException(501, "principals require a database backend")
        async with _audit_txn(
            AuditAction.admin_settings_update,
            "admin-ui",
            name,
            f"principal {'disabled' if disable else 'enabled'}",
        ):
            await _db_principals.set_disabled(name, disable)
        if disable:
            principal = await _db_principals.by_name(name)
            if principal is not None:
                await _db_sessions.revoke_all_for_principal(principal.id)
                # Their delegated tokens stop verifying immediately (verify()
                # rechecks the principal) and their user sessions are gone.  An
                # already-issued cvcpkg_admin_session cookie is subject-less and
                # cannot be revoked individually; it dies at its own TTL.  For
                # an admin being offboarded, rotate the server HMAC key or wait
                # out CVCPKG_SESSION_TTL_SECONDS.
                logger.warning(
                    "principal %s disabled; any existing admin cookie remains "
                    "valid until it expires",
                    name,
                )
        return RedirectResponse("/admin/principals", status_code=303)

    @app.post("/admin/principals/{name}/revoke-sessions", tags=["admin"], include_in_schema=False)
    async def admin_principal_revoke_sessions(request: Request, name: str):
        if not _has_admin_session(request):
            raise HTTPException(403, "admin session required")
        form = await request.form()
        _check_csrf(
            request,
            _admin_csrf_sid(request),
            _csrf_mod.REF_PRINCIPAL_REVOKE_SESSIONS,
            str(form.get(_csrf_mod.FIELD, "")),
        )
        if not _use_db or _db_principals is None:
            raise HTTPException(501, "principals require a database backend")
        principal = await _db_principals.by_name(name)
        if principal is not None:
            await _db_sessions.revoke_all_for_principal(principal.id)
        return RedirectResponse("/admin/principals", status_code=303)

    # ── Account (self-service) ──────────────────────────────
    #
    # The first non-admin authenticated surface.  Everything here is guarded by
    # the cvcpkg_session cookie, which is SEPARATE from cvcpkg_admin_session:
    # the admin cookie, _has_admin_session and the `role != "admin"` gate on
    # the dashboard are deliberately untouched, so an admin sees no behavioural
    # change and a publisher cannot reach /admin by holding a session.

    def _session_key() -> bytes:
        state = _get_state()
        return getattr(getattr(state, "tokens", None), "_hmac_key", b"") or _fallback_state_key()

    async def _current_session(request: Request):
        """Resolve the caller's session, or None.

        The cookie is a reference: the row is re-read and the principal
        re-checked on every request, which is what makes signing out and
        disabling a principal take effect immediately.
        """
        if not _use_db or _db_sessions is None:
            return None
        raw = request.cookies.get(_sessions_mod.COOKIE_NAME, "")
        if not raw:
            return None
        return await _db_sessions.resolve(raw)

    def _admin_csrf_sid(request: Request) -> str:
        """A stable CSRF binding for the admin cookie, which carries no id.

        The dashboard session is a signed ``<exp>.<hmac>`` pair with no session
        row behind it, so there is nothing to key a CSRF token on.  Hashing the
        cookie value gives a per-session, per-browser binding without putting
        the cookie itself into page HTML.
        """
        raw = request.cookies.get(admin_ui._SESSION_COOKIE, "")
        return hashlib.sha256(raw.encode()).hexdigest()[:32] if raw else ""

    def _csrf_for(sid: str):
        key = _session_key()
        return lambda ref: _csrf_mod.issue(key, sid, ref)

    def _check_csrf(request: Request, sid: str, ref: str, presented: str) -> None:
        """Refuse a cookie-authenticated mutation without a valid form token.

        Only cookie-authenticated requests are checked: a browser never
        attaches Authorization on its own, so a bearer API call is not
        reachable by CSRF and must not be asked for a token it cannot obtain.
        """
        if not _csrf_mod.origin_ok(request, public_url=os.environ.get("CVCPKG_PUBLIC_URL", "")):
            raise HTTPException(403, "cross-origin request refused")
        if not _csrf_mod.check(_session_key(), sid, ref, presented or ""):
            raise HTTPException(403, "invalid or missing CSRF token")

    def _require_db_account():
        if not _use_db:
            raise HTTPException(501, "accounts require a database backend")

    def _safe_next(value: str) -> str:
        """Post-sign-in redirect target — a literal allow-list, never a regex.

        An open redirect here is a full account-takeover primitive, so this
        accepts only fixed local destinations whose *shape* is checked exactly:
        the dashboard/account pages, the device-pairing approval page ``/link``
        (optionally carrying a normalised ``?code=`` deep-link), the CLI
        loopback resume leg ``/v1/auth/resume/<txn_id>``, and an org manage page
        ``/org/<slug>/manage``.  Every accepted value begins with a single ``/``
        and no ``//`` or backslash, so it can never point off-site.
        """
        if value in ("/account", "/admin", "/link"):
            return value
        # /link?code=XXXXXXXX — only our own normalised user-code shape.
        if value.startswith("/link?code="):
            code = value[len("/link?code=") :]
            if code and code.isalnum() and len(code) <= 16:
                return value
        if value.startswith("/v1/auth/resume/"):
            txn = value[len("/v1/auth/resume/") :]
            if txn and "/" not in txn and all(c.isalnum() or c in "-_" for c in txn):
                return value
        if value.startswith("/org/") and value.endswith("/manage"):
            slug = value[len("/org/") : -len("/manage")]
            if slug and "/" not in slug and all(c.isalnum() or c in "-" for c in slug):
                return value
        return "/account"

    async def _role_for_principal(principal) -> str:
        return str(principal.last_role or "reader")

    async def _member_orgs(name: str) -> list[str]:
        """Org slugs *name* belongs to.

        Uses member_org_slugs rather than list_orgs: the latter returns a
        ``(rows, total)`` tuple and is paginated at 100, so filtering it here
        both missed members past the first page and — when the tuple was
        iterated rather than unpacked — returned nothing at all.
        """
        if not _use_db or _db_orgs is None:
            return []
        return sorted(await _db_orgs.member_org_slugs(name))

    @app.get("/login", response_class=HTMLResponse, include_in_schema=False)
    async def login_page(request: Request, next: str = "/account"):
        from cvcpkg.server import account_ui

        _require_db_account()
        if await _current_session(request) is not None:
            return RedirectResponse(_safe_next(next), status_code=303)
        return HTMLResponse(
            account_ui.login_html(
                oidc_enabled=_oidc_enabled(),
                providers=_oidc_provider_choices(),
                next_url=_safe_next(next),
            )
        )

    @app.post("/login", response_class=HTMLResponse, include_in_schema=False)
    async def login_submit(request: Request, token: str = Form(""), next: str = Form("/account")):
        """Exchange an API token for a browser session.

        This is the break-glass path and the only one available when no IdP is
        configured.  A session minted this way is bound to a *local* principal,
        which may not mint further tokens — otherwise a leaked reader token
        could be laundered into a fresh long-lived credential.
        """
        from cvcpkg.server import account_ui

        _require_db_account()
        _check_rate_limit(request)
        dest = _safe_next(next)

        record = await _db_tokens.verify(token) if token else None
        if record is None or record.via_previous_hash:
            return HTMLResponse(
                account_ui.login_html(
                    oidc_enabled=_oidc_enabled(),
                    providers=_oidc_provider_choices(),
                    next_url=dest,
                    error="Invalid token.",
                ),
                status_code=401,
            )

        principal, _changed = await _db_principals.upsert_from_claims(
            "local",
            f"token:{record.name}",
            {"preferred_username": record.name, "email": record.email, "sub": record.name},
            record.role.value,
            # The caller just authenticated AS this token, so its own name must
            # not count against it; otherwise token `joe` becomes principal
            # `joe-2` and loses every org `joe` belongs to.
            allow_names={record.name},
        )
        if principal.disabled:
            return HTMLResponse(
                account_ui.login_html(
                    oidc_enabled=_oidc_enabled(),
                    providers=_oidc_provider_choices(),
                    next_url=dest,
                    error="This account has been disabled.",
                ),
                status_code=403,
            )
        cookie = await _db_sessions.mint(
            principal,
            record.role.value,
            ttl_seconds=admin_ui._session_ttl_seconds(),
            device_label=(request.headers.get("user-agent") or "")[:128],
            ip=(request.client.host if request.client else ""),
        )
        if _use_db and _db_audit is not None:
            await _db_audit.record(
                action=AuditAction.login,
                actor=principal.name,
                target="account",
                detail="session from API token",
            )
        resp = RedirectResponse(dest, status_code=303)
        resp.set_cookie(
            _sessions_mod.COOKIE_NAME,
            cookie,
            max_age=admin_ui._session_ttl_seconds(),
            **admin_ui.session_cookie_kwargs(path="/", request=request),
        )
        return resp

    @app.post("/logout", include_in_schema=False)
    async def logout(request: Request):
        resolved = await _current_session(request)
        if resolved is not None:
            row, principal = resolved
            form = await request.form()
            _check_csrf(
                request, str(row.id), _csrf_mod.REF_LOGOUT, str(form.get(_csrf_mod.FIELD, ""))
            )
            await _db_sessions.revoke(row.id, principal_id=principal.id)
            if _use_db and _db_audit is not None:
                await _db_audit.record(
                    action=AuditAction.logout,
                    actor=principal.name,
                    target="account",
                    detail="signed out",
                )
        resp = RedirectResponse("/", status_code=303)
        resp.delete_cookie(_sessions_mod.COOKIE_NAME, path="/")
        resp.delete_cookie(admin_ui._SESSION_COOKIE, path="/admin")
        return resp

    @app.get("/account", response_class=HTMLResponse, include_in_schema=False)
    async def account_page(request: Request):
        from cvcpkg.server import account_ui

        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/login?next=/account", status_code=303)
        row, principal = resolved

        role = await _role_for_principal(principal)
        # Explain the role in terms of THIS principal's own issuer/provider, not
        # the bare default — a multi-issuer server has one default_role per ring.
        cfg = next((p for p in _oidc_providers_list if p.issuer == principal.issuer), None)
        if principal.issuer == "local":
            reason = "Inherited from the API token you signed in with."
        elif cfg is not None and cfg.default_role and role == cfg.default_role:
            reason = (
                "Server default for an authenticated user who matches no group "
                "(default role for your identity provider)."
            )
        else:
            reason = "Granted by your group membership at the identity provider."

        tokens = await _db_tokens.tokens_for_principal(principal.id)
        sessions = await _db_sessions.list_for_principal(principal.id)
        orgs = await _member_orgs(principal.name)
        can_rename = not tokens and not orgs
        local = principal.issuer == "local"

        resp = HTMLResponse(
            account_ui.account_html(
                principal=principal,
                role=role,
                role_reason=reason,
                session_row=row,
                sessions=sessions,
                tokens=tokens,
                orgs=orgs,
                csrf_for=_csrf_for(str(row.id)),
                flash=account_ui.take_flash(str(row.id)),
                can_rename=can_rename,
                can_mint=not local,
                mint_disabled_reason=(
                    "Self-service tokens require signing in with the identity provider."
                    if local
                    else ""
                ),
            )
        )
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/account/tokens", include_in_schema=False)
    async def account_mint_token(
        request: Request,
        label: str = Form(""),
        role: str = Form("publisher"),
        expires_in_days: int = Form(90),
    ):
        from cvcpkg.server import account_ui

        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/login?next=/account", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_ACCOUNT_MINT, str(form.get(_csrf_mod.FIELD, ""))
        )

        if principal.issuer == "local":
            raise HTTPException(403, "self-service tokens require an identity-provider session")
        if not _principals_mod.validate_label(label):
            account_ui.put_flash(
                str(row.id),
                "is-danger is-light",
                "Label must be lowercase letters, digits or hyphens (max 31 characters).",
            )
            return RedirectResponse("/account", status_code=303)

        ceiling = TokenRole(await _role_for_principal(principal))
        try:
            wanted = TokenRole(role)
        except ValueError:
            raise HTTPException(422, f"unknown role: {role}") from None
        effective = _principals_mod.min_role(wanted, ceiling)
        if effective != wanted:
            account_ui.put_flash(
                str(row.id),
                "is-danger is-light",
                f"You cannot create a {_esc_role(wanted)} token; "
                f"your role is {_esc_role(ceiling)}.",
            )
            return RedirectResponse("/account", status_code=303)

        name = _principals_mod.token_name_for(principal.name, label)
        try:
            async with _audit_txn(
                AuditAction.token_create,
                principal.name,
                name,
                f"role={effective.value} via /account",
            ):
                raw = await _db_tokens.create(
                    name,
                    effective,
                    expires_in_days=max(1, min(365, int(expires_in_days))),
                    email=principal.email,
                    principal_id=principal.id,
                )
        except ValueError as exc:
            account_ui.put_flash(str(row.id), "is-danger is-light", _esc_text(str(exc)))
            return RedirectResponse("/account", status_code=303)

        account_ui.put_flash(str(row.id), "is-success", account_ui.minted_flash_html(name, raw))
        resp = RedirectResponse("/account", status_code=303)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/account/tokens/revoke", include_in_schema=False)
    async def account_revoke_token(request: Request, name: str = Form("")):
        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/login?next=/account", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_ACCOUNT_REVOKE, str(form.get(_csrf_mod.FIELD, ""))
        )

        owned = [t for t in await _db_tokens.tokens_for_principal(principal.id) if t.name == name]
        # 404, not 403: do not confirm that another principal's token exists.
        if not owned:
            raise HTTPException(404, "no such token")
        async with _audit_txn(AuditAction.token_revoke, principal.name, name, "via /account"):
            await _db_tokens.revoke(name)
        return RedirectResponse("/account", status_code=303)

    @app.post("/account/rename", include_in_schema=False)
    async def account_rename(request: Request, name: str = Form("")):
        from cvcpkg.server import account_ui

        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/login?next=/account", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_ACCOUNT_RENAME, str(form.get(_csrf_mod.FIELD, ""))
        )

        tokens = await _db_tokens.tokens_for_principal(principal.id)
        if tokens or await _member_orgs(principal.name):
            account_ui.put_flash(
                str(row.id),
                "is-danger is-light",
                "This handle is already in use and can no longer be renamed.",
            )
            return RedirectResponse("/account", status_code=303)

        if not await _db_principals.rename(principal.id, name.strip()):
            account_ui.put_flash(str(row.id), "is-danger is-light", "That handle is not available.")
        return RedirectResponse("/account", status_code=303)

    @app.post("/account/sessions/{sid}/revoke", include_in_schema=False)
    async def account_revoke_session(request: Request, sid: int):
        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/login?next=/account", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request, str(row.id), _csrf_mod.REF_SESSION_REVOKE, str(form.get(_csrf_mod.FIELD, ""))
        )
        await _db_sessions.revoke(sid, principal_id=principal.id)
        return RedirectResponse("/account", status_code=303)

    @app.post("/account/sessions/revoke-all", include_in_schema=False)
    async def account_revoke_all_sessions(request: Request):
        _require_db_account()
        resolved = await _current_session(request)
        if resolved is None:
            return RedirectResponse("/login?next=/account", status_code=303)
        row, principal = resolved
        form = await request.form()
        _check_csrf(
            request,
            str(row.id),
            _csrf_mod.REF_SESSION_REVOKE_ALL,
            str(form.get(_csrf_mod.FIELD, "")),
        )
        await _db_sessions.revoke_all_for_principal(principal.id, except_session_id=row.id)
        return RedirectResponse("/account", status_code=303)

    # ── Tag HTML pages ──────────────────────────────────────

    @app.get("/tags", response_class=HTMLResponse, include_in_schema=False)
    async def tags_listing_page():
        from cvcpkg.server.landing import tags_listing_html

        return HTMLResponse(tags_listing_html())

    @app.get("/tag/{tag_name}", response_class=HTMLResponse, include_in_schema=False)
    async def tag_detail_page(tag_name: str, org: str = ""):
        from cvcpkg.server.landing import tag_detail_html

        return HTMLResponse(tag_detail_html(tag_name, org))

    # ── Builder / Build / Recipe HTML pages ─────────────────

    @app.get("/activity", response_class=HTMLResponse, include_in_schema=False)
    async def activity_page():
        from cvcpkg.server.landing import activity_html

        return HTMLResponse(activity_html())

    @app.get("/builders", response_class=HTMLResponse, include_in_schema=False)
    async def builders_page():
        from cvcpkg.server.landing import builders_html

        return HTMLResponse(builders_html())

    @app.get("/builds", response_class=HTMLResponse, include_in_schema=False)
    async def builds_page():
        from cvcpkg.server.landing import builds_html

        return HTMLResponse(builds_html())

    @app.get("/build/{job_id}", response_class=HTMLResponse, include_in_schema=False)
    async def build_detail_page(job_id: int):
        from cvcpkg.server.landing import build_detail_html

        return HTMLResponse(build_detail_html(job_id))

    @app.get("/recipes", response_class=HTMLResponse, include_in_schema=False)
    async def recipes_page():
        from cvcpkg.server.landing import recipes_html

        return HTMLResponse(recipes_html())

    # ── Tag API endpoints ───────────────────────────────────

    @app.get("/v1/tags", response_model=TagListResponse, tags=["tags"])
    async def list_tags(
        org: str = "",
        limit: int = 200,
        offset: int = 0,
        caller: TokenRecord | None = Depends(optional_token),
    ):
        """List curated tags with package counts."""
        if not _use_db or _db_tags is None:
            return TagListResponse(total=0, tags=[])
        is_admin = caller is not None and caller.role == TokenRole.admin
        org_filter: str | None = org if org else None
        # If a specific private org is requested, require membership.
        if org and _db_orgs is not None:
            org_info = await _db_orgs.get(org)
            if org_info and org_info.is_private and not is_admin:
                if caller is None or not await _db_orgs.is_member(org, caller.name):
                    raise HTTPException(403, "private organization -- access denied")
        tags, total = await _db_tags.list_tags(org_slug=org_filter, limit=limit, offset=offset)
        # Unscoped listing must not leak private-org tag names to non-members.
        if not org and not is_admin and _db_orgs is not None:
            _priv: dict[str, bool] = {}
            visible = []
            for _t in tags:
                slug = getattr(_t, "org_slug", "") or ""
                if not slug:
                    visible.append(_t)
                    continue
                if slug not in _priv:
                    _oi = await _db_orgs.get(slug)
                    _priv[slug] = bool(_oi and _oi.is_private)
                if not _priv[slug] or (caller and await _db_orgs.is_member(slug, caller.name)):
                    visible.append(_t)
            if len(visible) != len(tags):
                total = len(visible)
            tags = visible
        return TagListResponse(total=total, tags=tags)

    @app.get("/v1/tags/all", tags=["tags"])
    async def list_all_tags(
        _auth: TokenRecord | None = Depends(optional_token),
    ):
        """Return all tag names (curated + ad-hoc) with package counts.

        One entry per tag name, merged across the orgs the caller can see.
        Used by the tag browser.
        """
        if not _use_db or _db_tags is None:
            return {"tags": []}
        # Private orgs the caller is not in contribute neither tags nor counts.
        hidden: set[str] = set()
        if _db_orgs is not None and (_auth is None or _auth.role != TokenRole.admin):
            hidden = await _db_orgs.private_slugs()
            if hidden and _auth is not None:
                hidden -= await _db_orgs.member_org_slugs(_auth.name)
        return {"tags": await _db_tags.list_all_tag_names(exclude_orgs=hidden)}

    @app.post("/v1/tags", response_model=TagInfo, tags=["tags"])
    async def create_tag(
        body: TagCreateRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Create a curated tag (admin or org-owner only)."""
        if not _use_db or _db_tags is None:
            raise HTTPException(501, "tags require a database backend")
        # For org-scoped tags, verify the actor is org owner or global admin
        if body.org_slug:
            if actor.role != TokenRole.admin:
                if _db_orgs is None:
                    raise HTTPException(501, "org support requires a database backend")
                if not await _db_orgs.is_owner(body.org_slug, actor.name):
                    raise HTTPException(
                        403,
                        "only org owners or global admins can create org-scoped tags",
                    )
        async with _audit_txn(
            AuditAction.tag_create,
            actor.name,
            body.name,
        ) as ac:
            try:
                tag = await _db_tags.create(
                    name=body.name,
                    org_slug=body.org_slug,
                    display_name=body.display_name,
                    description=body.description,
                    logo_url=body.logo_url,
                    created_by=actor.name,
                )
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from None
            ac.target = tag.qualified_name
            ac.detail = f"display_name={tag.display_name}"
        return tag

    @app.put("/v1/tags/{tag_name}", response_model=TagInfo, tags=["tags"])
    async def update_tag(
        tag_name: str,
        body: TagUpdateRequest,
        org: str = "",
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Update a curated tag (admin or org-owner only)."""
        if not _use_db or _db_tags is None:
            raise HTTPException(501, "tags require a database backend")
        if org:
            if actor.role != TokenRole.admin:
                if _db_orgs is None:
                    raise HTTPException(501, "org support requires a database backend")
                if not await _db_orgs.is_owner(org, actor.name):
                    raise HTTPException(
                        403,
                        "only org owners or global admins can edit org-scoped tags",
                    )
        async with _audit_txn(
            AuditAction.tag_update,
            actor.name,
            tag_name,
        ) as ac:
            tag = await _db_tags.update(
                name=tag_name,
                org_slug=org,
                display_name=body.display_name,
                description=body.description,
                logo_url=body.logo_url,
            )
            if tag is None:
                raise HTTPException(404, "tag not found")
            ac.target = tag.qualified_name
        return tag

    @app.delete("/v1/tags/{tag_name}", tags=["tags"])
    async def delete_tag(
        tag_name: str,
        org: str = "",
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Delete a curated tag (admin or org-owner only)."""
        if not _use_db or _db_tags is None:
            raise HTTPException(501, "tags require a database backend")
        if org:
            if actor.role != TokenRole.admin:
                if _db_orgs is None:
                    raise HTTPException(501, "org support requires a database backend")
                if not await _db_orgs.is_owner(org, actor.name):
                    raise HTTPException(
                        403,
                        "only org owners or global admins can delete org-scoped tags",
                    )
        qualified = f"{org}/{tag_name}" if org else tag_name
        async with _audit_txn(
            AuditAction.tag_delete,
            actor.name,
            qualified,
        ):
            deleted = await _db_tags.delete(name=tag_name, org_slug=org)
            if not deleted:
                raise HTTPException(404, "tag not found")
        return {"message": f"tag '{qualified}' deleted"}

    # ── Mirror endpoints ────────────────────────────────────

    @app.post("/v1/mirrors/register", response_model=MirrorInfo, tags=["mirrors"])
    async def register_mirror(
        body: MirrorRegisterRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Register a mirror with the primary server.

        Mirrors call this endpoint to announce themselves.  The primary
        will periodically health-check registered mirrors and include
        healthy ones in the mirror list served to clients.

        Re-registering an existing URL clears any previous rejection
        and resets health state.
        """
        if MIRROR_MODE:
            raise HTTPException(403, "mirror servers cannot register other mirrors")
        if not _use_db or _db_mirrors is None:
            raise HTTPException(
                501,
                "mirror registry requires a database backend (set CVCPKG_DATABASE_URL)",
            )
        url = body.url.rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise HTTPException(422, "mirror URL must start with http:// or https://")
        async with _audit_txn(
            AuditAction.mirror_register,
            actor.name,
            url,
            body.display_name or "",
        ):
            info = await _db_mirrors.register(
                url=url,
                display_name=body.display_name,
                contact=body.contact,
            )
        return info

    @app.get("/v1/mirrors", response_model=MirrorListResponse, tags=["mirrors"])
    async def list_mirrors(
        _auth: TokenRecord | None = Depends(optional_reader_auth),
    ):
        """List healthy mirrors that clients can use for failover.

        This endpoint is public (or reader-auth if configured) so
        clients can cache the mirror list for use when the primary
        is unreachable.
        """
        if not _use_db or _db_mirrors is None:
            return MirrorListResponse(total=0, mirrors=[])
        mirrors = await _db_mirrors.list_healthy()
        return MirrorListResponse(total=len(mirrors), mirrors=mirrors)

    @app.get("/v1/mirrors/all", response_model=MirrorListResponse, tags=["mirrors"])
    async def list_all_mirrors(
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """List all mirrors including rejected and unhealthy (admin-only)."""
        if not _use_db or _db_mirrors is None:
            return MirrorListResponse(total=0, mirrors=[])
        mirrors = await _db_mirrors.list_all()
        return MirrorListResponse(total=len(mirrors), mirrors=mirrors)

    @app.post("/v1/mirrors/reject", tags=["mirrors"])
    async def reject_mirror(
        url: str = Query(..., description="URL of the mirror to reject"),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Reject a mirror, removing it from the public mirror list.

        Rejected mirrors are retained in the database for audit purposes
        but are excluded from the healthy mirror list.  A mirror can
        re-register to clear its rejection.
        """
        if not _use_db or _db_mirrors is None:
            raise HTTPException(501, "mirror registry requires a database backend")
        async with _audit_txn(
            AuditAction.mirror_reject,
            actor.name,
            url,
        ):
            found = await _db_mirrors.reject(url, actor.name)
            if not found:
                raise HTTPException(404, f"mirror not found: {url}")
        return {"message": "mirror rejected", "url": url}

    @app.delete("/v1/mirrors", tags=["mirrors"])
    async def remove_mirror(
        url: str = Query(..., description="URL of the mirror to remove"),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Permanently remove a mirror from the registry (admin-only)."""
        if not _use_db or _db_mirrors is None:
            raise HTTPException(501, "mirror registry requires a database backend")
        async with _audit_txn(
            AuditAction.mirror_remove,
            actor.name,
            url,
        ):
            found = await _db_mirrors.remove(url)
            if not found:
                raise HTTPException(404, f"mirror not found: {url}")
        return {"message": "mirror removed", "url": url}

    # ── Builders ────────────────────────────────────────────

    def _require_db_builders():
        if not _use_db or _db_builders is None:
            raise HTTPException(
                501, "builder registry requires a database backend (set CVCPKG_DATABASE_URL)"
            )

    async def _require_org_member(actor: TokenRecord, org_slug: str) -> None:
        """Refuse an org-scoped action by a non-member.

        The same gate POST /v1/builds already applies.  Without it a caller
        could attach a builder to an organization it has no relationship with,
        and the org's own members would then see a builder they cannot account
        for serving their namespace.
        """
        if org_slug and actor.role != TokenRole.admin and _db_orgs is not None:
            if not await _db_orgs.is_member(org_slug, actor.name):
                raise HTTPException(403, "not a member of this organization")

    async def _builder_or_404(builder_id: int):
        info = await _db_builders.get(builder_id)
        if info is None:
            raise HTTPException(404, f"builder {builder_id} not found")
        return info

    def _owns_builder(actor: TokenRecord, info) -> bool:
        """True when *actor* is the identity this builder registered under."""
        if actor.role == TokenRole.admin:
            return True
        return bool(info.registered_by) and info.registered_by == actor.name

    async def _require_builder_identity(actor: TokenRecord, builder_id: int):
        """Gate the endpoints where the caller *claims to be* the builder.

        ``heartbeat``, ``next-job`` and the WebSocket are the builder asserting
        its own identity: taking a job dispatched to another builder, or
        displacing its socket, is never a legitimate action even for a
        co-member of the same organization.  So this is owner-or-admin only,
        deliberately stricter than _require_builder_control below.
        """
        info = await _builder_or_404(builder_id)
        if not _owns_builder(actor, info):
            raise HTTPException(403, "this token does not own that builder")
        return info

    async def _require_builder_control(actor: TokenRecord, builder_id: int):
        """Gate administrative mutation of a builder's record.

        Broader than _require_builder_identity: a member of the owning
        organization may retune a builder that serves that org.  Rewriting
        ``served_namespaces`` matters because _choose_builder trusts it for
        namespace isolation — but only within an org the caller already
        belongs to, which is a boundary the org's owner controls.
        """
        info = await _builder_or_404(builder_id)
        if _owns_builder(actor, info):
            return info
        if info.org_slug and _db_orgs is not None:
            if await _db_orgs.is_member(info.org_slug, actor.name):
                return info
        raise HTTPException(403, "this token may not modify that builder")

    @app.post("/v1/builders/register", response_model=BuilderInfo, tags=["builders"])
    async def register_builder(
        body: BuilderRegisterRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Register a new builder or re-register an existing one."""
        _require_db_builders()
        await _require_org_member(actor, body.org_slug)
        # Re-registration is an upsert keyed on (name, org_slug) that reassigns
        # registered_by, so without this an ownership check on the endpoints
        # below would be worth nothing: anyone could re-register another
        # builder's name, become its owner, and then pass every later gate.
        existing = await _db_builders.get_by_name(body.name, body.org_slug)
        if existing is not None and not _owns_builder(actor, existing):
            raise HTTPException(
                409,
                f"builder {body.name!r} is already registered by "
                f"{existing.registered_by!r}; re-register with that token, or ask an "
                f"admin to unregister it first",
            )
        async with _audit_txn(
            AuditAction.builder_register,
            actor.name,
            f"{body.org_slug}/{body.name}" if body.org_slug else body.name,
            f"{body.platform}/{body.arch}",
        ):
            info = await _db_builders.register(
                name=body.name,
                platform=body.platform,
                arch=body.arch,
                registered_by=actor.name,
                org_slug=body.org_slug,
                served_namespaces=body.served_namespaces,
                labels=body.labels,
                capabilities=body.capabilities,
                max_jobs=body.max_jobs,
                prefer_affinity=body.prefer_affinity,
                free_disk_gb=body.free_disk_gb,
                system=body.system,
            )
        await emit_webhook_event(
            "builder.online",
            {
                "builder_name": body.name,
                "platform": body.platform,
                "arch": body.arch,
                "builder_id": info.id,
            },
            org_slug=body.org_slug,
        )
        return info

    @app.get("/v1/builders", response_model=BuilderListResponse, tags=["builders"])
    async def list_builders(
        org_slug: str | None = Query(None, description="Filter by org slug"),
        platform: str | None = Query(None, description="Filter by platform"),
        arch: str | None = Query(None, description="Filter by architecture"),
        status: str | None = Query(None, description="Filter by status"),
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """List registered builders.

        Public builders (no org or public org) are visible to everyone.
        Private-org builders require membership or admin role.
        """
        _require_db_builders()
        caller = _auth or _caller
        builders = await _db_builders.list_builders(
            org_slug=org_slug, platform=platform, arch=arch, status=status
        )
        # Filter out private-org builders unless caller is admin or member
        is_admin = caller is not None and caller.role == TokenRole.admin
        if not is_admin and _db_orgs is not None:
            visible = []
            for b in builders:
                if not b.org_slug:
                    visible.append(b)
                else:
                    org_info = await _db_orgs.get(b.org_slug)
                    if (
                        org_info is None
                        or not org_info.is_private
                        or caller
                        and await _db_orgs.is_member(b.org_slug, caller.name)
                    ):
                        visible.append(b)
            builders = visible
        return BuilderListResponse(total=len(builders), builders=builders)

    @app.get("/v1/builders/{builder_id}", response_model=BuilderInfo, tags=["builders"])
    async def get_builder(
        builder_id: int,
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """Get a single builder by ID.

        Public builders (no org or public org) are visible to everyone.
        Private-org builders require membership or admin role.
        """
        _require_db_builders()
        info = await _db_builders.get(builder_id)
        if info is None:
            raise HTTPException(404, f"builder {builder_id} not found")
        # Access control: private-org builders need auth
        caller = _auth or _caller
        is_admin = caller is not None and caller.role == TokenRole.admin
        if info.org_slug and not is_admin and _db_orgs is not None:
            org_info = await _db_orgs.get(info.org_slug)
            if org_info is not None and org_info.is_private:
                if caller is None or not await _db_orgs.is_member(info.org_slug, caller.name):
                    raise HTTPException(404, f"builder {builder_id} not found")
        return info

    @app.patch("/v1/builders/{builder_id}", response_model=BuilderInfo, tags=["builders"])
    async def update_builder(
        builder_id: int,
        body: BuilderUpdateRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Update mutable builder fields."""
        _require_db_builders()
        await _require_builder_control(actor, builder_id)
        async with _audit_txn(
            AuditAction.builder_update,
            actor.name,
            str(builder_id),
        ):
            info = await _db_builders.update(
                builder_id,
                labels=body.labels,
                capabilities=body.capabilities,
                max_jobs=body.max_jobs,
                prefer_affinity=body.prefer_affinity,
                served_namespaces=body.served_namespaces,
                free_disk_gb=body.free_disk_gb,
            )
            if info is None:
                raise HTTPException(404, f"builder {builder_id} not found")
        return info

    @app.post(
        "/v1/builders/{builder_id}/heartbeat",
        response_model=BuilderHeartbeatResponse,
        tags=["builders"],
    )
    async def builder_heartbeat(
        builder_id: int,
        body: BuilderHeartbeatRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Record a heartbeat from a running builder.

        The builder's ``current_jobs`` is always reconciled from actual
        dispatched/running jobs in the database, ignoring the
        client-reported value.  This prevents drift after builder
        restarts or lost heartbeats.

        ``free_disk_gb`` rides along so the scheduler's disk filter matches
        against a live measurement rather than whatever was true at
        registration; omitting it leaves the stored value alone.

        A beat that names the jobs the builder is building (``job_ids``) is
        answered with ``stale_jobs``, those this server no longer has on it
        (see ``_stale_jobs``), so the builder stops them.
        """
        _require_db_builders()
        await _require_builder_identity(actor, builder_id)
        info = await _db_builders.heartbeat(
            builder_id,
            status=body.status,
            current_jobs=body.current_jobs,
            reconcile=True,
            free_disk_gb=body.free_disk_gb,
            system=body.system,
        )
        if info is None:
            raise HTTPException(404, f"builder {builder_id} not found")
        _live_poke("builders")
        return BuilderHeartbeatResponse(
            **info.model_dump(), stale_jobs=await _stale_jobs(builder_id, body.job_ids)
        )

    @app.delete("/v1/builders/{builder_id}", tags=["builders"])
    async def unregister_builder(
        builder_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Unregister (delete) a builder. Admin-only."""
        _require_db_builders()
        info = await _db_builders.get(builder_id)
        if info is None:
            raise HTTPException(404, f"builder {builder_id} not found")
        async with _audit_txn(
            AuditAction.builder_unregister,
            actor.name,
            f"{info.org_slug}/{info.name}" if info.org_slug else info.name,
        ):
            await _db_builders.unregister(builder_id)
        await emit_webhook_event(
            "builder.offline",
            {
                "builder_name": info.name,
                "builder_id": builder_id,
            },
            org_slug=info.org_slug,
        )
        return {"message": "builder unregistered", "id": builder_id}

    # ── Build Jobs ─────────────────────────────────────────────

    def _require_db_build_jobs():
        if not _use_db or _db_build_jobs is None:
            raise HTTPException(
                501, "build jobs require a database backend (set CVCPKG_DATABASE_URL)"
            )

    @app.post("/v1/builds", response_model=BuildJobInfo, tags=["builds"])
    async def submit_build(
        body: BuildJobSubmitRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Submit a single build job."""
        _require_db_build_jobs()
        if body.org_slug and actor.role != TokenRole.admin and _db_orgs is not None:
            if not await _db_orgs.is_member(body.org_slug, actor.name):
                raise HTTPException(403, "not a member of this organization")
        blocked = await _not_redistributable({body.recipe_name}, body.org_slug)
        if blocked:
            raise HTTPException(422, _not_redistributable_detail(blocked))
        # wasm/wasi/cosmo only support static linking — enforce server-side.
        link = body.link
        if body.platform in ("wasm", "wasm-mt", "wasi", "cosmo") and link != "static":
            link = "static"
        async with _audit_txn(
            AuditAction.build_submit,
            actor.name,
            f"{body.recipe_name}@{body.platform}/{body.arch}",
        ) as ac:
            info = await _db_build_jobs.create(
                recipe_name=body.recipe_name,
                platform=body.platform,
                arch=body.arch,
                submitted_by=actor.name,
                recipe_version=body.recipe_version,
                recipe_hash=body.recipe_hash,
                config=body.config,
                link=link,
                required_capabilities=body.required_capabilities,
                min_disk_gb=body.min_disk_gb,
                org_slug=body.org_slug,
                priority=body.priority,
                timeout_seconds=body.timeout_seconds,
                depends_on=body.depends_on,
            )
            ac.detail = f"job #{info.id}"
        return info

    @app.post("/v1/builds/dag", response_model=DagSubmitResponse, tags=["builds"])
    async def submit_dag(
        body: DagSubmitRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Submit a DAG of build jobs.

        The ``depends_on`` fields in each job use 0-based indices into
        the ``jobs`` array (resolved to real IDs after insertion).
        """
        import uuid as _uuid

        _require_db_build_jobs()
        if actor.role != TokenRole.admin and _db_orgs is not None:
            for _org in {j.org_slug for j in body.jobs if j.org_slug}:
                if not await _db_orgs.is_member(_org, actor.name):
                    raise HTTPException(403, f"not a member of organization '{_org}'")
        dag_id = body.dag_id or str(_uuid.uuid4())[:12]
        import re as _re_dag

        if not _re_dag.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$", dag_id):
            raise HTTPException(422, "invalid dag_id (allowed: letters, digits, . _ -)")
        blocked: list[str] = []
        for _org in {j.org_slug for j in body.jobs}:
            blocked += await _not_redistributable(
                {j.recipe_name for j in body.jobs if j.org_slug == _org}, _org
            )
        if blocked:
            raise HTTPException(422, _not_redistributable_detail(sorted(set(blocked))))
        jobs_dicts = [
            {
                "recipe_name": j.recipe_name,
                "recipe_version": j.recipe_version,
                "recipe_hash": j.recipe_hash,
                "platform": j.platform,
                "arch": j.arch,
                "config": j.config,
                # wasm/wasi/cosmo only support static linking — enforce server-side.
                "link": "static" if j.platform in ("wasm", "wasm-mt", "wasi", "cosmo") else j.link,
                "required_capabilities": j.required_capabilities,
                "min_disk_gb": j.min_disk_gb,
                "org_slug": j.org_slug,
                "priority": j.priority,
                "timeout_seconds": j.timeout_seconds,
                "depends_on": j.depends_on,
            }
            for j in body.jobs
        ]
        async with _audit_txn(
            AuditAction.build_submit,
            actor.name,
            f"dag:{dag_id}",
        ) as ac:
            try:
                infos = await _db_build_jobs.create_dag(
                    jobs=jobs_dicts, dag_id=dag_id, submitted_by=actor.name
                )
            except Exception as exc:
                import logging as _logging

                _logging.getLogger("cvcpkg.server").exception(
                    "create_dag failed for dag_id=%s (%d jobs)", dag_id, len(jobs_dicts)
                )
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            ac.detail = f"{len(infos)} jobs"
        return DagSubmitResponse(dag_id=dag_id, total=len(infos), jobs=infos)

    async def _assert_build_visible(actor: TokenRecord | None, info) -> None:
        """404 unless *actor* may see build job *info*.

        A job with no org or in a public org is visible to everyone, anonymous
        callers included; a private org's job only to its members and admins.
        """
        if (actor is not None and actor.role == TokenRole.admin) or _db_orgs is None:
            return
        org = getattr(info, "org_slug", "") or ""
        if not org:
            return
        org_info = await _db_orgs.get(org)
        if org_info is not None and org_info.is_private:
            if actor is None or not await _db_orgs.is_member(org, actor.name):
                raise HTTPException(404, "build job not found")

    async def _assert_dag_visible(actor: TokenRecord, dag_id: str) -> None:
        """404 unless *actor* may act on EVERY private org in DAG *dag_id* (a DAG
        can span orgs; checking only jobs[0] would let a member of one org
        cancel/pause another org's jobs in the same DAG)."""
        if actor.role == TokenRole.admin or _db_orgs is None:
            return
        _jobs, _ = await _db_build_jobs.list_jobs(dag_id=dag_id, limit=1000, offset=0)
        for _org in {(getattr(j, "org_slug", "") or "") for j in _jobs}:
            if not _org:
                continue
            _oi = await _db_orgs.get(_org)
            if (
                _oi is not None
                and _oi.is_private
                and not await _db_orgs.is_member(_org, actor.name)
            ):
                raise HTTPException(404, "build job not found")

    @app.get("/v1/builds", response_model=BuildJobListResponse, tags=["builds"])
    async def list_builds(
        status: str | None = Query(None, description="Filter by status"),
        platform: str | None = Query(None, description="Filter by platform"),
        arch: str | None = Query(None, description="Filter by architecture"),
        config: str | None = Query(None, description="Filter by config (release/debug)"),
        link: str | None = Query(None, description="Filter by link type (shared/static)"),
        dag_id: str | None = Query(None, description="Filter by DAG ID"),
        recipe_name: str | None = Query(None, description="Filter by recipe name"),
        org_slug: str | None = Query(None, description="Filter by org"),
        builder_id: int | None = Query(None, description="Filter by builder ID"),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """List build jobs with optional filters.

        Public: jobs with no org or in a public org are listed for anyone,
        anonymous callers included.  A private org's jobs are listed only for
        its members and admins.
        """
        _require_db_build_jobs()
        actor = _auth or _caller
        jobs, total = await _db_build_jobs.list_jobs(
            status=status,
            platform=platform,
            arch=arch,
            config=config,
            link=link,
            dag_id=dag_id,
            recipe_name=recipe_name,
            org_slug=org_slug,
            builder_id=builder_id,
            limit=limit,
            offset=offset,
            visible_to=(
                None
                if actor is not None and actor.role == TokenRole.admin
                else (actor.name if actor is not None else "")
            ),
        )
        return BuildJobListResponse(total=total, jobs=jobs)

    @app.get("/v1/builds/next-claimable", tags=["builds"])
    async def next_claimable_build(
        platform: str = Query(..., description="Target platform, e.g. 'macos'"),
        arch: str = Query("", description="Target arch; empty matches any"),
        capabilities: str = Query(
            "",
            description=(
                "Comma-separated capabilities the caller's host provides "
                "(e.g. 'cuda').  Jobs requiring a capability not listed here "
                "are never returned."
            ),
        ),
        free_disk_gb: int | None = Query(
            None,
            ge=0,
            description=(
                "Free scratch disk (whole GiB) on the caller's work volume.  "
                "Jobs needing more are never returned.  Omit it and no job is "
                "excluded — unknown fails open, as it does for a registered "
                "builder that advertises nothing."
            ),
        ),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Return the next pending job for *platform*, or 204 when none.

        The builder-oriented ``/v1/builders/{id}/next-job`` requires a
        registered builder to dispatch to.  A platform whose runners are
        ephemeral (macOS on GitHub-hosted runners) has no such builder, and
        registering one per CI run leaves a dead registration behind for a
        machine that no longer exists.  This selects work by *platform*
        instead, so a runner can drain the queue while staying anonymous.

        Ordering matches the dispatcher: highest priority first, then oldest.
        """
        _require_db_build_jobs()
        candidates, _total = await _db_build_jobs.list_jobs(
            status=BuildJobStatus.pending,
            platform=platform,
            arch=arch or None,
            limit=500,
            # Never hand a private org's job to a caller who cannot see it.
            visible_to=None if actor.role == TokenRole.admin else actor.name,
        )
        # Capability gate, mirroring _choose_builder: an anonymous drainer
        # states what its host provides; a job requiring anything more is
        # skipped rather than handed to a host where it would fail.
        have = {c.strip() for c in capabilities.split(",") if c.strip()}
        candidates = [j for j in candidates if set(j.required_capabilities or []) <= have]
        # Disk gate, same shape: a drainer that reports its free space is never
        # handed a job it cannot fit.  One that reports nothing is unchanged.
        if free_disk_gb is not None:
            candidates = [j for j in candidates if (j.min_disk_gb or 0) <= free_disk_gb]
        if not candidates:
            return Response(status_code=204)
        candidates.sort(key=lambda j: (-j.priority, j.submitted_at))
        return candidates[0]

    @app.get("/v1/builds/{job_id}", response_model=BuildJobInfo, tags=["builds"])
    async def get_build(
        job_id: int,
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """Get a single build job by ID (public unless it is a private org's)."""
        _require_db_build_jobs()
        info = await _db_build_jobs.get(job_id)
        if info is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(_auth or _caller, info)
        return info

    @app.post("/v1/builds/{job_id}/cancel", tags=["builds"])
    async def cancel_build(
        job_id: int,
        force: bool = Query(
            False,
            description=(
                "Also cancel a running or dispatched job. Use this to "
                "recover from stuck jobs whose builder has died. "
                "Cascades to downstream dependents."
            ),
        ),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Cancel a build job.

        Without ``force``, only pending/dispatched jobs are cancelled
        (running jobs are left untouched so the API can't race with a
        live builder). With ``force=true``, dispatched/running jobs are
        also transitioned to cancelled and downstream dependents are
        cascade-cancelled, and the builder is notified via WebSocket.
        """
        _require_db_build_jobs()
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        cascaded = 0
        # Cancel + the force-cascade + audit commit as one unit; the no-op
        # path (running-without-force / already-terminal / already
        # cancelled) records nothing.
        async with _audit_txn(
            AuditAction.build_cancel,
            actor.name,
            str(job_id),
            "force" if force else "",
        ) as ac:
            info, changed = await _db_build_jobs.cancel_and_report(job_id, force=force)
            if info is None:
                raise HTTPException(404, f"build job {job_id} not found")
            if changed:
                if force:
                    cascaded = await _db_build_jobs.cancel_downstream(job_id)
            elif force and info.status == BuildJobStatus.cancelled:
                # Repeating a forced cancel on an already-cancelled job: the
                # job itself does not change again (no second audit entry,
                # webhook or job.cancel push).  Its dependents can never run,
                # though, and a first cancel WITHOUT force left them pending,
                # so the cascade still applies -- and only counts as a change
                # when it actually cancelled something.
                cascaded = await _db_build_jobs.cancel_downstream(job_id)
                if cascaded:
                    ac.detail = f"force; cascade only ({cascaded} dependents)"
                else:
                    ac.skip = True
            else:
                ac.skip = True
        if not changed and not cascaded:
            # The store no-op'd: running without force, already terminal, or
            # already cancelled by an earlier call.
            return {"message": "no-op", "id": job_id, "status": info.status}
        if not changed:
            # Cascade-only repeat: the job was already cancelled (and its
            # builder, if any, already told); report the dependents only.
            await emit_webhook_event(
                "build.cancelled",
                {
                    "job_id": job_id,
                    "recipe_name": info.recipe_name,
                    "platform": info.platform,
                    "cancelled_by": actor.name,
                    "forced": force,
                    "cascaded": cascaded,
                    "cascade_only": True,
                },
                org_slug=info.org_slug,
            )
            return {
                "message": "dependents cancelled",
                "id": job_id,
                "status": info.status,
                "cascaded": cascaded,
            }
        # Notify the builder + webhook subscribers after the commit.
        if force and info.builder_id is not None:
            await _ws_send(
                info.builder_id,
                {
                    "type": "job.cancel",
                    "job_id": job_id,
                    "message": f"force-cancelled by {actor.name}",
                },
            )
        await emit_webhook_event(
            "build.cancelled",
            {
                "job_id": job_id,
                "recipe_name": info.recipe_name,
                "platform": info.platform,
                "cancelled_by": actor.name,
                "forced": force,
                "cascaded": cascaded,
            },
            org_slug=info.org_slug,
        )
        return {
            "message": "job cancelled",
            "id": job_id,
            "status": info.status,
            "cascaded": cascaded,
        }

    @app.post("/v1/builds/dag/{dag_id}/cancel", tags=["builds"])
    async def cancel_dag(
        dag_id: str,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Cancel all pending/dispatched jobs in a DAG."""
        _require_db_build_jobs()
        await _assert_dag_visible(actor, dag_id)
        async with _audit_txn(
            AuditAction.build_cancel,
            actor.name,
            f"dag:{dag_id}",
        ) as ac:
            count = await _db_build_jobs.cancel_dag(dag_id)
            ac.detail = f"{count} jobs cancelled"
        await emit_webhook_event(
            "build.cancelled",
            {
                "dag_id": dag_id,
                "cancelled": count,
                "cancelled_by": actor.name,
            },
        )
        return {"message": "dag cancelled", "dag_id": dag_id, "cancelled": count}

    @app.post("/v1/builds/{job_id}/pause", tags=["builds"])
    async def pause_build(
        job_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Pause a pending or dispatched build job."""
        _require_db_build_jobs()
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        info, changed = await _db_build_jobs.pause_and_report(job_id)
        if info is None:
            raise HTTPException(404, f"build job {job_id} not found")
        if not changed:
            # Not pending/dispatched (any more): a job claimed while this ran
            # keeps running, and says so rather than claiming to be paused.
            return {"message": "no-op", "id": job_id, "status": info.status}
        return {"message": "job paused", "id": job_id, "status": info.status}

    @app.post("/v1/builds/{job_id}/resume", tags=["builds"])
    async def resume_build(
        job_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Resume a paused build job back to pending."""
        _require_db_build_jobs()
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        info, changed = await _db_build_jobs.resume_and_report(job_id)
        if info is None:
            raise HTTPException(404, f"build job {job_id} not found")
        if not changed:
            return {"message": "no-op", "id": job_id, "status": info.status}
        return {"message": "job resumed", "id": job_id, "status": info.status}

    @app.post("/v1/builds/dag/{dag_id}/pause", tags=["builds"])
    async def pause_dag(
        dag_id: str,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Pause all pending/dispatched jobs in a DAG."""
        _require_db_build_jobs()
        await _assert_dag_visible(actor, dag_id)
        count = await _db_build_jobs.pause_dag(dag_id)
        return {"message": "dag paused", "dag_id": dag_id, "paused": count}

    @app.post("/v1/builds/dag/{dag_id}/resume", tags=["builds"])
    async def resume_dag(
        dag_id: str,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Resume all paused jobs in a DAG back to pending."""
        _require_db_build_jobs()
        await _assert_dag_visible(actor, dag_id)
        count = await _db_build_jobs.resume_dag(dag_id)
        return {"message": "dag resumed", "dag_id": dag_id, "resumed": count}

    @app.post(
        "/v1/builds/{job_id}/claim",
        response_model=BuildJobInfo,
        tags=["builds"],
    )
    async def claim_build(
        job_id: int,
        body: BuildJobClaimRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """A worker claims a pending or dispatched job → running.

        ``builder_id`` may be omitted by an unregistered worker draining a
        queue for a platform with no persistent builder (macOS).  Such a
        claim must still say who it is, so ``claimant`` is required in that
        case — a running job is never anonymous.
        """
        _require_db_build_jobs()
        if body.builder_id is None and not body.claimant.strip():
            raise HTTPException(
                422, "claim requires either builder_id or claimant (a job may not be anonymous)"
            )
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        # Refuse a *running* job that belongs to someone else.  ``claim``
        # silently no-ops on a non-claimable job and hands the row back, so
        # without this the loser of a race gets a 200 and builds a job another
        # worker is already building.  That was unreachable while every job was
        # dispatched to exactly one builder, but unregistered workers select by
        # platform, so two of them can now reach the same job.
        #
        # Re-claiming a job you already hold stays idempotent: a builder whose
        # claim response was lost to a network blip must be able to retry.
        # Terminal states keep no-opping, as before.
        if _existing.status == BuildJobStatus.running:
            _claimant = body.claimant.strip()
            mine = (body.builder_id is not None and _existing.builder_id == body.builder_id) or (
                bool(_claimant) and _existing.claimed_by == _claimant
            )
            if not mine:
                raise HTTPException(409, f"build job {job_id} is already running")
        _who = f"builder #{body.builder_id}" if body.builder_id is not None else body.claimant
        reclaimed = False
        async with _audit_txn(
            AuditAction.build_claim,
            actor.name,
            str(job_id),
            _who,
        ) as ac:
            try:
                info = await _db_build_jobs.claim(
                    job_id, body.builder_id, claimant=body.claimant.strip()
                )
            except BuildJobAlreadyClaimedError:
                # The pre-check above only sees a snapshot; between it and the
                # claim another worker can win the job.  ``claim`` settles it
                # atomically, so trust that verdict here.  Re-claiming a job we
                # already hold stays idempotent (a builder whose claim response
                # was lost must be able to retry); anything else means the other
                # worker owns it and we must NOT build it too.
                _held = await _db_build_jobs.get(job_id)
                _claimant_now = body.claimant.strip()
                _mine = _held is not None and (
                    (body.builder_id is not None and _held.builder_id == body.builder_id)
                    or (bool(_claimant_now) and _held.claimed_by == _claimant_now)
                )
                if not _mine:
                    raise HTTPException(409, f"build job {job_id} is already running") from None
                info = _held
                # Idempotent re-claim by the holder: nothing changed, so no
                # second audit entry and no second build.started.
                reclaimed = True
                ac.skip = True
            if info is None:
                raise HTTPException(404, f"build job {job_id} not found")
            if info.status != BuildJobStatus.running:
                # claim() hands back a job it could not claim -- cancelled,
                # paused, already finished -- unchanged.  Answering that with
                # 200 made every builder build (and publish) a dead job: they
                # skip on 409 only.  Raising inside the block rolls the audit
                # row back, and returning before the webhook sends no
                # build.started for a job that never started.
                raise HTTPException(
                    409,
                    f"build job {job_id} is {info.status}; only a pending or "
                    "dispatched job can be claimed",
                )
        if reclaimed:
            return info
        await emit_webhook_event(
            "build.started",
            {
                "job_id": job_id,
                "recipe_name": info.recipe_name,
                "platform": info.platform,
                "arch": info.arch,
                "builder_id": body.builder_id,
                "claimed_by": info.claimed_by,
            },
            org_slug=info.org_slug,
        )
        return info

    def _refused_job_report(exc: BuildJobNotActiveError) -> BuildJobInfo:
        """Answer a complete/fail report the store refused.

        A repeat of the report that already finished the job -- a builder
        retrying after a lost response, or the second copy of a job that ran
        twice -- is harmless: 200 with the job as it stands, and no second
        webhook, cascade or audit entry.  Anything else is a 409 and changes
        nothing: a fail after the job succeeded, a complete after it failed,
        timed out or was cancelled, or a report for a job nobody has been
        dispatched or has claimed.
        """
        _log_refused_job_report(exc, "http")
        if exc.is_repeat and exc.info is not None:
            return exc.info
        raise HTTPException(409, str(exc)) from None

    @app.post(
        "/v1/builds/{job_id}/complete",
        response_model=BuildJobInfo,
        tags=["builds"],
    )
    async def complete_build(
        job_id: int,
        body: BuildJobCompleteRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Report a build job as completed successfully.

        Only a dispatched or running job can be completed.  Repeating the
        report for a job that already succeeded answers 200 and changes
        nothing; a report for any other job (failed, cancelled, timed out,
        unschedulable, or never handed out) is a 409 and changes nothing.
        A report that names its reporter (``builder_id`` / ``claimant``) is
        also a 409 when the job is now held by someone else.
        """
        _require_db_build_jobs()
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        try:
            async with _audit_txn(AuditAction.build_complete, actor.name, str(job_id)):
                info = await _db_build_jobs.complete(
                    job_id,
                    result_archive_url=body.result_archive_url,
                    builder_id=body.builder_id,
                    claimant=body.claimant,
                )
                if info is None:
                    raise HTTPException(404, f"build job {job_id} not found")
        except BuildJobNotActiveError as exc:
            return _refused_job_report(exc)
        await emit_webhook_event(
            "build.completed",
            {
                "job_id": job_id,
                "recipe_name": info.recipe_name,
                "platform": info.platform,
                "arch": info.arch,
                "result_archive_url": info.result_archive_url or "",
            },
            org_slug=info.org_slug,
        )
        # Check if the entire DAG is now complete
        if info.dag_id:
            done = await _db_build_jobs.is_dag_complete(info.dag_id)
            if done:
                summary = await _db_build_jobs.dag_summary(info.dag_id)
                await emit_webhook_event(
                    "build.dag_completed",
                    summary,
                    org_slug=info.org_slug,
                )
        return info

    @app.post(
        "/v1/builds/{job_id}/fail",
        response_model=BuildJobInfo,
        tags=["builds"],
    )
    async def fail_build(
        job_id: int,
        body: BuildJobFailRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Report a build job as failed, cascade-cancelling its dependents.

        Only a dispatched or running job can be failed.  Repeating the report
        for a job that already failed answers 200 and changes nothing; a
        report for any other job is a 409, changes nothing and cancels no
        dependents -- above all a late fail for a job that already succeeded.
        A report that names its reporter (``builder_id`` / ``claimant``) is
        also a 409 when the job is now held by someone else.
        """
        _require_db_build_jobs()
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        try:
            async with _audit_txn(
                AuditAction.build_fail,
                actor.name,
                str(job_id),
                body.error_message[:200] if body.error_message else "",
            ):
                info = await _db_build_jobs.fail(
                    job_id,
                    error_message=body.error_message,
                    builder_id=body.builder_id,
                    claimant=body.claimant,
                )
                if info is None:
                    raise HTTPException(404, f"build job {job_id} not found")
                # Cascade-cancel downstream dependents in the same transaction.
                # Only a fail that landed gets here: a refused one raised
                # above and cascades nothing.
                cascaded = await _db_build_jobs.cancel_downstream(job_id)
        except BuildJobNotActiveError as exc:
            return _refused_job_report(exc)
        await emit_webhook_event(
            "build.failed",
            {
                "job_id": job_id,
                "recipe_name": info.recipe_name,
                "platform": info.platform,
                "arch": info.arch,
                "error_message": body.error_message or "",
                "cascaded": cascaded,
            },
            org_slug=info.org_slug,
        )
        # Check if the entire DAG is now complete
        if info.dag_id:
            done = await _db_build_jobs.is_dag_complete(info.dag_id)
            if done:
                summary = await _db_build_jobs.dag_summary(info.dag_id)
                await emit_webhook_event(
                    "build.dag_completed",
                    summary,
                    org_slug=info.org_slug,
                )
        return info

    # ── Build log endpoints ─────────────────────────────────

    @app.patch(
        "/v1/builds/{job_id}/log",
        response_model=BuildJobInfo,
        tags=["builds"],
    )
    async def append_build_log(
        job_id: int,
        body: BuildLogAppendRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Append a chunk of log data to a build job's log."""
        _require_db_build_jobs()
        _existing = await _db_build_jobs.get(job_id)
        if _existing is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(actor, _existing)
        state = _get_state()
        info = await _db_build_jobs.append_log(job_id, body.data, logs_dir=state.logs_dir())
        if info is None:
            raise HTTPException(404, f"build job {job_id} not found")
        return info

    @app.get(
        "/v1/builds/{job_id}/log",
        tags=["builds"],
    )
    async def download_build_log(
        job_id: int,
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """Download the full log for a build job (public unless it is a private org's)."""
        _require_db_build_jobs()
        _job = await _db_build_jobs.get(job_id)
        if _job is None:
            raise HTTPException(404, f"build job {job_id} not found")
        await _assert_build_visible(_auth or _caller, _job)
        state = _get_state()
        path = await _db_build_jobs.get_log_path(job_id, logs_dir=state.logs_dir())
        if path is None:
            raise HTTPException(404, f"no log available for build job {job_id}")
        return FileResponse(
            path,
            media_type="text/plain",
            filename=path.name,
        )

    @app.delete(
        "/v1/builds/{job_id}/log",
        tags=["builds"],
    )
    async def delete_build_log(
        job_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Delete a build job's log (admin only)."""
        _require_db_build_jobs()
        state = _get_state()
        deleted = await _db_build_jobs.delete_log(job_id, logs_dir=state.logs_dir())
        if not deleted:
            raise HTTPException(404, f"build job {job_id} not found")
        return {"ok": True, "job_id": job_id}

    @app.get(
        "/v1/builds/{job_id}/log/stream",
        tags=["builds"],
    )
    async def stream_build_log(
        job_id: int,
        token: str | None = Query(None),
        authorization: str | None = Header(None),
    ):
        """Stream a build job's log as Server-Sent Events.

        Reads existing log content and then tails for new data.
        The stream ends when the job reaches a terminal state.

        Accepts authentication via Authorization header or ``?token=``
        query parameter (needed for ``EventSource`` which cannot send
        custom headers).
        """
        _require_db_build_jobs()
        # Accept auth from either header or query param.  None is fine: a
        # public job's log is public.  A token that is presented must verify.
        raw = _extract_token(authorization) or token
        record = None
        if raw is not None:
            record = await _authenticate_token(raw)
            if record is None:
                raise HTTPException(401, "invalid or expired token")
            # Grace secrets are data-plane-only (publish/upload); privileged
            # build-log access is not opted in, so reject them here too.
            _reject_grace_secret(record)
        elif _get_state().require_auth_for_reads:
            raise HTTPException(401, "this server requires authentication for reads")
        # Enforce org membership when the job exists; a missing job falls through
        # to the generator's existing "job not found" SSE event (preserved contract).
        _job = await _db_build_jobs.get(job_id)
        if _job is not None:
            await _assert_build_visible(record, _job)
        state = _get_state()

        return StreamingResponse(
            _build_log_events(job_id, state.logs_dir(), raw, _assert_build_visible),
            media_type="text/event-stream",
        )

    # ── Builder next-job (long-poll) ────────────────────────

    @app.get(
        "/v1/builders/{builder_id}/next-job",
        tags=["builders"],
    )
    async def builder_next_job(
        builder_id: int,
        timeout: int = Query(default=30, ge=1, le=60),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Long-poll for the next dispatched job for a builder.

        Blocks for up to ``timeout`` seconds (default 30, max 60).
        Returns a job object or 204 No Content.
        """
        _require_db_build_jobs()
        _require_db_builders()
        await _require_builder_identity(actor, builder_id)
        deadline = time.time() + timeout
        while time.time() < deadline:
            info = await _db_build_jobs.next_job_for_builder(builder_id)
            if info is not None:
                return info
            await asyncio.sleep(1)
        return Response(status_code=204)

    # ── Builder WebSocket ───────────────────────────────────

    @app.websocket("/v1/builders/{builder_id}/ws")
    async def builder_ws(websocket: WebSocket, builder_id: int):
        """Persistent WebSocket for a builder.

        The builder authenticates with ``Authorization: Bearer <token>``
        (older builders pass ``token`` as a query parameter).  Once
        connected the builder receives ``job.dispatch``, ``job.cancel``,
        ``job.timeout``, ``recipe.push``, ``builder.update`` and ``ping``
        messages from the server, and sends ``heartbeat`` and ``pong``.  A
        heartbeat that names the jobs being built (``job_ids``) gets a
        ``heartbeat_ack`` carrying ``stale_jobs`` (see ``_stale_jobs``).

        Job-state changes -- claim, log, complete, fail -- go over HTTP
        only, where org visibility, the holder check, auditing and webhooks
        are enforced; the ``job.claim``/``job.log``/``job.complete``/
        ``job.fail`` frames are answered with an ``error`` frame and change
        nothing (see ``_WS_HTTP_ONLY_JOB_FRAMES``).
        """
        # Authenticate: the Authorization header, as on every HTTP endpoint;
        # the ``token`` query parameter is the fallback for older builders.  A
        # query string is written to every proxy access log on the way.
        token_value = ""
        _authz = websocket.headers.get("authorization", "")
        if _authz[:7].lower() == "bearer ":
            token_value = _authz[7:].strip()
        if not token_value:
            token_value = websocket.query_params.get("token", "")
        if not token_value:
            await websocket.close(code=4001, reason="missing token")
            return
        actor = await _authenticate_token(token_value)
        if actor is None:
            await websocket.close(code=4001, reason="invalid token")
            return
        if actor.role not in (TokenRole.publisher, TokenRole.admin):
            await websocket.close(code=4003, reason="insufficient role")
            return
        # A pre-rotation grace secret must not open a long-lived builder
        # session that outlives the grace window (grace secrets are
        # data-plane-only; _reject_grace_secret can't be used here because
        # it raises HTTP, not a WS close).
        if actor.via_previous_hash:
            await websocket.close(code=4003, reason="pre-rotation secret not allowed")
            return

        # Validate builder exists
        if not _use_db or _db_builders is None:
            await websocket.close(code=4004, reason="builders not available")
            return
        info = await _db_builders.get(builder_id)
        if info is None:
            await websocket.close(code=4004, reason="builder not found")
            return
        # Same owner-or-admin rule the HTTP builder endpoints apply, enforced
        # here as a close because this handler cannot raise HTTPException.
        # Without it any publisher token could connect as any builder_id and
        # displace the real builder's socket in _ws_builders.
        if not _owns_builder(actor, info):
            await websocket.close(code=4003, reason="token does not own this builder")
            return

        await websocket.accept()
        _ws_builders[builder_id] = websocket
        logger.info("builder %d connected via WebSocket", builder_id)

        last_reauth = time.monotonic()
        refused_frame_types: set[str] = set()  # log each refused type once
        try:
            while True:
                # Block for a frame, but wake at least once per re-auth interval
                # so an idle socket is still re-verified promptly.
                try:
                    data = await asyncio.wait_for(
                        websocket.receive_json(),
                        timeout=_WS_REAUTH_INTERVAL_SECONDS,
                    )
                except asyncio.TimeoutError:
                    data = None

                # Re-verify the token periodically: one-shot auth at connect is
                # not enough for a long-lived socket, so a revoked, expired, or
                # rotated credential loses job-plane access here instead of
                # surviving until the builder happens to disconnect.
                now = time.monotonic()
                if data is None or now - last_reauth >= _WS_REAUTH_INTERVAL_SECONDS:
                    rejection = _ws_reauth_rejection(await _authenticate_token(token_value))
                    if rejection is not None:
                        code, reason = rejection
                        logger.info(
                            "builder %d socket closed on re-auth: %s",
                            builder_id,
                            reason,
                        )
                        await websocket.close(code=code, reason=reason)
                        break
                    last_reauth = now
                if data is None:
                    continue

                msg_type = data.get("type", "")

                if msg_type == "heartbeat":
                    status = data.get("status", "online")
                    current_jobs = data.get("current_jobs", 0)
                    beat = await _db_builders.heartbeat(
                        builder_id,
                        status=status,
                        current_jobs=current_jobs,
                        reconcile=True,
                        # Absent from an older agent's frame -> None -> the
                        # stored figure is left alone (never zeroed).
                        free_disk_gb=data.get("free_disk_gb"),
                        system=_ws_system_stats(data.get("system")),
                    )
                    if beat is None:
                        # The row is gone (unregistered, or the database was
                        # reset).  Acking would keep the builder believing it
                        # reports in while nothing is recorded; closing sends
                        # it back to its HTTP heartbeat, whose 404 makes it
                        # register again.
                        logger.info(
                            "builder %d no longer registered; closing its socket", builder_id
                        )
                        await websocket.close(code=4004, reason="builder not found")
                        break
                    _live_poke("builders")
                    ack: dict = {"type": "heartbeat_ack"}
                    stale = await _stale_jobs(builder_id, data.get("job_ids"))
                    if stale is not None:
                        ack["stale_jobs"] = stale
                    await websocket.send_json(ack)

                elif msg_type in _WS_HTTP_ONLY_JOB_FRAMES:
                    # Job-state frames are HTTP-only; see
                    # _WS_HTTP_ONLY_JOB_FRAMES.  Refused without touching the
                    # job, and the socket stays up for heartbeats/dispatch.
                    if msg_type not in refused_frame_types:
                        refused_frame_types.add(msg_type)
                        logger.warning(
                            "builder %d sent %s over WebSocket; refused (HTTP only)",
                            builder_id,
                            msg_type,
                        )
                    await websocket.send_json(_ws_job_frame_refusal(msg_type, data.get("job_id")))

                elif msg_type == "pong":
                    pass  # response to server ping

                else:
                    await websocket.send_json(
                        {"type": "error", "message": f"unknown type: {msg_type}"}
                    )

        except WebSocketDisconnect:
            logger.info("builder %d WebSocket disconnected", builder_id)
        except Exception:
            logger.exception("builder %d WebSocket error", builder_id)
        finally:
            _ws_forget(builder_id, websocket)

    # ── Recipe distribution endpoints ───────────────────────

    def _require_db_recipes():
        if not _use_db or _db_recipes is None:
            raise HTTPException(
                501,
                "recipe distribution requires a database backend (set CVCPKG_DATABASE_URL)",
            )

    @app.post(
        "/v1/recipes/{name}",
        response_model=RecipeInfo,
        tags=["recipes"],
    )
    async def upload_recipe(
        name: str,
        file: UploadFile,
        org_slug: str = Query("", max_length=255),
        version: str = Query("", max_length=128),
        recipe_hash: str = Query("", max_length=128),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Upload or update a recipe bundle (tar.gz)."""
        import re as _re_mod

        _require_db_recipes()
        # Validate name
        if not _re_mod.match(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$", name):
            raise HTTPException(400, "invalid recipe name")

        # Validate + authorize the org namespace: org_slug lands in a
        # filesystem path (recipe_bundles/<org_slug>), so a bare length bound
        # would allow traversal, and any publisher could otherwise write into
        # another org's private recipe namespace.
        if org_slug:
            from cvcpkg.server.models import validate_org_slug

            slug_err = validate_org_slug(org_slug)
            if slug_err:
                raise HTTPException(422, slug_err)
            if actor.role != TokenRole.admin and _db_orgs is not None:
                if not await _db_orgs.is_member(org_slug, actor.name):
                    raise HTTPException(403, "not a member of this organization")

        state = _get_state()
        recipes_dir = state.state_dir / "recipe_bundles"
        if org_slug:
            recipes_dir = recipes_dir / org_slug
        recipes_dir.mkdir(parents=True, exist_ok=True)

        dest = recipes_dir / f"{name}.tar.gz"
        # Write uploaded file
        content = await file.read()
        # Reject bundles with path-traversal / link-escape members so a poisoned
        # recipe can't write outside the extraction dir on a client that later
        # unpacks it (defense in depth alongside safe_tar_extractall).
        import io as _io_mod
        import tarfile as _tf_mod

        try:
            from cvcpkg._archive import tar_has_unsafe_member

            with _tf_mod.open(fileobj=_io_mod.BytesIO(content), mode="r:gz") as _chk:
                _bad_member = tar_has_unsafe_member(_chk)
        except _tf_mod.TarError as exc:
            raise HTTPException(400, "recipe bundle is not a valid tar.gz") from exc
        if _bad_member is not None:
            raise HTTPException(400, f"unsafe recipe bundle member: {_bad_member!r}")
        dest.write_bytes(content)
        bundle_size = len(content)

        async with _audit_txn(
            AuditAction.recipe_upload,
            actor.name,
            name,
            f"version={version} org={org_slug}" if org_slug else f"version={version}",
        ):
            info = await _db_recipes.upload(
                name=name,
                bundle_path=str(dest),
                bundle_size=bundle_size,
                uploaded_by=actor.name,
                version=version,
                recipe_hash=recipe_hash,
                org_slug=org_slug,
            )
        # Notify connected builders of the new/updated recipe
        bundle_url = f"/v1/recipes/{name}"
        if org_slug:
            bundle_url += f"?org_slug={org_slug}"
        await _ws_broadcast(
            {
                "type": "recipe.push",
                "recipe": {
                    "name": name,
                    "version": version,
                    "bundle_url": bundle_url,
                },
            }
        )
        return info

    @app.get(
        "/v1/recipes",
        response_model=RecipeListResponse,
        tags=["recipes"],
    )
    async def list_recipes(
        org_slug: str | None = Query(None),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """List server-managed recipe bundles.

        Public: recipes with no org or in a public org are listed for anyone,
        anonymous callers included; a private org's only for its members and
        admins.
        """
        _require_db_recipes()
        actor = _auth or _caller
        is_admin = actor is not None and actor.role == TokenRole.admin
        allowed: set[str] | None = None
        if not is_admin and _db_orgs is not None:
            allowed = {""} | (
                await _db_orgs.member_org_slugs(actor.name) if actor is not None else set()
            )
            if org_slug is not None and org_slug not in allowed:
                _o = await _db_orgs.get(org_slug)
                if _o is not None and _o.is_private:
                    raise HTTPException(403, "not a member of this organization")
        recipes, total = await _db_recipes.list_recipes(
            org_slug=org_slug, limit=limit, offset=offset
        )
        if allowed is not None and org_slug is None:
            _priv: dict[str, bool] = {}
            visible = []
            for r in recipes:
                o = r.org_slug or ""
                if o in allowed:
                    visible.append(r)
                    continue
                if o not in _priv:
                    _oi = await _db_orgs.get(o)
                    _priv[o] = bool(_oi and _oi.is_private)
                if not _priv[o]:
                    visible.append(r)
            if len(visible) != len(recipes):
                total = len(visible)
            recipes = visible
        return RecipeListResponse(total=total, recipes=recipes)

    @app.get(
        "/v1/recipes/bundle",
        tags=["recipes"],
    )
    async def get_recipe_set_bundle(
        org_slug: str = Query("", description="Organization scope (empty = base set)"),
        _auth: TokenRecord | None = Depends(optional_reader_auth),
        _caller: TokenRecord | None = Depends(optional_token),
    ):
        """Download the full recipe set as a single tar.gz bundle.

        Returns all recipes on the server (or all recipes for an org)
        combined into one tarball.  Used by ``cvcpkg recipe pull-all``
        and by the ``_try_pull_server_recipes()`` fallback.

        Falls back to bundled/local recipes when no DB is configured.
        """
        import io
        import tarfile

        buf = io.BytesIO()

        # Private-org recipe sets are visible only to members / admins.
        if org_slug and _use_db and _db_orgs is not None:
            _org = await _db_orgs.get(org_slug)
            if _org is not None and _org.is_private:
                _is_admin = _caller is not None and _caller.role == TokenRole.admin
                if not _is_admin and (
                    _caller is None or not await _db_orgs.is_member(org_slug, _caller.name)
                ):
                    raise HTTPException(404, "no recipes available")

        if _use_db and _db_recipes is not None:
            recipes_list, _ = await _db_recipes.list_recipes(
                org_slug=org_slug or None, limit=10000, offset=0
            )
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for r in recipes_list:
                    bundle_path = await _db_recipes.get_bundle_path(r.name, org_slug=r.org_slug)
                    if bundle_path and Path(bundle_path).is_file():
                        with tarfile.open(bundle_path, "r:gz") as inner:
                            for member in inner.getmembers():
                                if member.name.startswith("/") or ".." in Path(member.name).parts:
                                    continue
                                f = inner.extractfile(member) if member.isfile() else None
                                tar.addfile(member, f)
        else:
            from cvcpkg.builder import RecipeError, find_recipes_dir

            try:
                recipes_dir = find_recipes_dir()
            except RecipeError as exc:
                raise HTTPException(404, "no recipes available") from exc

            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for entry in sorted(recipes_dir.iterdir()):
                    if not entry.is_dir() or entry.name.startswith((".", "__")):
                        continue
                    if not (entry / "recipe.yaml").is_file():
                        continue
                    for f in sorted(entry.rglob("*")):
                        if f.is_file():
                            arcname = str(f.relative_to(recipes_dir))
                            tar.add(str(f), arcname=arcname)
                common_dir = recipes_dir / "_common"
                if common_dir.is_dir():
                    for f in sorted(common_dir.rglob("*")):
                        if f.is_file():
                            arcname = str(f.relative_to(recipes_dir))
                            tar.add(str(f), arcname=arcname)

        buf.seek(0)
        label = f"recipes-{org_slug}.tar.gz" if org_slug else "recipes.tar.gz"
        return StreamingResponse(
            buf,
            media_type="application/gzip",
            headers={
                "Content-Disposition": f'attachment; filename="{label}"',
                "Content-Length": str(buf.getbuffer().nbytes),
            },
        )

    @app.get(
        "/v1/recipes/{name}",
        tags=["recipes"],
    )
    async def get_recipe_bundle(
        name: str,
        org_slug: str = Query(""),
        actor: TokenRecord = Depends(require_role(TokenRole.publisher, TokenRole.admin)),
    ):
        """Download a recipe bundle (tar.gz).

        With ``org_slug``, the org's own recipe of that name, else the public
        one: an org holds only the recipes it owns, and the rest of what they
        depend on is public. ``X-Cvcpkg-Recipe-Org`` names the namespace that
        answered ("" for public). A builder resolves a job's dependency closure
        by fetching each dep's recipe in the job's org, and drops the deps of
        any recipe it cannot fetch: before this fallback, a cvc-org job lost
        everything freetype needs (brotli), and NetBSD's libcvc failed to link.
        """
        _require_db_recipes()
        if org_slug and _db_orgs is not None and actor.role != TokenRole.admin:
            _o = await _db_orgs.get(org_slug)
            if (
                _o is not None
                and _o.is_private
                and not await _db_orgs.is_member(org_slug, actor.name)
            ):
                raise HTTPException(404, f"recipe '{name}' not found")
        served_org = org_slug
        info = await _db_recipes.get(name, org_slug=org_slug)
        if info is None and org_slug:
            served_org = ""
            info = await _db_recipes.get(name, org_slug="")
        if info is None:
            raise HTTPException(404, f"recipe '{name}' not found")
        bundle_path = await _db_recipes.get_bundle_path(name, org_slug=served_org)
        if bundle_path is None or not Path(bundle_path).is_file():
            raise HTTPException(404, f"recipe bundle for '{name}' not found on disk")
        return FileResponse(
            bundle_path,
            media_type="application/gzip",
            filename=f"{name}.tar.gz",
            headers={"X-Cvcpkg-Recipe-Org": served_org},
        )

    @app.delete(
        "/v1/recipes/{name}",
        tags=["recipes"],
    )
    async def delete_recipe(
        name: str,
        org_slug: str = Query(""),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Delete a recipe bundle (admin only)."""
        _require_db_recipes()
        # Try to remove bundle file
        bundle_path = await _db_recipes.get_bundle_path(name, org_slug=org_slug)
        if bundle_path and Path(bundle_path).is_file():
            Path(bundle_path).unlink()

        async with _audit_txn(AuditAction.recipe_delete, actor.name, name):
            deleted = await _db_recipes.delete(name, org_slug=org_slug)
            if not deleted:
                raise HTTPException(404, f"recipe '{name}' not found")
        return {"ok": True, "name": name}

    @app.post(
        "/v1/recipes/{name}/register",
        tags=["recipes"],
    )
    async def register_recipe_placeholder(
        name: str,
        request: Request,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Register a recipe as a placeholder package in the catalog.

        Creates a catalog entry with no build artifacts so the recipe
        is discoverable.  Remote builders or local users can then
        build the actual package.  If a built version already exists,
        this is a no-op.
        """
        import re as _re_mod

        _require_db_recipes()
        if not _re_mod.match(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$", name):
            raise HTTPException(400, "invalid recipe name")

        body = await request.json()
        version = body.get("version", "")
        description = body.get("description", "")
        homepage = body.get("homepage", "")
        pkg_license = body.get("license", "")
        maintainer = body.get("maintainer", "")
        org_slug = body.get("org_slug", "")

        # Check if a built version already exists — skip if so
        if _db_packages is not None and version:
            pkgs, _ = await _db_packages.get_bundles(limit=10)
            for p in pkgs:
                if p.name == name and p.version == version and p.archive_url:
                    return {"ok": True, "name": name, "status": "already_built"}

        # Register as a placeholder — no archive, no sha256
        if _db_packages is not None and version:
            await _db_packages.add_package(
                name=name,
                version=version,
                platform="any",
                arch="noarch",
                build_type=NEUTRAL_CONFIG,
                link=NEUTRAL_LINK,
                sha256="",
                size_bytes=0,
                archive_url="",
                description=description,
                homepage=homepage,
                pkg_license=pkg_license,
                maintainer=maintainer,
                org_slug=org_slug,
                published_by=actor.name,
            )
            await _db_audit.record(
                action=AuditAction.publish,
                actor=actor.name,
                target=f"{name}=={version}",
                detail="placeholder (recipe publish, no artifacts)",
            )

        return {"ok": True, "name": name, "status": "registered"}

    # ── Webhook endpoints ──────────────────────────────────

    def _require_db_webhooks():
        if not _use_db or _db_webhooks is None:
            raise HTTPException(
                501,
                "webhooks require a database backend (set CVCPKG_DATABASE_URL)",
            )

    @app.post(
        "/v1/webhooks",
        response_model=WebhookInfo,
        tags=["webhooks"],
    )
    async def register_webhook(
        body: WebhookRegisterRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Register a new webhook (admin only)."""
        _require_db_webhooks()
        if not _url_target_allowed(body.url):
            raise HTTPException(
                422, "webhook url must be an http(s) URL resolving to a public address"
            )
        async with _audit_txn(
            AuditAction.webhook_register, actor.name, "", f"url={body.url}"
        ) as ac:
            info = await _db_webhooks.register(
                url=body.url,
                events=body.events,
                registered_by=actor.name,
                org_slug=body.org_slug,
            )
            ac.target = str(info.id)
        return info

    @app.get(
        "/v1/webhooks",
        response_model=WebhookListResponse,
        tags=["webhooks"],
    )
    async def list_webhooks(
        org_slug: str | None = Query(None),
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """List registered webhooks (admin only)."""
        _require_db_webhooks()
        webhooks, total = await _db_webhooks.list_webhooks(
            org_slug=org_slug,
            limit=limit,
            offset=offset,
        )
        return WebhookListResponse(total=total, webhooks=webhooks)

    @app.get(
        "/v1/webhooks/{webhook_id}",
        response_model=WebhookInfo,
        tags=["webhooks"],
    )
    async def get_webhook(
        webhook_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Get details for a webhook (admin only)."""
        _require_db_webhooks()
        info = await _db_webhooks.get(webhook_id)
        if info is None:
            raise HTTPException(404, f"webhook {webhook_id} not found")
        return info

    @app.patch(
        "/v1/webhooks/{webhook_id}",
        response_model=WebhookInfo,
        tags=["webhooks"],
    )
    async def update_webhook(
        webhook_id: int,
        body: WebhookUpdateRequest,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Update a webhook (admin only)."""
        _require_db_webhooks()
        async with _audit_txn(AuditAction.webhook_update, actor.name, str(webhook_id)):
            info = await _db_webhooks.update(
                webhook_id,
                url=body.url,
                events=body.events,
                active=body.active,
            )
            if info is None:
                raise HTTPException(404, f"webhook {webhook_id} not found")
        return info

    @app.delete(
        "/v1/webhooks/{webhook_id}",
        tags=["webhooks"],
    )
    async def delete_webhook(
        webhook_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Delete a webhook (admin only)."""
        _require_db_webhooks()
        async with _audit_txn(AuditAction.webhook_delete, actor.name, str(webhook_id)):
            deleted = await _db_webhooks.delete(webhook_id)
            if not deleted:
                raise HTTPException(404, f"webhook {webhook_id} not found")
        return {"ok": True, "id": webhook_id}

    @app.post(
        "/v1/webhooks/{webhook_id}/test",
        tags=["webhooks"],
    )
    async def test_webhook(
        webhook_id: int,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Send a test payload to a webhook."""
        _require_db_webhooks()
        info = await _db_webhooks.get(webhook_id)
        if info is None:
            raise HTTPException(404, f"webhook {webhook_id} not found")
        secret = await _db_webhooks.get_secret(webhook_id)
        # Build test payload
        import hashlib as _hashlib_mod
        import hmac as _hmac_mod

        payload = json.dumps(
            {
                "event": "webhook.test",
                "webhook_id": webhook_id,
                "triggered_by": actor.name,
            }
        )
        sig = _hmac_mod.new(
            (secret or "").encode(),
            payload.encode(),
            _hashlib_mod.sha256,
        ).hexdigest()
        # Attempt delivery
        import httpx

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    info.url,
                    content=payload,
                    headers={
                        "Content-Type": "application/json",
                        "X-CvcPkg-Signature": f"sha256={sig}",
                        "X-CvcPkg-Event": "webhook.test",
                    },
                )
            await _db_webhooks.record_delivery(webhook_id)
            return {
                "ok": True,
                "status_code": resp.status_code,
                "webhook_id": webhook_id,
            }
        except Exception as exc:
            await _db_webhooks.record_failure(webhook_id)
            raise HTTPException(502, f"delivery failed: {exc}") from exc

    # ── Retention & Quota endpoints ─────────────────────────

    @app.post(
        "/v1/admin/gc/logs",
        tags=["admin"],
    )
    async def admin_gc_logs(
        older_than_days: int = Query(30, ge=1),
        status: str | None = Query(None),
        delete_logs: bool = Query(True),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Garbage-collect old build logs (admin only).

        Deletes logs from finished jobs older than *older_than_days*.
        Optionally filter by job status (e.g. ``failed``, ``cancelled``).
        """
        _require_db_build_jobs()
        state = _get_state()
        purged = await _db_build_jobs.purge_old_logs(
            older_than_days=older_than_days,
            logs_dir=state.logs_dir(),
            status_filter=status,
            delete_logs=delete_logs,
        )
        return {"ok": True, "purged": purged}

    @app.post(
        "/v1/admin/gc/yanked",
        tags=["admin"],
    )
    async def admin_gc_yanked(
        older_than_days: int = Query(
            _YANK_RETENTION_DAYS,
            ge=1,
            description="Purge bundles yanked more than this many days ago.",
        ),
        dry_run: bool = Query(
            True,
            description="Report what would be purged without deleting anything.",
        ),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Run the yank-retention purge on demand (admin only).

        The same operation as the background GC, exposed so an operator can
        preview it (``dry_run=true``, the default -- artifact deletion should
        never be the accidental default) and so it is synchronously testable.
        Rows with ``yanked_at IS NULL`` and tagged releases are exempt, exactly
        as the loop.
        """
        if not _use_db or _db_packages is None:
            raise HTTPException(501, "yank retention GC requires the database backend")
        state = _get_state()
        purged = await _db_packages.purge_yanked(
            older_than_days=older_than_days,
            storage_uri=state.storage_uri,
            dry_run=dry_run,
        )
        if not dry_run and purged:
            await _release_org_storage(purged)
            async with _audit_txn(
                AuditAction.nuke, actor.name, f"gc/yanked older_than={older_than_days}d"
            ) as ac:
                ac.detail = f"purged={len(purged)}"
            await emit_package_events("package.nuked", purged, actor=actor.name, reason="retention")
        return {
            "ok": True,
            "dry_run": dry_run,
            "count": len(purged),
            "purged": [{k: v for k, v in p.items() if k != "yanked_at"} for p in purged],
        }

    @app.post(
        "/v1/admin/gc/orphans",
        tags=["admin"],
    )
    async def admin_gc_orphans(
        dry_run: bool = Query(
            True,
            description="Report the orphan archives without deleting anything.",
        ),
        min_age_seconds: int = Query(
            3600,
            ge=0,
            description="Skip local archives modified more recently than this.",
        ),
        staging_min_age_seconds: int = Query(
            86400,
            ge=0,
            description="Skip upload temp files modified more recently than this.",
        ),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Find archive files no package row references; delete them on request.

        Admin only, dry-run by default.  Each orphan has a ``kind``:

        * ``archive`` -- a ``*.tar.zst`` in the archive store that no package
          row references, in any yank state.  ``tombstoned`` is true when a
          tombstone names it (its bundle was removed but the archive delete
          failed; downloads already answer 410), false when nothing in the
          catalog accounts for it (what DELETE left behind before it deleted
          archives; such a file is still downloadable until deleted).
          Deleting one writes no tombstone, since there is no row to copy
          one from.
        * ``staging`` -- an upload temp file (``tmp*.upload``, ``.chunk`` ...)
          left in the local archives directory by a request or server that
          died mid-upload.  Files of a live chunked-upload session are kept.

        Archives younger than *min_age_seconds* are skipped (populate moves an
        archive into place before inserting its row), and so are temp files
        younger than *staging_min_age_seconds* (a chunked upload may run for
        up to ``CVCPKG_UPLOAD_SESSION_TTL``, possibly in another worker).  A
        mirror's archive directory also caches proxied downloads that have no
        row, so a mirror only lists.
        """
        import time as _time

        if not _use_db or _db_packages is None:
            raise HTTPException(501, "the orphan sweep requires the database backend")
        if not dry_run and MIRROR_MODE:
            raise HTTPException(
                409, "a mirror caches proxied archives without rows; orphans are listed only"
            )
        state = _get_state()
        try:
            files = archive_store.list_archives(state.storage_uri)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(501, f"cannot list the archive store: {exc}") from exc
        staging = archive_store.list_staging(state.archives_dir())
        live_uploads = {s.temp_path.name for s in _upload_sessions.values()}
        # Rows are read after the listing: a publish commits its row before it
        # stores the archive, so every file listed above already has its row.
        states = await _db_packages.archive_filename_states([f for f, _, _ in files])
        now = _time.time()
        orphans: list[dict] = []
        skipped_recent = 0
        for fname, size, mtime in files:
            if states.get(fname) == "row":
                continue
            if mtime is not None and now - mtime < min_age_seconds:
                skipped_recent += 1
                continue
            orphans.append(
                {
                    "filename": fname,
                    "kind": "archive",
                    "size_bytes": size,
                    "tombstoned": states.get(fname) == "tombstone",
                    "deleted": False,
                }
            )
        for fname, size, mtime in staging:
            if fname in live_uploads or now - mtime < staging_min_age_seconds:
                skipped_recent += 1
                continue
            orphans.append(
                {
                    "filename": fname,
                    "kind": "staging",
                    "size_bytes": size,
                    "tombstoned": False,
                    "deleted": False,
                }
            )
        if not dry_run and orphans:
            async with _audit_txn(AuditAction.delete, actor.name, "gc/orphans") as ac:
                # Re-check each file just before deleting it, in case a row
                # appeared since the scan.
                recheck = await _db_packages.archive_filename_states(
                    [o["filename"] for o in orphans]
                )
                for o in orphans:
                    if o["kind"] == "staging":
                        o["deleted"] = _unlink_staging(state.archives_dir() / o["filename"])
                    elif recheck.get(o["filename"]) != "row":
                        o["deleted"] = archive_store.delete(state.storage_uri, o["filename"])
                gone = [o for o in orphans if o["deleted"]]
                ac.detail = (
                    f"orphans_deleted={len(gone)} "
                    f"bytes={sum(max(o['size_bytes'], 0) for o in gone)}"
                )
        return {
            "ok": True,
            "dry_run": dry_run,
            "count": len(orphans),
            "size_bytes": sum(max(o["size_bytes"], 0) for o in orphans),
            "skipped_recent": skipped_recent,
            "orphans": orphans,
        }

    def _unlink_staging(path: Path) -> bool:
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        except OSError:
            logger.exception("orphan sweep: failed to delete %s", path)
            return False
        return True

    @app.post(
        "/v1/admin/purge/builds",
        tags=["admin"],
    )
    async def admin_purge_builds(
        older_than_days: int = Query(30, ge=1),
        status: str | None = Query(None),
        delete_logs: bool = Query(True),
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Purge old finished build jobs and their logs (admin only).

        Deletes entire job rows (not just logs) from finished jobs
        older than *older_than_days*.
        """
        _require_db_build_jobs()
        state = _get_state()
        purged = await _db_build_jobs.purge_old_jobs(
            older_than_days=older_than_days,
            logs_dir=state.logs_dir(),
            status_filter=status,
            delete_logs=delete_logs,
        )
        return {"ok": True, "purged": purged}

    @app.get(
        "/v1/admin/quota/logs/{org_slug}",
        tags=["admin"],
    )
    async def admin_org_log_usage(
        org_slug: str,
        actor: TokenRecord = Depends(require_role(TokenRole.admin)),
    ):
        """Get total log storage usage for an organization (admin only)."""
        _require_db_build_jobs()
        usage = await _db_build_jobs.get_org_log_usage(org_slug)
        return {"org_slug": org_slug, "log_bytes": usage}

    # ── Mirror-mode download proxy ──────────────────────────

    @app.get("/v1/mirror/download/{filename}", tags=["mirrors"])
    async def mirror_download_proxy(
        filename: str,
        _auth: TokenRecord | None = Depends(optional_reader_auth),
    ):
        """Proxy a package download from the upstream server.

        Only available when the server is running in mirror mode.
        Downloads the archive from the upstream on demand and caches
        it locally for subsequent requests.
        """
        if not MIRROR_MODE:
            raise HTTPException(404, "this endpoint is only available in mirror mode")

        state = _get_state()
        archives = state.archives_dir()
        local = archives / filename
        if local.is_file():
            return FileResponse(local, media_type="application/octet-stream")

        # Fetch from upstream
        import httpx

        upstream = MIRROR_UPSTREAM.rstrip("/")
        headers: dict[str, str] = {}
        if MIRROR_TOKEN:
            headers["Authorization"] = f"Bearer {MIRROR_TOKEN}"

        try:
            async with httpx.AsyncClient(
                timeout=300, headers=headers, follow_redirects=True
            ) as client:
                resp = await client.get(f"{upstream}/v1/download/{filename}")
                resp.raise_for_status()
                archives.mkdir(parents=True, exist_ok=True)
                tmp = local.with_suffix(".downloading")
                tmp.write_bytes(resp.content)
                tmp.replace(local)  # overwrite-safe on Windows
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                exc.response.status_code,
                f"upstream returned {exc.response.status_code}",
            ) from exc
        except Exception as exc:
            raise HTTPException(502, f"failed to fetch from upstream: {exc}") from exc

        return FileResponse(local, media_type="application/octet-stream")

    return app
