# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Database-backed stores for cvcpkg-server.

These classes implement the same interfaces as the YAML-file-based
TokenStore and AuditLog but persist to PostgreSQL via SQLAlchemy.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import secrets
from collections import Counter
from collections.abc import Collection
from pathlib import Path
from typing import NamedTuple

from cvcpkg.optional import require_sqlalchemy

# See cvcpkg.server.db: this module is also reachable before db.py is imported.
require_sqlalchemy()

from sqlalchemy import String, and_, case, distinct, literal_column, or_, select, update
from sqlalchemy import func as sa_func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from cvcpkg.semver import version_sort_key
from cvcpkg.server import principals as _principals_mod
from cvcpkg.server.catalog_cache import changes_catalog
from cvcpkg.server.db import (
    AuditRow,
    BuilderRow,
    BuildJobDepRow,
    BuildJobRow,
    DownloadEventRow,
    MirrorRow,
    OrganizationRow,
    OrgMemberRow,
    PackageEventRow,
    PackageRow,
    PackageTombstoneRow,
    PrincipalRow,
    RecipeRow,
    ServerSettingRow,
    TagRow,
    TelemetryEventRow,
    TokenRequestRow,
    TokenRow,
    WebhookRow,
    audit_advisory_lock,
    audit_append_lock,
    get_session,
    in_atomic_session,
)
from cvcpkg.server.models import (
    AuditAction,
    AuditEntry,
    BuilderInfo,
    BuilderStatus,
    BuilderSystemStats,
    BuildJobAlreadyClaimedError,
    BuildJobInfo,
    BuildJobNotActiveError,
    BuildJobNotHeldError,
    BuildJobStatus,
    MirrorInfo,
    OrgInfo,
    OrgMember,
    OrgRole,
    PackageEvent,
    PackageInfo,
    RecipeInfo,
    TagInfo,
    TokenRecord,
    TokenRequestRecord,
    TokenRequestStatus,
    TokenRole,
    UserProfileResponse,
    WebhookInfo,
)
from cvcpkg.server.search_rank import (
    RANK_EXACT,
    RANK_NAME,
    RANK_OTHER,
    RANK_PREFIX,
    RANK_TAG,
    normalize_query,
    summarize_group,
)
from cvcpkg.server.search_sort import SearchSort, sort_by_version

# ── HMAC key management ────────────────────────────────────────

_HMAC_KEY_FILE = "hmac_key"


def _ensure_hmac_key(state_dir: Path) -> bytes:
    """Return the HMAC key, creating it if it doesn't exist."""
    key_path = state_dir / _HMAC_KEY_FILE
    if key_path.is_file():
        return key_path.read_bytes()
    state_dir.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    key_path.write_bytes(key)
    key_path.chmod(0o600)
    return key


def _hash_token(raw_token: str, hmac_key: bytes) -> str:
    return hmac.new(hmac_key, raw_token.encode(), hashlib.sha256).hexdigest()


def _ensure_aware(dt: datetime.datetime | None) -> datetime.datetime | None:
    """Treat naive datetimes from the driver (e.g. SQLite) as UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt


# ── DB Token Store ──────────────────────────────────────────────


class DbTokenStore:
    """Token management backed by the ``tokens`` table."""

    def __init__(self, state_dir: Path) -> None:
        self._hmac_key = _ensure_hmac_key(state_dir)

    async def create(
        self,
        name: str,
        role: TokenRole = TokenRole.publisher,
        expires_in_days: int | None = None,
        email: str = "",
        description: str = "",
        metadata: str = "",
        *,
        principal_id: int | None = None,
    ) -> str:
        async with get_session() as session:
            # A principal's name IS its authority: org membership is keyed on a
            # bare name with no liveness check.  Without this guard, and with
            # CVCPKG_REGISTRATION_MODE defaulting to "open", anyone could
            # POST /v1/register a token named after an existing SSO principal
            # and inherit its memberships, ownership rows and audit trail.
            # principal_id is set only by the self-service account page, which
            # is minting *for* that principal and so is exempt.
            if principal_id is None:
                claimed = await session.execute(
                    select(PrincipalRow.name).where(PrincipalRow.name == name)
                )
                if claimed.scalars().first() is not None:
                    raise ValueError(
                        f"'{name}' is a reserved identity name (an SSO principal); "
                        f"choose another name"
                    )

            existing = await session.execute(
                select(TokenRow).where(
                    TokenRow.name == name,
                    TokenRow.revoked == False,  # noqa: E712
                )
            )
            if existing.scalars().first() is not None:
                raise ValueError(f"active token named '{name}' already exists")

            raw = f"cvctok_{secrets.token_urlsafe(32)}"
            token_hash = _hash_token(raw, self._hmac_key)

            expires_at = None
            if expires_in_days is not None:
                expires_at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
                    days=expires_in_days
                )

            row = TokenRow(
                name=name,
                role=role.value,
                token_hash=token_hash,
                email=email,
                description=description,
                user_metadata=metadata,
                expires_at=expires_at,
                principal_id=principal_id,
            )
            session.add(row)
            try:
                # Flush inside the guard so a unique-constraint violation surfaces
                # here as a clean ValueError (→ 409) instead of escaping the store
                # as an IntegrityError (→ 500) at commit time.  This closes the
                # gap between the active-name check above and the INSERT (a
                # concurrent create), and — on backends without a partial index
                # (MySQL) — the collision with a revoked same-name row.
                await session.flush()
            except IntegrityError as exc:
                raise ValueError(f"token name '{name}' already exists") from exc
        return raw

    async def verify(self, raw_token: str) -> TokenRecord | None:
        token_hash = _hash_token(raw_token, self._hmac_key)
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            result = await session.execute(
                select(TokenRow).where(TokenRow.token_hash == token_hash)
            )
            row = result.scalars().first()
            via_previous = False
            if row is None:
                # Rotation grace window: the pre-rotation secret keeps
                # verifying until previous_hash_expires_at.
                result = await session.execute(
                    select(TokenRow).where(TokenRow.previous_token_hash == token_hash)
                )
                row = result.scalars().first()
                if row is None:
                    return None
                window_end = _ensure_aware(row.previous_hash_expires_at)
                if window_end is None or now >= window_end:
                    return None
                via_previous = True
            if row.revoked:
                return None
            expires_at = _ensure_aware(row.expires_at)
            if expires_at is not None and expires_at < now:
                return None
            # A token minted through the self-service account page belongs to a
            # principal, and presents to the rest of the server AS that
            # principal.  That single substitution is what lets an SSO identity
            # work everywhere without touching the ~11 org-membership
            # predicates or the ~105 actor.name sites: a token row named
            # "joe.laptop" verifies as TokenRecord.name == "joe".
            eff_role = TokenRole(row.role)
            cred_kind = "token"
            eff_name = row.name
            if row.principal_id is not None:
                principal = (
                    (
                        await session.execute(
                            select(PrincipalRow).where(PrincipalRow.id == row.principal_id)
                        )
                    )
                    .scalars()
                    .first()
                )
                # Offboarding: disabling the principal invalidates every token
                # it ever minted, in one flip — something a bare cvctok_ has
                # never had.
                if principal is None or principal.disabled:
                    return None
                eff_name = principal.name
                cred_kind = "delegated"
                # Demotion clamp: the token cannot outrank what the principal
                # is entitled to *now*, so losing a group in the IdP takes
                # effect on the next request rather than at token expiry.
                eff_role = _principals_mod.min_role(eff_role, TokenRole(principal.last_role))
            return TokenRecord(
                name=eff_name,
                role=eff_role,
                token_hash=row.token_hash,
                email=row.email,
                description=row.description,
                metadata=row.user_metadata,
                created_at=row.created_at,
                expires_at=expires_at,
                revoked=row.revoked,
                previous_token_hash=row.previous_token_hash or "",
                previous_hash_expires_at=_ensure_aware(row.previous_hash_expires_at),
                via_previous_hash=via_previous,
                credential_kind=cred_kind,
                credential_name=row.name,
                principal_id=row.principal_id,
            )

    async def rotate(self, name: str, grace_minutes: int = 0) -> str | None:
        """Swap in a new secret for an active token, returning the raw value.

        The row (name, role, expiry, org memberships keyed by name) is
        untouched; only the secret changes.  With ``grace_minutes > 0`` the
        old secret keeps verifying until the window closes.  Returns None
        if no active token has this name.
        """
        raw = f"cvctok_{secrets.token_urlsafe(32)}"
        new_hash = _hash_token(raw, self._hmac_key)
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            result = await session.execute(
                select(TokenRow).where(
                    TokenRow.name == name,
                    TokenRow.revoked == False,  # noqa: E712
                )
            )
            row = result.scalars().first()
            if row is None:
                return None
            expires_at = _ensure_aware(row.expires_at)
            if expires_at is not None and expires_at < now:
                # An expired token cannot verify, so a "rotated" secret
                # would be dead on arrival — treat like not found.
                return None
            if grace_minutes > 0:
                window_end = now + datetime.timedelta(minutes=grace_minutes)
                if expires_at is not None and expires_at < window_end:
                    # The old secret can never outlive the token itself.
                    window_end = expires_at
                row.previous_token_hash = row.token_hash
                row.previous_hash_expires_at = window_end
            else:
                row.previous_token_hash = None
                row.previous_hash_expires_at = None
            row.token_hash = new_hash
        return raw

    async def revoke(self, name: str) -> bool:
        async with get_session() as session:
            result = await session.execute(
                update(TokenRow)
                .where(TokenRow.name == name, TokenRow.revoked == False)  # noqa: E712
                .values(revoked=True)
            )
            return result.rowcount > 0

    async def update_email(self, name: str, email: str) -> bool:
        async with get_session() as session:
            result = await session.execute(
                update(TokenRow)
                .where(TokenRow.name == name, TokenRow.revoked == False)  # noqa: E712
                .values(email=email)
            )
            return result.rowcount > 0

    async def update_profile(
        self,
        name: str,
        description: str | None = None,
        metadata: str | None = None,
    ) -> bool:
        """Update profile fields for a token by name."""
        values: dict = {}
        if description is not None:
            values["description"] = description
        if metadata is not None:
            values["user_metadata"] = metadata
        if not values:
            return True  # nothing to update
        async with get_session() as session:
            result = await session.execute(
                update(TokenRow)
                .where(TokenRow.name == name, TokenRow.revoked == False)  # noqa: E712
                .values(**values)
            )
            return result.rowcount > 0

    async def get_public_profile(self, name: str) -> UserProfileResponse | None:
        """Look up a user by name, returning public profile info."""
        async with get_session() as session:
            result = await session.execute(
                select(TokenRow).where(
                    TokenRow.name == name,
                    TokenRow.revoked == False,  # noqa: E712
                )
            )
            row = result.scalars().first()
            if row is None:
                return None
            # Count packages published by this user
            pkg_count_result = await session.execute(
                select(sa_func.count(PackageRow.id)).where(PackageRow.published_by == name)
            )
            pkg_count = pkg_count_result.scalar() or 0
            return UserProfileResponse(
                name=row.name,
                role=row.role,
                email=row.email,
                description=row.description,
                metadata=row.user_metadata,
                packages_published=pkg_count,
                created_at=row.created_at,
            )

    async def get_profile_by_email(self, email: str) -> UserProfileResponse | None:
        """Look up a user by email, returning public profile info."""
        async with get_session() as session:
            result = await session.execute(
                select(TokenRow).where(
                    TokenRow.email == email,
                    TokenRow.revoked == False,  # noqa: E712
                )
            )
            row = result.scalars().first()
            if row is None:
                return None
            # Count packages published by this user
            pkg_count_result = await session.execute(
                select(sa_func.count(PackageRow.id)).where(PackageRow.published_by == row.name)
            )
            pkg_count = pkg_count_result.scalar() or 0
            return UserProfileResponse(
                name=row.name,
                role=row.role,
                email=row.email,
                description=row.description,
                metadata=row.user_metadata,
                packages_published=pkg_count,
                created_at=row.created_at,
            )

    async def search_users(
        self,
        *,
        name: str = "",
        email: str = "",
        role: str = "",
        org: str = "",
        has_published: bool | None = None,
        sort_by: str = "name",
        sort_order: str = "asc",
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[UserProfileResponse], int]:
        """Search active users with optional filters and pagination.

        Supports sorting by ``name``, ``email``, or ``packages_published``.
        """
        async with get_session() as session:
            # Subquery: count packages per publisher
            pkg_count_sq = (
                select(
                    PackageRow.published_by,
                    sa_func.count(PackageRow.id).label("pkg_count"),
                )
                .group_by(PackageRow.published_by)
                .subquery()
            )

            q = (
                select(
                    TokenRow,
                    sa_func.coalesce(pkg_count_sq.c.pkg_count, 0).label("pkg_count"),
                )
                .outerjoin(pkg_count_sq, TokenRow.name == pkg_count_sq.c.published_by)
                .where(TokenRow.revoked == False)  # noqa: E712
            )
            count_q = (
                select(sa_func.count(TokenRow.id))
                .outerjoin(pkg_count_sq, TokenRow.name == pkg_count_sq.c.published_by)
                .where(TokenRow.revoked == False)  # noqa: E712
            )

            if name:
                q = q.where(TokenRow.name.ilike(f"%{name}%"))
                count_q = count_q.where(TokenRow.name.ilike(f"%{name}%"))
            if email:
                q = q.where(TokenRow.email.ilike(f"%{email}%"))
                count_q = count_q.where(TokenRow.email.ilike(f"%{email}%"))
            if role:
                q = q.where(TokenRow.role == role)
                count_q = count_q.where(TokenRow.role == role)
            if org:
                org_member_names = (
                    select(OrgMemberRow.token_name)
                    .join(OrganizationRow, OrgMemberRow.org_id == OrganizationRow.id)
                    .where(OrganizationRow.slug == org)
                )
                q = q.where(TokenRow.name.in_(org_member_names))
                count_q = count_q.where(TokenRow.name.in_(org_member_names))
            if has_published is True:
                q = q.where(sa_func.coalesce(pkg_count_sq.c.pkg_count, 0) > 0)
                count_q = count_q.where(sa_func.coalesce(pkg_count_sq.c.pkg_count, 0) > 0)
            elif has_published is False:
                q = q.where(sa_func.coalesce(pkg_count_sq.c.pkg_count, 0) == 0)
                count_q = count_q.where(sa_func.coalesce(pkg_count_sq.c.pkg_count, 0) == 0)

            # Sorting
            if sort_by == "packages_published":
                order_col = sa_func.coalesce(pkg_count_sq.c.pkg_count, 0)
            elif sort_by == "email":
                order_col = TokenRow.email
            else:
                order_col = TokenRow.name

            if sort_order == "desc":
                q = q.order_by(order_col.desc())
            else:
                q = q.order_by(order_col.asc())

            total_result = await session.execute(count_q)
            total = total_result.scalar() or 0

            q = q.offset(offset).limit(limit)
            result = await session.execute(q)

            users = []
            for row_tuple in result.all():
                token_row = row_tuple[0]
                pkg_count = row_tuple[1]
                users.append(
                    UserProfileResponse(
                        name=token_row.name,
                        role=token_row.role,
                        email=token_row.email,
                        description=token_row.description,
                        metadata=token_row.user_metadata,
                        packages_published=pkg_count,
                        created_at=token_row.created_at,
                    )
                )
            return users, total

    async def count_packages_by_user(self, name: str) -> int:
        """Count the number of packages published by a user."""
        async with get_session() as session:
            result = await session.execute(
                select(sa_func.count(PackageRow.id)).where(PackageRow.published_by == name)
            )
            return result.scalar() or 0

    async def active_bare_by_name(self, name: str) -> bool:
        """True if *name* is a live (non-revoked, unexpired) *machine* token.

        "Bare" means ``principal_id IS NULL``.  A delegated token's row name
        (``joe.laptop``) is deliberately excluded: such a token presents to
        authorization as its principal (``joe``), so a membership keyed on
        ``joe.laptop`` would match nothing.  A person is added to an org by
        their principal name; only a machine token is added by its own name.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = (
                (
                    await session.execute(
                        select(TokenRow).where(
                            TokenRow.name == name,
                            TokenRow.revoked == False,  # noqa: E712
                            TokenRow.principal_id.is_(None),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if row is None:
                return False
            exp = _ensure_aware(row.expires_at)
            return exp is None or exp >= now

    async def active_bare_names(self) -> set[str]:
        """Names of all live machine tokens (``principal_id IS NULL``).

        Used to classify org members for display: a member name is a *person*
        (an SSO principal), a *token* (here), or an *orphan* (neither).
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            rows = (
                await session.execute(
                    select(TokenRow.name, TokenRow.expires_at).where(
                        TokenRow.revoked == False,  # noqa: E712
                        TokenRow.principal_id.is_(None),
                    )
                )
            ).all()
            out: set[str] = set()
            for name, exp in rows:
                e = _ensure_aware(exp)
                if e is None or e >= now:
                    out.add(str(name))
            return out

    async def tokens_for_principal(self, principal_id: int) -> list[TokenRecord]:
        """Live tokens belonging to one principal, filtered in SQL.

        The account page and the admin principals page both need this; doing it
        by scanning list_tokens() in Python made the latter O(principals x
        tokens).
        """
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(TokenRow)
                        .where(
                            TokenRow.principal_id == principal_id,
                            TokenRow.revoked == False,  # noqa: E712
                        )
                        .order_by(TokenRow.created_at)
                    )
                )
                .scalars()
                .all()
            )
            return [
                TokenRecord(
                    name=r.name,
                    role=TokenRole(r.role),
                    token_hash=r.token_hash,
                    email=r.email,
                    description=r.description,
                    metadata=r.user_metadata,
                    created_at=r.created_at,
                    expires_at=_ensure_aware(r.expires_at),
                    revoked=r.revoked,
                    principal_id=r.principal_id,
                    previous_token_hash=r.previous_token_hash or "",
                    previous_hash_expires_at=_ensure_aware(r.previous_hash_expires_at),
                )
                for r in rows
            ]

    async def list_tokens(self) -> list[TokenRecord]:
        async with get_session() as session:
            result = await session.execute(select(TokenRow).order_by(TokenRow.created_at))
            return [
                TokenRecord(
                    name=row.name,
                    role=TokenRole(row.role),
                    token_hash=row.token_hash,
                    email=row.email,
                    description=row.description,
                    metadata=row.user_metadata,
                    created_at=row.created_at,
                    expires_at=row.expires_at,
                    revoked=row.revoked,
                    # Carried so callers can tell WHOSE token this is.  Omitting
                    # principal_id left it defaulting to None on every record,
                    # which silently emptied every "my tokens" filter built on
                    # it — including the guard that decides whether a handle may
                    # still be renamed.
                    principal_id=row.principal_id,
                    previous_token_hash=row.previous_token_hash or "",
                    previous_hash_expires_at=_ensure_aware(row.previous_hash_expires_at),
                )
                for row in result.scalars().all()
            ]


# ── DB Token Request Store ──────────────────────────────────────


class DbTokenRequestStore:
    """Manage pending token registration requests."""

    async def create(self, name: str, email: str, role: TokenRole) -> TokenRequestRecord:
        async with get_session() as session:
            row = TokenRequestRow(
                name=name,
                email=email,
                role=role.value,
            )
            session.add(row)
            await session.flush()
            record = TokenRequestRecord(
                id=row.id,
                name=row.name,
                email=row.email,
                role=TokenRole(row.role),
                status=TokenRequestStatus(row.status),
                created_at=row.created_at,
            )
        return record

    async def list_requests(
        self, status: TokenRequestStatus | None = None
    ) -> list[TokenRequestRecord]:
        async with get_session() as session:
            stmt = select(TokenRequestRow).order_by(TokenRequestRow.created_at.desc())
            if status is not None:
                stmt = stmt.where(TokenRequestRow.status == status.value)
            result = await session.execute(stmt)
            return [
                TokenRequestRecord(
                    id=row.id,
                    name=row.name,
                    email=row.email,
                    role=TokenRole(row.role),
                    status=TokenRequestStatus(row.status),
                    reviewed_by=row.reviewed_by,
                    created_at=row.created_at,
                    resolved_at=row.resolved_at,
                )
                for row in result.scalars().all()
            ]

    async def get(self, request_id: int) -> TokenRequestRecord | None:
        async with get_session() as session:
            result = await session.execute(
                select(TokenRequestRow).where(TokenRequestRow.id == request_id)
            )
            row = result.scalars().first()
            if row is None:
                return None
            return TokenRequestRecord(
                id=row.id,
                name=row.name,
                email=row.email,
                role=TokenRole(row.role),
                status=TokenRequestStatus(row.status),
                reviewed_by=row.reviewed_by,
                created_at=row.created_at,
                resolved_at=row.resolved_at,
            )

    async def resolve(self, request_id: int, status: TokenRequestStatus, reviewed_by: str) -> bool:
        async with get_session() as session:
            result = await session.execute(
                update(TokenRequestRow)
                .where(
                    TokenRequestRow.id == request_id,
                    TokenRequestRow.status == TokenRequestStatus.pending.value,
                )
                .values(
                    status=status.value,
                    reviewed_by=reviewed_by,
                    resolved_at=datetime.datetime.now(datetime.timezone.utc),
                )
            )
            return result.rowcount > 0


# ── DB Audit Log ────────────────────────────────────────────────


class DbAuditLog:
    """Audit log backed by the ``audit_log`` table."""

    @staticmethod
    def _coerce_action(value: str) -> AuditAction:
        """Deserialize a stored action string tolerantly.

        A row with an action string not in the :class:`AuditAction` enum
        (e.g. a hand-inserted operator entry from before the value was
        added) must never crash reads — ``record()`` reads the newest row
        on every write to chain the hash, so one bad row would otherwise
        503 every publish/push. Unknown values fall back to
        ``admin_settings_update`` for in-memory use; the stored row is
        left untouched.
        """
        try:
            return AuditAction(value)
        except ValueError:
            return AuditAction.admin_settings_update

    @staticmethod
    def _entry_hash(entry: AuditEntry) -> str:
        payload = json.dumps(
            {
                "id": entry.id,
                "timestamp": entry.timestamp.isoformat(),
                "action": entry.action.value,
                "actor": entry.actor,
                "target": entry.target,
                "detail": entry.detail,
                "prev_sha256": entry.prev_sha256,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    async def _append(
        self,
        session,
        action: AuditAction,
        actor: str,
        target: str,
        detail: str,
    ) -> AuditEntry:
        """Read the last row, chain-hash it, and insert the new entry.

        Must run inside a serialized critical section (append lock held,
        advisory lock taken) so the read-last → insert cannot interleave
        with another appender and fork the chain.
        """
        await audit_advisory_lock(session)
        result = await session.execute(select(AuditRow).order_by(AuditRow.id.desc()).limit(1))
        last = result.scalars().first()
        prev_hash = ""
        if last is not None:
            prev_entry = AuditEntry(
                id=last.id,
                timestamp=last.timestamp,
                action=self._coerce_action(last.action),
                actor=last.actor,
                target=last.target,
                detail=last.detail,
                prev_sha256=last.prev_sha256,
            )
            prev_hash = self._entry_hash(prev_entry)

        row = AuditRow(
            action=action.value,
            actor=actor,
            target=target,
            detail=detail,
            prev_sha256=prev_hash,
        )
        session.add(row)
        await session.flush()

        return AuditEntry(
            id=row.id,
            timestamp=row.timestamp,
            action=action,
            actor=actor,
            target=target,
            detail=detail,
            prev_sha256=prev_hash,
        )

    async def record(
        self,
        action: AuditAction,
        actor: str,
        target: str,
        detail: str = "",
    ) -> AuditEntry:
        """Append an entry to the tamper-evident chain.

        When an ambient unit-of-work session is active (see
        ``atomic_session``), the row is written into the caller's
        transaction so the mutation and its audit entry commit atomically;
        the caller is responsible for holding the append lock across its
        commit (see ``_audit_txn`` in app.py).  Otherwise a standalone
        transaction is opened with the append lock held end-to-end so a
        concurrent append cannot fork the hash chain.
        """
        if in_atomic_session():
            # Ambient transaction: the caller (_audit_txn) already holds
            # the append lock across its commit.  Do not re-acquire it
            # (asyncio.Lock is not reentrant) — just append.
            async with get_session() as session:
                return await self._append(session, action, actor, target, detail)

        async with audit_append_lock():
            async with get_session() as session:
                return await self._append(session, action, actor, target, detail)

    async def entries(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        action: AuditAction | None = None,
        target: str = "",
    ) -> tuple[list[AuditEntry], int]:
        async with get_session() as session:
            q = select(AuditRow)
            count_q = select(sa_func.count(AuditRow.id))
            if action is not None:
                q = q.where(AuditRow.action == action.value)
                count_q = count_q.where(AuditRow.action == action.value)
            if target:
                q = q.where(AuditRow.target == target)
                count_q = count_q.where(AuditRow.target == target)

            total_result = await session.execute(count_q)
            total = total_result.scalar() or 0

            q = q.order_by(AuditRow.id).offset(offset).limit(limit)
            result = await session.execute(q)
            entries = [
                AuditEntry(
                    id=row.id,
                    timestamp=row.timestamp,
                    action=self._coerce_action(row.action),
                    actor=row.actor,
                    target=row.target,
                    detail=row.detail,
                    prev_sha256=row.prev_sha256,
                )
                for row in result.scalars().all()
            ]
            return entries, total

    async def verify_chain(self) -> tuple[bool, str]:
        async with get_session() as session:
            result = await session.execute(select(AuditRow).order_by(AuditRow.id))
            rows = result.scalars().all()

        if not rows:
            return True, "empty log"

        entries = [
            AuditEntry(
                id=r.id,
                timestamp=r.timestamp,
                action=self._coerce_action(r.action),
                actor=r.actor,
                target=r.target,
                detail=r.detail,
                prev_sha256=r.prev_sha256,
            )
            for r in rows
        ]

        if entries[0].prev_sha256:
            return False, "first entry has non-empty prev_sha256"

        for i in range(1, len(entries)):
            expected = self._entry_hash(entries[i - 1])
            if entries[i].prev_sha256 != expected:
                return (
                    False,
                    f"chain broken at entry {entries[i].id}: "
                    f"expected {expected}, got {entries[i].prev_sha256}",
                )
        return True, f"chain intact ({len(entries)} entries)"


# ── DB Package Index ────────────────────────────────────────────

# Why a nuked bundle went away.  Kept in sync with the CLI/API and the
# package_tombstones.reason column.
NUKE_REASON_MANUAL = "manual"  # an admin's `cvcpkg nuke`
NUKE_REASON_RETENTION = "retention"  # fell off the yank-retention schedule
# Followed an upstream nuke on a mirror/edge.  The bundle stops being served
# here immediately (yanked + tombstoned, so downloads answer 410 exactly as
# upstream does), while the archive bytes are left for the ordinary
# yank-retention GC to reclaim.  Deleting them the moment an upstream API call
# is observed would let one upstream mistake -- or one compromised upstream --
# destroy data across every mirror at once, and an air-gapped edge may hold the
# last copy in existence.
NUKE_REASON_UPSTREAM = "upstream"
# An admin's DELETE /v1/packages/{name}/{version}, DELETE
# /v1/packages/by-link/{platform}/{link}, or the /admin UI's delete button.
NUKE_REASON_DELETED = "deleted"
# Evicted by the cache GC (POST /v1/cache/gc, DELETE /v1/cache).
NUKE_REASON_GC = "gc"

# Rows per DELETE ... WHERE id IN (...), well under SQLite's bound-variable cap.
_DELETE_CHUNK = 500


def _tombstone_dict(r) -> dict:
    return {
        "name": r.name,
        "version": r.version,
        "platform": r.platform,
        "arch": r.arch,
        "build_type": r.build_type,
        "link": r.link,
        "org_slug": r.org_slug,
        "filename": r.filename,
        "reason": r.reason,
        "nuked_by": r.nuked_by,
        "nuked_at": r.nuked_at,
        "size_bytes": r.size_bytes,
        "sha256": r.sha256,
        "published_at": r.published_at,
        "yanked_at": r.yanked_at,
    }


def _record_tombstones(
    session,
    rows,
    *,
    reason: str,
    nuked_by: str,
) -> None:
    """Insert a tombstone for each PackageRow about to be nuked.

    Called inside the nuke/purge transaction so the tombstone and the row
    delete commit together -- a nuked bundle is never gone without a record of
    why.  Forensic fields (sha256, sizes, timestamps) are copied off the row
    before it disappears.
    """
    session.add_all(
        PackageTombstoneRow(
            name=r.name,
            version=r.version,
            platform=r.platform,
            arch=r.arch,
            build_type=r.build_type,
            link=r.link,
            org_slug=r.org_slug,
            filename=(r.archive_url or "").rsplit("/", 1)[-1],
            reason=reason,
            nuked_by=nuked_by,
            size_bytes=r.size_bytes,
            sha256=r.sha256,
            published_at=r.published_at,
            yanked_at=r.yanked_at,
        )
        for r in rows
    )


def _archive_filename(r) -> str:
    return (r.archive_url or "").rsplit("/", 1)[-1]


def _archive_name_is(filename: str):
    """The row(s) whose stored archive file is *filename*: an indexed equality on
    ``archive_name`` (migration 034), not ``archive_url LIKE '%/<filename>'``,
    which no index could serve, so it scanned the whole table."""
    return PackageRow.archive_name == filename


def _removed_dict(r) -> dict:
    """What the delete and GC paths report for each bundle they remove.

    ``name``/``version``/``size_bytes``/``org_slug`` feed the org storage
    counters; ``archive_deleted`` says whether the bytes went too.
    """
    return {
        "name": r.name,
        "version": r.version,
        "platform": r.platform,
        "arch": r.arch,
        "build_type": r.build_type,
        "link": r.link,
        "size_bytes": r.size_bytes,
        "org_slug": r.org_slug,
        "archive_deleted": False,
    }


def _newest_per_coordinate(rows) -> set[int]:
    """Ids of the newest row (by ``version_sort_key``) of each coordinate.

    A coordinate is everything that identifies a bundle except its version:
    name, platform, arch, build type, link and org.  Its newest row is the one
    a consumer resolves, and often its only build.
    """
    newest: dict[tuple, tuple[tuple, int]] = {}
    for r in rows:
        coord = (r.name, r.platform, r.arch, r.build_type, r.link, r.org_slug)
        key = version_sort_key(r.version)
        cur = newest.get(coord)
        if cur is None or key > cur[0]:
            newest[coord] = (key, r.id)
    return {rid for _, rid in newest.values()}


async def _remove_bundles(
    session,
    rows,
    *,
    reason: str,
    removed_by: str,
    storage_uri: str,
    tombstone: bool = True,
) -> list[bool]:
    """Remove *rows* from the catalog for good: tombstone, row, then archive.

    Every path that deletes package rows goes through here, so none can again
    drop the row and leave its archive on disk (unaccounted, and still
    downloadable, since download_archive serves any file that exists and has
    no tombstone).  The tombstone is written in the same transaction as the
    row delete, and the download then answers 410 with *reason*.

    Rows go first, archive bytes second: an archive that fails to delete
    (``archive_store.delete`` logs and returns False) leaves a tombstoned
    bundle whose bytes linger, which the orphan sweep finds, rather than a
    rolled-back row whose archive is gone.  An archive is deleted only when no
    surviving row still references its filename.  An empty *storage_uri*
    leaves archives alone, for a caller that deletes them itself.

    Returns, per row, whether its archive was deleted.
    """
    from sqlalchemy import delete as sa_delete

    if not rows:
        return []
    if tombstone:
        _record_tombstones(session, rows, reason=reason, nuked_by=removed_by)
    # Before the delete: the event copies its fields off the row.
    _record_events(
        session,
        rows,
        _REMOVAL_EVENT_KIND.get(reason, "nuke"),
        actor=removed_by,
        detail=_REMOVAL_EVENT_DETAIL.get(reason, reason),
    )
    ids = [r.id for r in rows]
    for i in range(0, len(ids), _DELETE_CHUNK):
        await session.execute(
            sa_delete(PackageRow).where(PackageRow.id.in_(ids[i : i + _DELETE_CHUNK]))
        )
    await session.flush()

    deleted = [False] * len(rows)
    if not storage_uri:
        return deleted
    from cvcpkg.server import archive_store

    for i, r in enumerate(rows):
        fname = _archive_filename(r)
        if not fname:
            continue
        still = (
            await session.execute(select(PackageRow.id).where(_archive_name_is(fname)).limit(1))
        ).first()
        if not still:
            deleted[i] = archive_store.delete(storage_uri, fname)
    return deleted


# Each catalog bundle's fields, in order, and the column each comes from.
_CATALOG_COLUMNS = (
    PackageRow.name,
    PackageRow.version,
    PackageRow.platform,
    PackageRow.arch,
    PackageRow.build_type,
    PackageRow.link,
    PackageRow.sha256,
    PackageRow.size_bytes,
    PackageRow.archive_url,
    PackageRow.published_at,
    PackageRow.yanked,
    # A locally-served bundle whose upstream retired it: the mirror operator
    # overrode the yank.  Surfaced so a client can honour upstream (the
    # default) instead of silently installing something upstream considers
    # retired.
    PackageRow.upstream_yanked,
    # A locally-published public bundle that shadows an upstream coordinate
    # with different bytes: the local build diverges from — and disagrees
    # with — the canonical upstream package.
    PackageRow.diverges_upstream,
    PackageRow.signature,
    PackageRow.key_fingerprint,
    PackageRow.release_tag,
    PackageRow.recipe_version,
    PackageRow.description,
    PackageRow.homepage,
    PackageRow.license,
    PackageRow.maintainer,
    PackageRow.tags,
    PackageRow.published_by,
    PackageRow.org_slug.label("org"),
    PackageRow.required_deps,
    PackageRow.provides,
    PackageRow.requires_capabilities,
    PackageRow.conflicts,
    # Last, and not a field: the tiebreak between rows of one version.
    PackageRow.id,
)
_CATALOG_FIELDS = tuple(c.key for c in _CATALOG_COLUMNS[:-1])
_CATALOG_NAME, _CATALOG_VERSION = _CATALOG_FIELDS.index("name"), _CATALOG_FIELDS.index("version")


def _json_list(raw: str) -> list:
    # Most rows hold "[]"; skipping the parse for them is measurable at 7k rows.
    return json.loads(raw) if raw and raw != "[]" else []


#: How the activity feed shows each removal reason: a delete or GC eviction is
#: a ``delete``; every kind of nuke is a ``nuke``, with its reason as detail.
_REMOVAL_EVENT_KIND = {NUKE_REASON_DELETED: "delete", NUKE_REASON_GC: "delete"}
_REMOVAL_EVENT_DETAIL = {NUKE_REASON_DELETED: "", NUKE_REASON_GC: "cache GC"}


def _publish_detail(row) -> str:
    """The feed's note on a publish: a mirror import or a placeholder."""
    if row.origin_upstream:
        return f"mirrored from {row.origin_upstream}"
    if not row.archive_url:
        return "placeholder"
    return ""


def _record_events(session, rows, kind: str, *, actor: str = "", detail: str = "") -> None:
    """Insert one activity-feed event per PackageRow in *rows*.

    Called inside the transaction that makes the change, so an event exists
    exactly when its change committed.  Variant fields are copied off the row,
    so a delete or nuke still has its event after the row is gone.
    """
    session.add_all(
        PackageEventRow(
            kind=kind,
            name=r.name,
            version=r.version,
            platform=r.platform,
            arch=r.arch,
            build_type=r.build_type,
            link=r.link,
            org_slug=r.org_slug,
            actor=actor,
            size_bytes=r.size_bytes or 0,
            detail=detail,
        )
        for r in rows
    )


async def _yanked_last_by(session, rows: list[PackageRow], actor: str) -> set[int]:
    """Ids of the *rows* whose newest yank or unyank event is a yank by *actor*.

    Event ids follow time, and the store writes one with every yank and unyank,
    in the same transaction.  A re-yank of a row that is already yanked writes
    none (see ``yank``), so it does not change whose yank the row carries.
    """

    def variant(x) -> tuple[str, ...]:
        return (x.name, x.version, x.platform, x.arch, x.build_type, x.link, x.org_slug or "")

    newest: dict[tuple[str, ...], tuple[int, str, str]] = {}
    names = sorted({r.name for r in rows})
    for i in range(0, len(names), 500):
        events = await session.execute(
            select(
                PackageEventRow.id,
                PackageEventRow.kind,
                PackageEventRow.actor,
                PackageEventRow.name,
                PackageEventRow.version,
                PackageEventRow.platform,
                PackageEventRow.arch,
                PackageEventRow.build_type,
                PackageEventRow.link,
                PackageEventRow.org_slug,
            ).where(
                PackageEventRow.kind.in_(("yank", "unyank")),
                PackageEventRow.name.in_(names[i : i + 500]),
            )
        )
        for ev in events:
            k = variant(ev)
            if k not in newest or ev.id > newest[k][0]:
                newest[k] = (ev.id, ev.kind, ev.actor)
    return {r.id for r in rows if newest.get(variant(r), (0, "", ""))[1:] == ("yank", actor)}


def _variant_select(
    name: str,
    version: str,
    *,
    platform: str | None = None,
    arch: str | None = None,
    link: str | None = None,
    build_type: str | None = None,
):
    """SELECT the PackageRows a yank or unyank scope matches."""
    sel = select(PackageRow).where(PackageRow.name == name, PackageRow.version == version)
    if platform is not None:
        sel = sel.where(PackageRow.platform == platform)
    if arch is not None:
        sel = sel.where(PackageRow.arch == arch)
    if link is not None:
        sel = sel.where(PackageRow.link == link)
    if build_type is not None:
        sel = sel.where(PackageRow.build_type == build_type)
    return sel


# The columns a free-text search (``/v1/search?q=``) matches, each with
# ``ILIKE '%q%'``.  Migration 039 indexes them joined by spaces, in this order.
_SEARCH_COLUMNS = (
    PackageRow.name,
    PackageRow.version,
    PackageRow.platform,
    PackageRow.arch,
    PackageRow.build_type,
    PackageRow.link,
    PackageRow.description,
    PackageRow.tags,
    PackageRow.maintainer,
    PackageRow.license,
    PackageRow.release_tag,
    PackageRow.org_slug,
)


def _search_text():
    """``_SEARCH_COLUMNS`` joined by spaces, as one SQL string expression.

    On Postgres, migration 039's pg_trgm index ``ix_packages_search_trgm``
    covers exactly this expression (``name || ' ' || version || ... ||
    org_slug``), so ``_search_text().ilike('%q%')`` is answered from the index
    instead of by reading every row.  The planner matches an index to a query
    by expression, so this and the migration must stay the same, which
    ``test_search_relevance`` checks.  The columns are all NOT NULL, so no
    COALESCE is needed.
    """
    space = literal_column("' '", String)
    text = _SEARCH_COLUMNS[0]
    for col in _SEARCH_COLUMNS[1:]:
        text = text.concat(space).concat(col)
    return text


def _search_match(search: str) -> list:
    """The WHERE clauses for free-text *search*, case-insensitive substring.

    A row matches when one of ``_SEARCH_COLUMNS`` contains *search*.  The
    first clause, the same pattern against the columns joined, is redundant:
    a column that contains *search* puts it in the joined text too.  Postgres
    can answer it from the trigram index, though, and then checks the
    per-column clause only on the rows the index found instead of on every
    row of the table.

    A backslash is the default LIKE escape, and an odd run of them at the end
    escapes the closing ``%`` and anchors the pattern there.  The joined
    clause would then no longer follow from the per-column one, so such a
    search skips it.
    """
    like_pat = f"%{search}%"
    per_column = or_(*(col.ilike(like_pat) for col in _SEARCH_COLUMNS))
    if "\\" in search:
        return [per_column]
    return [_search_text().ilike(like_pat), per_column]


def _search_filters(
    *,
    name: str = "",
    platform: str = "",
    release: str = "",
    search: str = "",
    org_slug: str = "",
    include_yanked: bool = False,
    recipe_version: str = "",
    arch: str = "",
    build_type: str = "",
    link: str = "",
    caller_token_name: str | None = None,
    tag: str = "",
    live_only: bool = False,
) -> list:
    """WHERE clauses for a catalog search over ``packages``.

    ``get_bundles``, ``get_search_facets`` and ``search_package_groups`` share
    them, so a page, its facets and its totals always count the same rows.
    *tag* (one tag, matched whole and case-insensitively against the
    comma-separated column) and *live_only* (no release tag) are used only by
    ``search_package_groups``; the other two leave them to their callers.
    """
    filters: list = []
    if caller_token_name is not None:
        # Visibility filter (opt-in): public base packages, packages in public
        # orgs, and -- for a named caller -- packages in private orgs the caller
        # is a member of.  Callers that pass None (the default) get no
        # filtering (internal/admin paths).
        visible = or_(
            PackageRow.org_slug == "",
            PackageRow.org_slug.in_(
                select(OrganizationRow.slug).where(
                    OrganizationRow.is_private == False  # noqa: E712
                )
            ),
        )
        if caller_token_name:
            member_orgs = (
                select(OrganizationRow.slug)
                .join(OrgMemberRow, OrgMemberRow.org_id == OrganizationRow.id)
                .where(OrgMemberRow.token_name == caller_token_name)
            )
            visible = or_(visible, PackageRow.org_slug.in_(member_orgs))
        filters.append(visible)
    if not include_yanked:
        filters.append(PackageRow.yanked == False)  # noqa: E712
    if name:
        filters.append(PackageRow.name == name)
    if platform:
        filters.append(PackageRow.platform == platform)
    if release:
        filters.append(PackageRow.release_tag == release)
    if live_only:
        filters.append(PackageRow.release_tag == "")
    if search:
        filters.extend(_search_match(search))
    if org_slug:
        filters.append(PackageRow.org_slug == org_slug)
    if recipe_version:
        filters.append(PackageRow.recipe_version == recipe_version)
    if arch:
        filters.append(PackageRow.arch == arch)
    if build_type:
        filters.append(PackageRow.build_type == build_type)
    if link:
        filters.append(PackageRow.link == link)
    if tag.strip():
        # ",a,b,c," contains ",<tag>," -- spaces dropped on both sides, since
        # the column is written both "a,b" and "a, b".
        needle = _like_escape(tag.strip().lower().replace(" ", ""))
        comma = literal_column("','", String)
        haystack = comma.concat(sa_func.replace(sa_func.lower(PackageRow.tags), " ", "")).concat(
            comma
        )
        filters.append(haystack.like(f"%,{needle},%", escape="\\"))
    return filters


def _relevance_rank(search: str):
    """SQL for :func:`cvcpkg.server.search_rank.relevance_rank` of one row."""

    # The tiers are inline SQL integers, not bound parameters, so no driver
    # has to infer a parameter's type inside CASE/MIN.
    def tier(rank: int):
        return literal_column(str(int(rank)))

    q = normalize_query(search)
    if not q:
        return tier(RANK_EXACT)
    esc = _like_escape(q)
    lname = sa_func.lower(PackageRow.name)
    return case(
        (lname == q, tier(RANK_EXACT)),
        (lname.like(f"{esc}%", escape="\\"), tier(RANK_PREFIX)),
        (lname.like(f"%{esc}%", escape="\\"), tier(RANK_NAME)),
        (sa_func.lower(PackageRow.tags).like(f"%{esc}%", escape="\\"), tier(RANK_TAG)),
        else_=tier(RANK_OTHER),
    )


# What ``/v1/search?sort=<key>`` orders build rows by in SQL: the same order as
# :mod:`cvcpkg.server.search_sort`'s, text case-insensitively then exactly.
# ``version`` is not here: SQL cannot order versions, so get_bundles sorts them
# with version_sort_key.
_BUILD_SORT_COLUMNS = {
    "name": (sa_func.lower(PackageRow.name), PackageRow.name),
    "platform": (sa_func.lower(PackageRow.platform), PackageRow.platform),
    "arch": (sa_func.lower(PackageRow.arch), PackageRow.arch),
    "build_type": (sa_func.lower(PackageRow.build_type), PackageRow.build_type),
    "link": (sa_func.lower(PackageRow.link), PackageRow.link),
    "size": (PackageRow.size_bytes,),
    "published": (PackageRow.published_at,),
    "org": (sa_func.lower(PackageRow.org_slug), PackageRow.org_slug),
}

# Ids per ``id IN (...)`` when loading a page by id: under SQLite's oldest
# bound-parameter limit (999).
_ID_CHUNK = 500


def _sort_columns(columns, sort: SearchSort) -> list:
    """*columns* as ORDER BY terms, each descending when *sort* is."""
    return [c.desc() if sort.descending else c.asc() for c in columns]


class DbPackageIndex:
    """Package catalog backed by the ``packages`` table."""

    async def get_archive_org(self, archive_name: str) -> str | None:
        """org_slug of the package whose archive_url ends with '/<archive_name>'
        (any yank state), or None when no package matches."""
        async with get_session() as session:
            return (
                await session.execute(
                    select(PackageRow.org_slug).where(_archive_name_is(archive_name)).limit(1)
                )
            ).scalar()

    async def archive_is_referenced(self, archive_name: str) -> bool:
        """True when some package row (any yank state, any org) stores its
        archive as *archive_name*: the check before writing or unlinking it."""
        async with get_session() as session:
            row = (
                await session.execute(
                    select(PackageRow.id).where(_archive_name_is(archive_name)).limit(1)
                )
            ).first()
        return row is not None

    async def get_archive_coords(self, archive_name: str) -> dict[str, str] | None:
        """``name``/``version``/``platform``/``arch`` of the package whose archive
        is *archive_name* (any yank state), or None when no row has it.

        Download analytics key on these.  A live row wins if a yanked one shares
        the file name (a variant republished after its yank).
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    select(
                        PackageRow.name, PackageRow.version, PackageRow.platform, PackageRow.arch
                    )
                    .where(_archive_name_is(archive_name))
                    .order_by(PackageRow.yanked.asc(), PackageRow.id.desc())
                    .limit(1)
                )
            ).first()
        if row is None:
            return None
        return {
            "name": row.name,
            "version": row.version,
            "platform": row.platform,
            "arch": row.arch or "",
        }

    async def get_archive_sha256(self, archive_name: str) -> str:
        """sha256 of the archive stored as *archive_name*, "" when no row has it.

        The live row's when a yanked one shares the name, as in
        :meth:`get_archive_coords`.  A download's ETag.
        """
        async with get_session() as session:
            sha256 = (
                await session.execute(
                    select(PackageRow.sha256)
                    .where(_archive_name_is(archive_name))
                    .order_by(PackageRow.yanked.asc(), PackageRow.id.desc())
                    .limit(1)
                )
            ).scalar()
        return sha256 or ""

    async def get_archive_is_yanked(self, archive_name: str) -> bool | None:
        """Yank state of the package owning *archive_name*, None if no row.

        Distinguishes a bundle retired on upstream's orders (row still present
        but yanked, bytes awaiting retention GC) from one whose variant has
        since been published again -- the latter must keep downloading even
        though a tombstone for the older incarnation still exists.
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    select(PackageRow.yanked).where(_archive_name_is(archive_name)).limit(1)
                )
            ).scalar()
        return None if row is None else bool(row)

    async def get_bundles(
        self,
        *,
        name: str = "",
        platform: str = "",
        release: str = "",
        search: str = "",
        org_slug: str = "",
        include_yanked: bool = False,
        limit: int = 1000,
        offset: int = 0,
        recipe_version: str = "",
        arch: str = "",
        build_type: str = "",
        link: str = "",
        caller_token_name: str | None = None,
        order: str = "version",
        relevance: bool = False,
        sort: SearchSort | None = None,
    ) -> tuple[list[PackageInfo], int]:
        """Matching bundle rows, a page of them, and how many match in all.

        Rows come grouped by package, packages by name.  With *relevance* and a
        *search*, packages come best match first instead (tiers in
        :mod:`cvcpkg.server.search_rank`), so ``search="vtk"`` lists the
        ``vtk`` package ahead of packages that merely mention VTK.

        A *sort* (``/v1/search?sort=``, :mod:`cvcpkg.server.search_sort`)
        orders every matching row by its key before the page is cut, and rows
        that tie on it keep the order above.  *order* then does not apply.
        """
        filters = _search_filters(
            name=name,
            platform=platform,
            release=release,
            search=search,
            org_slug=org_slug,
            include_yanked=include_yanked,
            recipe_version=recipe_version,
            arch=arch,
            build_type=build_type,
            link=link,
            caller_token_name=caller_token_name,
        )
        async with get_session() as session:
            q = (
                select(PackageRow, TokenRow.email.label("publisher_email"))
                .outerjoin(TokenRow, PackageRow.published_by == TokenRow.name)
                .where(*filters)
            )
            count_q = select(sa_func.count(PackageRow.id)).where(*filters)

            total_result = await session.execute(count_q)
            total = total_result.scalar() or 0

            if relevance and normalize_query(search):
                # A package ranks at its best row's tier, so its rows stay
                # together even when only some of them matched by tag.
                package_rank = sa_func.min(_relevance_rank(search)).over(
                    partition_by=(PackageRow.org_slug, PackageRow.name)
                )
                ordering = (
                    package_rank,
                    sa_func.lower(PackageRow.name),
                    PackageRow.name,
                    PackageRow.org_slug,
                )
            else:
                ordering = (PackageRow.name,)
            # published_at can tie (a batch publish); the id keeps pages from
            # repeating or skipping rows across a tie.
            ordering = (*ordering, PackageRow.published_at.desc(), PackageRow.id.desc())
            if sort is not None and sort.key == "version":
                # SQL cannot order versions (1.10 after 1.9, +cvc.N, ...), so
                # order the matching rows' versions here, then load the page's
                # rows by id.  The rows come in the order above, which the
                # stable sort keeps among equal versions.
                keyed = (
                    await session.execute(
                        select(PackageRow.id, PackageRow.version)
                        .where(*filters)
                        .order_by(*ordering)
                    )
                ).all()
                keyed = sort_by_version(keyed, lambda r: r.version, sort)
                page_ids = [r.id for r in keyed[offset : offset + limit]] if limit else []
                rows = []
                for start in range(0, len(page_ids), _ID_CHUNK):
                    chunk = page_ids[start : start + _ID_CHUNK]
                    rows += (await session.execute(q.where(PackageRow.id.in_(chunk)))).all()
                place = {row_id: n for n, row_id in enumerate(page_ids)}
                rows.sort(key=lambda t: place[t[0].id])
            else:
                if sort is not None:
                    ordering = (*_sort_columns(_BUILD_SORT_COLUMNS[sort.key], sort), *ordering)
                rows = (
                    await session.execute(q.order_by(*ordering).offset(offset).limit(limit))
                ).all()
            packages = []
            for row_tuple in rows:
                row = row_tuple[0]
                pub_email = row_tuple[1] or ""
                packages.append(
                    PackageInfo(
                        name=row.name,
                        version=row.version,
                        platform=row.platform,
                        arch=row.arch,
                        build_type=row.build_type,
                        link=row.link,
                        sha256=row.sha256,
                        size_bytes=row.size_bytes,
                        archive_url=row.archive_url,
                        published_at=row.published_at,
                        yanked=row.yanked,
                        yanked_at=row.yanked_at,
                        upstream_yanked=row.upstream_yanked,
                        diverges_upstream=row.diverges_upstream,
                        signature=row.signature,
                        key_fingerprint=row.key_fingerprint,
                        release_tag=row.release_tag,
                        recipe_version=row.recipe_version,
                        description=row.description,
                        homepage=row.homepage,
                        license=row.license,
                        maintainer=row.maintainer,
                        tags=row.tags,
                        published_by=row.published_by,
                        published_by_email=pub_email,
                        org=row.org_slug,
                        required_deps=json.loads(row.required_deps or "[]"),
                        provides=json.loads(row.provides or "[]"),
                        requires_capabilities=json.loads(row.requires_capabilities or "[]"),
                        conflicts=json.loads(row.conflicts or "[]"),
                    )
                )
            if order == "version" and sort is None:
                # SQL orders by (name, published_at DESC); re-order the versions
                # WITHIN each name newest-first by the canonical key so callers
                # don't get published-time order masquerading as version order.
                # Name grouping/order is preserved exactly (first-seen = SQL
                # order).  Callers wanting publish order (the RSS feed) pass
                # order="published_at" to keep the SQL ordering untouched.
                grouped: dict[str, list[PackageInfo]] = {}
                for p in packages:
                    grouped.setdefault(p.name, []).append(p)
                reordered: list[PackageInfo] = []
                for group in grouped.values():
                    group.sort(key=lambda p: version_sort_key(p.version), reverse=True)
                    reordered.extend(group)
                packages = reordered
            return packages, total

    async def get_search_facets(
        self,
        *,
        name: str = "",
        platform: str = "",
        release: str = "",
        search: str = "",
        org_slug: str = "",
        include_yanked: bool = False,
        recipe_version: str = "",
        arch: str = "",
        build_type: str = "",
        link: str = "",
        max_buckets: int = 50,
        caller_token_name: str | None = None,
    ) -> tuple[dict[str, list[tuple[str, int]]], int, int, int]:
        """Return facet buckets for the same filter set as ``get_bundles``.

        Returns ``(facets, total_bundles, distinct_package_names,
        total_size_bytes)`` where ``facets`` maps the facet field name to a
        list of ``(value, count)`` tuples ordered by descending count.
        ``max_buckets`` caps the per-facet list length.
        """
        # Visibility keeps private packages -- and private org names -- out of
        # facet buckets and totals, exactly as it does for get_bundles.
        base_filters = _search_filters(
            name=name,
            platform=platform,
            release=release,
            search=search,
            org_slug=org_slug,
            include_yanked=include_yanked,
            recipe_version=recipe_version,
            arch=arch,
            build_type=build_type,
            link=link,
            caller_token_name=caller_token_name,
        )

        facet_cols = {
            "platforms": PackageRow.platform,
            "archs": PackageRow.arch,
            "build_types": PackageRow.build_type,
            "links": PackageRow.link,
            "releases": PackageRow.release_tag,
            "orgs": PackageRow.org_slug,
            "licenses": PackageRow.license,
        }

        # One query for the matching rows' facet columns, counted here.  It was
        # one query per total and per facet, eleven in all, and each of them
        # evaluated the search filter over the whole table again: most of a
        # search's time on cvcpkg.org.
        async with get_session() as session:
            rows = (
                await session.execute(
                    select(
                        PackageRow.name,
                        PackageRow.size_bytes,
                        PackageRow.tags,
                        *facet_cols.values(),
                    ).where(*base_filters)
                )
            ).all()

        def buckets(pairs: set[tuple[str, str]]) -> list[tuple[str, int]]:
            # Facet counts are number of distinct package names per bucket, not
            # bundle counts — a package built for many arch/link/build_type
            # combos should still count as one within a platform bucket.
            # Most packages first, ties by value; an empty value is no bucket,
            # but it still takes one of max_buckets, as in the old SQL LIMIT.
            counts = Counter(val for val, _name in pairs)
            ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            return [(val, n) for val, n in ranked[:max_buckets] if val != ""]

        # (value, package name) sets, built in C: 19k rows count in ~40 ms on
        # a workstation, more than cvcpkg.org's ~11k live ones (a search with
        # no query).
        facets = {
            key: buckets({(str(r[i] or ""), r[0]) for r in rows})
            for i, key in enumerate(facet_cols, start=3)
        }
        # Tags is a comma-separated string column, one bucket per tag.  A
        # package's builds mostly share one tags string, so split each once.
        tag_strings = {(r[0], r[2] or "") for r in rows}
        facets["tags"] = buckets(
            {(t.strip(), name) for name, raw in tag_strings for t in raw.split(",") if t.strip()}
        )
        total_size = sum(int(r[1] or 0) for r in rows)
        distinct_names = len({r[0] for r in rows})
        return facets, len(rows), distinct_names, total_size

    async def search_package_groups(
        self,
        *,
        search: str = "",
        platform: str = "",
        release: str = "",
        live_only: bool = False,
        tag: str = "",
        org_slug: str = "",
        include_yanked: bool = False,
        recipe_version: str = "",
        arch: str = "",
        build_type: str = "",
        link: str = "",
        caller_token_name: str | None = None,
        limit: int = 50,
        offset: int = 0,
        sort: SearchSort | None = None,
    ) -> tuple[list[dict], int, int, int]:
        """One page of matching packages, best match first, and the totals.

        Pages count packages (org/name), not bundle rows, so a page of *limit*
        holds *limit* packages however many builds each one has.  Returns
        ``(groups, package_count, build_count, total_size_bytes)``, each group
        a :func:`~cvcpkg.server.search_rank.summarize_group` dict.

        A *sort* (:mod:`cvcpkg.server.search_sort`) orders every matching
        package by its key before the page is cut; packages that tie on it
        keep the order above, which org/name makes unique.
        """
        filters = _search_filters(
            platform=platform,
            release=release,
            search=search,
            org_slug=org_slug,
            include_yanked=include_yanked,
            recipe_version=recipe_version,
            arch=arch,
            build_type=build_type,
            link=link,
            caller_token_name=caller_token_name,
            tag=tag,
            live_only=live_only,
        )
        per_package = (
            select(
                PackageRow.org_slug.label("org"),
                PackageRow.name.label("name"),
                sa_func.min(_relevance_rank(search)).label("rank"),
                sa_func.count(PackageRow.id).label("builds"),
                sa_func.coalesce(sa_func.sum(PackageRow.size_bytes), 0).label("size"),
            )
            .where(*filters)
            .group_by(PackageRow.org_slug, PackageRow.name)
            .subquery()
        )
        async with get_session() as session:
            totals = (
                await session.execute(
                    select(
                        sa_func.count(),
                        sa_func.coalesce(sa_func.sum(per_package.c.builds), 0),
                        sa_func.coalesce(sa_func.sum(per_package.c.size), 0),
                    ).select_from(per_package)
                )
            ).one()
            package_count, build_count, total_size = (int(v or 0) for v in totals)
            if not limit or offset >= package_count:
                return [], package_count, build_count, total_size

            # Best match first, then by name; org/name is unique per package.
            ordering = (
                per_package.c.rank,
                sa_func.lower(per_package.c.name),
                per_package.c.name,
                per_package.c.org,
            )
            if sort is not None and sort.key == "version":
                # A package's version is its newest matching one by
                # version_sort_key (summarize_group), which SQL cannot compute:
                # order all the matching packages here.  One row per package
                # and one per distinct version, not per build.
                every = (await session.execute(select(per_package).order_by(*ordering))).all()
                versions: dict[tuple[str, str], list[str]] = {}
                for org, pkg_name, version in (
                    await session.execute(
                        select(PackageRow.org_slug, PackageRow.name, PackageRow.version)
                        .where(*filters)
                        .distinct()
                    )
                ).all():
                    versions.setdefault((org or "", pkg_name), []).append(version)
                newest = {k: max(v, key=version_sort_key) for k, v in versions.items()}
                page = sort_by_version(
                    every, lambda r: newest.get((r.org or "", r.name), ""), sort
                )[offset : offset + limit]
            else:
                if sort is not None:
                    columns = {
                        "name": (sa_func.lower(per_package.c.name), per_package.c.name),
                        "org": (sa_func.lower(per_package.c.org), per_package.c.org),
                        "builds": (per_package.c.builds,),
                        "size": (per_package.c.size,),
                    }[sort.key]
                    ordering = (*_sort_columns(columns, sort), *ordering)
                page = (
                    await session.execute(
                        select(per_package).order_by(*ordering).offset(offset).limit(limit)
                    )
                ).all()
            detail = await session.execute(
                select(
                    PackageRow.org_slug,
                    PackageRow.name,
                    PackageRow.version,
                    PackageRow.platform,
                    PackageRow.arch,
                ).where(*filters, PackageRow.name.in_(sorted({r.name for r in page})))
            )
            builds: dict[tuple[str, str], list[dict]] = {}
            for org, pkg_name, version, plat, arch_ in detail.all():
                builds.setdefault((org or "", pkg_name), []).append(
                    {"version": version, "platform": plat, "arch": arch_}
                )
        groups = [
            summarize_group(
                r.name,
                r.org or "",
                builds.get((r.org or "", r.name), ()),
                build_count=int(r.builds),
                size_bytes=int(r.size),
            )
            for r in page
        ]
        return groups, package_count, build_count, total_size

    @staticmethod
    def _visible_catalog(stmt, private_orgs: Collection[str] | None, include_yanked: bool):
        """Restrict *stmt*, a select over ``packages``, to one catalog scope.

        Base packages (no org) and public organisations' packages are always
        visible; *private_orgs* adds those private organisations' packages,
        and ``None`` means every package (an admin's view).
        """
        # Left-join so base packages (org_slug == "") still appear even
        # when there is no matching OrganizationRow.
        stmt = stmt.select_from(PackageRow).outerjoin(
            OrganizationRow,
            PackageRow.org_slug == OrganizationRow.slug,
        )
        # A downstream mirror must be able to see that a bundle was *yanked*
        # rather than merely absent: those mean different things (retired on
        # purpose vs lost/nuked) and only the former should be recorded as an
        # upstream verdict.  Ordinary clients still get the filtered view.
        if not include_yanked:
            stmt = stmt.where(PackageRow.yanked == False)  # noqa: E712
        if private_orgs is not None:
            visible = [
                PackageRow.org_slug == "",
                OrganizationRow.is_private == False,  # noqa: E712
            ]
            if private_orgs:
                visible.append(PackageRow.org_slug.in_(sorted(private_orgs)))
            stmt = stmt.where(or_(*visible))
        return stmt

    async def catalog_scope(
        self, *, caller_token_name: str = "", is_admin: bool = False
    ) -> frozenset[str] | None:
        """The private organisations whose packages a caller's catalog includes.

        ``None`` for an admin, who sees every package.  Callers with the same
        scope see the same catalog, which is what the /v1/catalog cache keys on.
        """
        if is_admin:
            return None
        if not caller_token_name:
            return frozenset()
        async with get_session() as session:
            q = (
                select(OrganizationRow.slug)
                .join(OrgMemberRow, OrgMemberRow.org_id == OrganizationRow.id)
                .where(OrgMemberRow.token_name == caller_token_name)
                .where(OrganizationRow.is_private == True)  # noqa: E712
            )
            return frozenset((await session.execute(q)).scalars().all())

    async def catalog_rows(
        self, private_orgs: Collection[str] | None, *, include_yanked: bool = False
    ) -> tuple[int, list]:
        """The revision and the rows of one catalog scope, grouped by name.

        Selects columns rather than ``PackageRow`` objects: building ORM
        instances for every row was the largest single cost of the catalog.
        Turn the rows into bundles with :meth:`catalog_bundles`.
        """
        async with get_session() as session:
            q = self._visible_catalog(
                select(*_CATALOG_COLUMNS), private_orgs, include_yanked
            ).order_by(PackageRow.name)
            rows = list((await session.execute(q)).all())
            count_result = await session.execute(select(sa_func.count(PackageRow.id)))
            revision = count_result.scalar() or 0
        return revision, rows

    @staticmethod
    def catalog_bundles(rows: list) -> list[dict]:
        """Catalog bundles from :meth:`catalog_rows`, each name's newest first.

        Pure CPU work on plain rows, so it can run off the event loop.  Rows
        are read by position: at ~7k rows, attribute access, re-parsing each
        version for every platform and decoding empty JSON lists cost three
        times what the rest of this does.
        """
        # SQL groups by name; order versions WITHIN each name newest-first by
        # the canonical key, with PackageRow.id as a stable final tiebreak.
        grouped_rows: dict[str, list] = {}
        for r in rows:
            grouped_rows.setdefault(r[_CATALOG_NAME], []).append(r)
        sort_keys: dict[str, tuple] = {}

        def newest_first(r) -> tuple:
            version = r[_CATALOG_VERSION]
            key = sort_keys.get(version)
            if key is None:
                key = sort_keys[version] = version_sort_key(version)
            return key

        bundles = []
        for group in grouped_rows.values():
            group.sort(key=lambda r: r[-1])
            group.sort(key=newest_first, reverse=True)
            for row in group:
                # The row's last column, the id, has no field and is dropped.
                b = dict(zip(_CATALOG_FIELDS, row, strict=False))
                b["published_at"] = b["published_at"].isoformat()
                b["yanked"] = bool(b["yanked"])
                b["upstream_yanked"] = bool(b["upstream_yanked"])
                b["diverges_upstream"] = bool(b["diverges_upstream"])
                b["required_deps"] = _json_list(b["required_deps"])
                b["provides"] = _json_list(b["provides"])
                b["requires_capabilities"] = _json_list(b["requires_capabilities"])
                b["conflicts"] = _json_list(b["conflicts"])
                bundles.append(b)
        return bundles

    async def get_catalog_dict(
        self,
        *,
        caller_token_name: str = "",
        is_admin: bool = False,
        include_yanked: bool = False,
    ) -> dict:
        """Return the full catalog as a dict (for /v1/catalog YAML response).

        Includes base packages (no org) and packages belonging to public
        organisations.  When *caller_token_name* is supplied, packages from
        private orgs where the caller is a member are also included.
        Admins (``is_admin=True``) see everything.
        """
        scope = await self.catalog_scope(caller_token_name=caller_token_name, is_admin=is_admin)
        revision, rows = await self.catalog_rows(scope, include_yanked=include_yanked)
        return {"schema_version": 1, "revision": revision, "bundles": self.catalog_bundles(rows)}

    async def count_catalog_bundles(self) -> int:
        """How many bundles the anonymous catalog lists, without building it."""
        async with get_session() as session:
            q = self._visible_catalog(select(sa_func.count(PackageRow.id)), frozenset(), False)
            return int((await session.execute(q)).scalar() or 0)

    async def check_duplicate(
        self, name: str, version: str, platform: str, arch: str, build_type: str, link: str
    ) -> bool:
        async with get_session() as session:
            result = await session.execute(
                select(PackageRow).where(
                    PackageRow.name == name,
                    PackageRow.version == version,
                    PackageRow.platform == platform,
                    PackageRow.arch == arch,
                    PackageRow.build_type == build_type,
                    PackageRow.link == link,
                )
            )
            return result.scalars().first() is not None

    @changes_catalog
    async def add_package(
        self,
        *,
        name: str,
        version: str,
        platform: str,
        arch: str,
        build_type: str,
        link: str,
        sha256: str,
        size_bytes: int,
        archive_url: str,
        signature: str = "",
        key_fingerprint: str = "",
        release_tag: str = "",
        recipe_version: str = "",
        description: str = "",
        homepage: str = "",
        pkg_license: str = "",
        maintainer: str = "",
        tags: str = "",
        org_slug: str = "",
        published_by: str = "",
        required_deps: str = "[]",
        provides: str = "[]",
        requires_capabilities: str = "[]",
        conflicts: str = "[]",
        origin_upstream: str = "",
    ) -> None:
        async with get_session() as session:
            # Check for existing variant first.
            existing = await session.execute(
                select(PackageRow).where(
                    PackageRow.name == name,
                    PackageRow.version == version,
                    PackageRow.platform == platform,
                    PackageRow.arch == arch,
                    PackageRow.build_type == build_type,
                    PackageRow.link == link,
                    PackageRow.org_slug == org_slug,
                )
            )
            if existing.scalars().first() is not None:
                raise ValueError(
                    f"package {name}=={version} ({platform}/{arch}/{build_type}/{link})"
                    f" already exists" + (f" in org '{org_slug}'" if org_slug else "")
                )
            row = PackageRow(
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
                license=pkg_license,
                maintainer=maintainer,
                tags=tags,
                org_slug=org_slug,
                published_by=published_by,
                required_deps=required_deps,
                provides=provides,
                requires_capabilities=requires_capabilities,
                conflicts=conflicts,
                origin_upstream=origin_upstream,
            )
            session.add(row)
            _record_events(
                session, [row], "publish", actor=published_by, detail=_publish_detail(row)
            )

    @changes_catalog
    async def yank(
        self,
        name: str,
        version: str,
        *,
        platform: str | None = None,
        arch: str | None = None,
        link: str | None = None,
        build_type: str | None = None,
        actor: str = "",
    ) -> int:
        async with get_session() as session:
            # Only rows this call actually yanks get an event: a re-yank with a
            # wider scope must not repeat the ones already yanked.
            newly = [
                r
                for r in (
                    await session.execute(
                        _variant_select(
                            name,
                            version,
                            platform=platform,
                            arch=arch,
                            link=link,
                            build_type=build_type,
                        )
                    )
                )
                .scalars()
                .all()
                if not r.yanked
            ]
            _record_events(session, newly, "yank", actor=actor)
            stmt = (
                update(PackageRow).where(PackageRow.name == name, PackageRow.version == version)
                # coalesce, not a bare now(): this UPDATE also matches rows that
                # are ALREADY yanked (there is no yanked.is_(False) guard), so a
                # re-yank with a wider scope would otherwise reset the retention
                # clock and postpone expiry indefinitely.  A guard instead of
                # coalesce would break rowcount, which the endpoint returns as
                # `count` and the CLI's no-op refusal depends on.
                .values(
                    yanked=True, yanked_at=sa_func.coalesce(PackageRow.yanked_at, sa_func.now())
                )
            )
            if platform is not None:
                stmt = stmt.where(PackageRow.platform == platform)
            if arch is not None:
                stmt = stmt.where(PackageRow.arch == arch)
            if link is not None:
                stmt = stmt.where(PackageRow.link == link)
            if build_type is not None:
                stmt = stmt.where(PackageRow.build_type == build_type)
            result = await session.execute(stmt)
            return result.rowcount

    async def mirrored_keys(self, upstream: str) -> set[tuple[str, str, str, str, str, str]]:
        """Variant keys this server imported from *upstream*.

        Lets the caller work out which mirrored bundles upstream no longer
        lists, so it can fetch tombstones for just those packages instead of
        interrogating upstream about the whole catalogue.
        """
        if not upstream:
            return set()
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageRow).where(PackageRow.origin_upstream == upstream)
                    )
                )
                .scalars()
                .all()
            )
            return {(r.name, r.version, r.platform, r.arch, r.build_type, r.link) for r in rows}

    async def stranded_upstreams(self, upstream: str) -> dict[str, int]:
        """Provenance values that no longer match the configured upstream.

        ``origin_upstream`` is matched by exact string, so changing the
        configured URL at all -- http to https, a port added, a host renamed --
        silently strands every row stamped with the old spelling: reconciliation
        stops covering them, and populate will not re-stamp them because they
        are already present.  Reporting them is what turns that from an
        invisible no-op into something an operator can act on.
        """
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageRow.origin_upstream).where(
                            PackageRow.origin_upstream != "",
                            PackageRow.origin_upstream != upstream,
                        )
                    )
                )
                .scalars()
                .all()
            )
        counted: dict[str, int] = {}
        for value in rows:
            counted[value] = counted.get(value, 0) + 1
        return counted

    @changes_catalog
    async def reconcile_from_upstream(
        self,
        upstream: str,
        *,
        upstream_yanked: set[tuple[str, str, str, str, str, str]],
        upstream_present: set[tuple[str, str, str, str, str, str]],
        upstream_tombstoned: set[tuple[str, str, str, str, str, str]],
        upstream_sha256: dict[tuple[str, str, str, str, str, str], str] | None = None,
        nuked_by: str = "populate-reconcile",
    ) -> dict[str, int]:
        """Make bundles imported from *upstream* agree with what upstream now says.

        Upstream is authoritative for the packages it owns: a client resolving
        against a mirror must get the same answer it would get from upstream.
        Populate only ever added, so a bundle yanked or nuked upstream kept
        being served here indefinitely -- the mirror silently disagreed.

        Only rows whose ``origin_upstream`` equals *upstream* are considered.
        A locally published package, an org package, or a bundle mirrored from
        some other upstream is never touched: "absent upstream" says nothing
        about a package upstream never had.

        Three cases, in decreasing confidence:

        * upstream says **yanked** -> yank here (reversible, and unyanking
          upstream propagates back on the next sync).
        * upstream **dropped it and has a tombstone** -> upstream nuked it, so
          stop serving it: yank + write a local tombstone, which makes
          downloads answer 410 exactly as upstream does.  The archive bytes are
          deliberately left to the ordinary yank-retention GC.
        * upstream **dropped it with no tombstone** -> ambiguous.  A partial
          catalog, a truncated response or a transient upstream fault all look
          like this, so only yank (recoverable) and let the caller log it.

        When upstream lists a bundle again, a yank that followed upstream is
        lifted: one that recorded upstream's yank, or our own yank of a bundle
        that had vanished.  That one records no verdict, so it is recognised by
        its newest yank or unyank event being ours; anyone who yanked the row
        after us keeps it yanked (a re-yank of a yanked row writes no event, so
        it does not count).  Either way the yank is lifted only if upstream's
        sha256 for the bundle (*upstream_sha256*, when given) is the one held
        here: populate never re-imports a coordinate it holds, so after a nuke
        and a republish the lift would serve bytes upstream no longer does.
        Those are counted as ``mismatched`` and stay yanked.

        A mirror operator may deliberately unyank a bundle upstream still
        considers retired.  Because ``upstream_yanked`` records that we already
        enforced the verdict once, a later local unyank is recognisable as an
        override and is left standing rather than reverted on every sync.  The
        divergence stays visible (``upstream_yanked`` true, ``yanked`` false)
        so clients can decide whose ruling to follow.

        Returns counts keyed ``yanked`` / ``tombstoned`` / ``ambiguous`` /
        ``overridden`` / ``unyanked`` / ``mismatched``.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        counts = {
            "yanked": 0,
            "tombstoned": 0,
            "ambiguous": 0,
            "overridden": 0,
            "unyanked": 0,
            "mismatched": 0,
        }
        if not upstream:
            return counts

        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageRow).where(PackageRow.origin_upstream == upstream)
                    )
                )
                .scalars()
                .all()
            )

            # The rows stay put (a mirrored nuke is yank + tombstone + ordinary
            # retention GC, not an immediate delete), so without this they would
            # match the tombstone branch on every single sync -- and the table
            # has no unique constraint to stop the duplicate insert.
            already_tombstoned = {
                (t.name, t.version, t.platform, t.arch, t.build_type, t.link)
                for t in (
                    await session.execute(
                        select(PackageTombstoneRow).where(
                            PackageTombstoneRow.reason == NUKE_REASON_UPSTREAM
                        )
                    )
                )
                .scalars()
                .all()
            }

            # A vanished bundle's yank records no verdict (an absence is not
            # upstream's ruling), so when upstream lists it again only the
            # events can tell our yank from an operator's.
            own_yanks = await _yanked_last_by(
                session,
                [
                    r
                    for r in rows
                    if r.yanked
                    and not r.upstream_yanked
                    and (r.name, r.version, r.platform, r.arch, r.build_type, r.link)
                    in upstream_present
                ],
                nuked_by,
            )

            to_tombstone = []
            # For the activity feed: what this pass yanked and unyanked here.
            yanked_now: list[PackageRow] = []
            unyanked_now: list[PackageRow] = []
            for r in rows:
                key = (r.name, r.version, r.platform, r.arch, r.build_type, r.link)
                if key in upstream_yanked:
                    # Record upstream's verdict regardless; it is what clients
                    # consult to decide whose ruling to follow.
                    already_told = r.upstream_yanked
                    r.upstream_yanked = True
                    if r.yanked:
                        continue
                    if already_told:
                        # We enforced this yank on an earlier pass and the row
                        # is un-yanked now, so an operator deliberately
                        # overrode it.  Re-yanking would revert them on every
                        # sync forever.  Leave the local decision standing and
                        # let it be reported as a divergence.
                        counts["overridden"] += 1
                        continue
                    r.yanked = True
                    r.yanked_at = r.yanked_at or now
                    yanked_now.append(r)
                    counts["yanked"] += 1
                    continue
                if key in upstream_present:
                    # Upstream serves it again.  Clear the recorded verdict so a
                    # later re-yank is treated as new information rather than as
                    # an override, and lift a yank that followed upstream: one
                    # that recorded upstream's yank, or our own yank of a bundle
                    # that had vanished -- if upstream still lists our bytes.
                    followed = r.upstream_yanked or r.id in own_yanks
                    r.upstream_yanked = False
                    if not (followed and r.yanked):
                        continue
                    listed = (upstream_sha256 or {}).get(key, "")
                    if listed and listed != r.sha256:
                        counts["mismatched"] += 1
                        continue
                    r.yanked = False
                    r.yanked_at = None
                    unyanked_now.append(r)
                    counts["unyanked"] += 1
                    continue
                # Gone from upstream's catalog.
                if key in upstream_tombstoned:
                    if not r.yanked:
                        r.yanked = True
                        r.yanked_at = r.yanked_at or now
                        yanked_now.append(r)
                    if key not in already_tombstoned:
                        to_tombstone.append(r)
                        counts["tombstoned"] += 1
                else:
                    if not r.yanked:
                        r.yanked = True
                        r.yanked_at = r.yanked_at or now
                        yanked_now.append(r)
                        counts["ambiguous"] += 1

            note = f"following {upstream}"
            _record_events(session, yanked_now, "yank", actor=nuked_by, detail=note)
            _record_events(session, unyanked_now, "unyank", actor=nuked_by, detail=note)
            if to_tombstone:
                _record_tombstones(
                    session,
                    to_tombstone,
                    reason=NUKE_REASON_UPSTREAM,
                    nuked_by=nuked_by,
                )
        return counts

    @changes_catalog
    async def reconcile_public_divergence(
        self,
        divergent_keys: set[tuple[str, str, str, str, str, str]],
    ) -> int:
        """Flag locally-published public bundles that shadow a *different* upstream.

        A public bundle (``org_slug == ""``) that this server built itself
        (``origin_upstream == ""``) can shadow an upstream coordinate.  The
        populate sync compares sha256s and passes the keys where the local bytes
        differ from upstream's in *divergent_keys*.  This sets
        ``diverges_upstream`` True on exactly those rows and clears it on every
        other public-local row, so a divergence that re-converges — or that
        upstream later drops — stops warning on the next sync.  Populated rows
        (``origin_upstream`` set) can never diverge (their bytes are upstream's)
        and are left untouched.  Returns the number of rows whose flag changed.
        """
        changed = 0
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageRow).where(
                            PackageRow.org_slug == "",
                            PackageRow.origin_upstream == "",
                        )
                    )
                )
                .scalars()
                .all()
            )
            for r in rows:
                key = (r.name, r.version, r.platform, r.arch, r.build_type, r.link)
                desired = key in divergent_keys
                if bool(r.diverges_upstream) != desired:
                    r.diverges_upstream = desired
                    changed += 1
            if changed:
                await session.commit()
        return changed

    async def variants(
        self,
        name: str,
        version: str,
        *,
        platform: str | None = None,
        arch: str | None = None,
        link: str | None = None,
        build_type: str | None = None,
    ) -> list[dict]:
        """The bundles a yank/unyank scope matches, each with its ``yanked`` state.

        Read before a yank or unyank so its webhook can name exactly the
        bundles that changed (the store methods return only a row count, which
        the CLI's no-op check relies on).  Same dict shape as the removal
        paths' ``_removed_dict``, plus ``yanked``.
        """
        async with get_session() as session:
            q = select(PackageRow).where(PackageRow.name == name, PackageRow.version == version)
            if platform is not None:
                q = q.where(PackageRow.platform == platform)
            if arch is not None:
                q = q.where(PackageRow.arch == arch)
            if link is not None:
                q = q.where(PackageRow.link == link)
            if build_type is not None:
                q = q.where(PackageRow.build_type == build_type)
            rows = (await session.execute(q)).scalars().all()
            out = []
            for r in rows:
                d = _removed_dict(r)
                del d["archive_deleted"]
                d["yanked"] = bool(r.yanked)
                out.append(d)
            return out

    @changes_catalog
    async def unyank(
        self,
        name: str,
        version: str,
        *,
        platform: str | None = None,
        arch: str | None = None,
        link: str | None = None,
        build_type: str | None = None,
        actor: str = "",
    ) -> int:
        async with get_session() as session:
            restored = [
                r
                for r in (
                    await session.execute(
                        _variant_select(
                            name,
                            version,
                            platform=platform,
                            arch=arch,
                            link=link,
                            build_type=build_type,
                        )
                    )
                )
                .scalars()
                .all()
                if r.yanked
            ]
            _record_events(session, restored, "unyank", actor=actor)
            stmt = (
                update(PackageRow).where(PackageRow.name == name, PackageRow.version == version)
                # Clearing yanked_at disarms retention: an unyanked bundle must
                # not carry a stale clock that expires it later.
                .values(yanked=False, yanked_at=None)
            )
            if platform is not None:
                stmt = stmt.where(PackageRow.platform == platform)
            if arch is not None:
                stmt = stmt.where(PackageRow.arch == arch)
            if link is not None:
                stmt = stmt.where(PackageRow.link == link)
            if build_type is not None:
                stmt = stmt.where(PackageRow.build_type == build_type)
            result = await session.execute(stmt)
            return result.rowcount

    @changes_catalog
    async def backfill_deps(
        self,
        name: str,
        version: str,
        *,
        platform: str,
        arch: str,
        build_type: str,
        link: str,
        org_slug: str,
        required_deps: str,
        provides: str,
        requires_capabilities: str = "[]",
        conflicts: str = "[]",
        expect_required_deps: str | None = None,
    ) -> dict[str, int]:
        """Fill one variant's EMPTY ``required_deps`` / ``provides`` /
        ``requires_capabilities`` / ``conflicts`` in place.

        Each column is written only where it still holds ``[]``, so a row that
        already records its edges is never touched -- the backfill can only add
        what a pre-#152 publish left out, never rewrite a correct row.

        With *expect_required_deps* (a JSON string), ``required_deps`` is
        instead replaced -- by ``[]`` too -- only where it equals that string
        exactly: a compare-and-set that corrects a backfill without touching a
        row anything else has changed.  ``provides``,
        ``requires_capabilities`` and ``conflicts`` stay fill-only.  Returns
        how many rows each column changed.
        """
        counts: dict[str, int] = {}
        async with get_session() as session:
            for column, value in (
                (PackageRow.required_deps, required_deps),
                (PackageRow.provides, provides),
                (PackageRow.requires_capabilities, requires_capabilities),
                (PackageRow.conflicts, conflicts),
            ):
                current = "[]"
                if column is PackageRow.required_deps and expect_required_deps is not None:
                    current = expect_required_deps
                elif value == "[]":
                    counts[column.key] = 0
                    continue
                stmt = (
                    update(PackageRow)
                    .where(
                        PackageRow.name == name,
                        PackageRow.version == version,
                        PackageRow.platform == platform,
                        PackageRow.arch == arch,
                        PackageRow.build_type == build_type,
                        PackageRow.link == link,
                        PackageRow.org_slug == org_slug,
                        column == current,
                    )
                    .values({column.key: value})
                )
                result = await session.execute(stmt)
                counts[column.key] = result.rowcount
        return counts

    @changes_catalog
    async def delete(
        self,
        name: str,
        version: str,
        *,
        platform: str | None = None,
        link: str | None = None,
        storage_uri: str,
        deleted_by: str = "",
        tombstone: bool = True,
    ) -> list[dict]:
        """Delete every bundle of *name*==*version* (narrowed by platform/link).

        Rows, archives and tombstones go together (see ``_remove_bundles``).
        *storage_uri* is required so no caller can again forget the archives;
        pass ``""`` only when deleting them yourself.  ``tombstone=False`` is
        for the mirror budget eviction, whose bundles re-populate from
        upstream and so must not answer 410.

        Returns one ``_removed_dict`` per deleted bundle.
        """
        async with get_session() as session:
            sel = select(PackageRow).where(PackageRow.name == name, PackageRow.version == version)
            if platform is not None:
                sel = sel.where(PackageRow.platform == platform)
            if link is not None:
                sel = sel.where(PackageRow.link == link)
            rows = (await session.execute(sel)).scalars().all()
            return await self._remove(
                session,
                rows,
                reason=NUKE_REASON_DELETED,
                removed_by=deleted_by,
                storage_uri=storage_uri,
                tombstone=tombstone,
            )

    @staticmethod
    async def _remove(session, rows, **kw) -> list[dict]:
        recs = [_removed_dict(r) for r in rows]
        for rec, gone in zip(recs, await _remove_bundles(session, rows, **kw), strict=True):
            rec["archive_deleted"] = gone
        return recs

    @changes_catalog
    async def nuke_bundles(
        self,
        name: str,
        version: str,
        *,
        platform: str | None = None,
        arch: str | None = None,
        link: str | None = None,
        build_type: str | None = None,
        require_yanked: bool = True,
        storage_uri: str = "",
        nuked_by: str = "",
        reason: str = "manual",
    ) -> dict:
        """Irreversibly remove matching bundles: DB rows AND archive bytes.

        The scope is the full four-tuple, unlike ``delete`` which only accepts
        platform/link -- the missing arch/build_type there silently over-deleted
        (``?arch=x86_64`` was ignored, so a request meant for one variant took
        the others too), and for an irreversible op that is the worst failure.

        With ``require_yanked`` (the default) every match must already be
        yanked; otherwise raises ``ValueError`` naming the live variants, so
        nuke only ever accelerates an existing retention clock rather than
        destroying something consumers are actively resolving.

        Returns ``{"nuked": [...], "count": N}``.  Row delete precedes archive
        unlink so a crash mid-purge leaves a visible orphan row pointing at a
        gone archive (recoverable) rather than an unreferenced blob (invisible).
        An archive is unlinked only when no surviving row still references its
        filename.
        """
        async with get_session() as session:
            sel = select(PackageRow).where(PackageRow.name == name, PackageRow.version == version)
            if platform is not None:
                sel = sel.where(PackageRow.platform == platform)
            if arch is not None:
                sel = sel.where(PackageRow.arch == arch)
            if link is not None:
                sel = sel.where(PackageRow.link == link)
            if build_type is not None:
                sel = sel.where(PackageRow.build_type == build_type)
            rows = (await session.execute(sel)).scalars().all()

            if not rows:
                return {"nuked": [], "count": 0}

            if require_yanked:
                live = [r for r in rows if not r.yanked]
                if live:
                    variants = ", ".join(
                        f"{r.platform}/{r.arch}/{r.build_type}/{r.link}" for r in live
                    )
                    raise ValueError(
                        f"{name}=={version}: not yanked: {variants}. "
                        "Yank it first -- nuke only removes an already-yanked bundle."
                    )

            nuked = [
                {
                    "name": r.name,
                    "version": r.version,
                    "platform": r.platform,
                    "arch": r.arch,
                    "build_type": r.build_type,
                    "link": r.link,
                    "size_bytes": r.size_bytes,
                    "org_slug": r.org_slug,
                    "archive_url": r.archive_url,
                }
                for r in rows
            ]
            # Tombstone each variant in the same transaction as its row delete,
            # so a nuked bundle can never be gone without a tombstone
            # explaining it.
            gone = await _remove_bundles(
                session, rows, reason=reason, removed_by=nuked_by, storage_uri=storage_uri
            )
            if storage_uri:
                for rec, g in zip(nuked, gone, strict=True):
                    rec["archive_deleted"] = g

            return {"nuked": nuked, "count": len(nuked)}

    async def get_tombstones(
        self,
        name: str,
        version: str = "",
        *,
        platform: str = "",
        arch: str = "",
        build_type: str = "",
        link: str = "",
    ) -> list[dict]:
        """Tombstones for *name*, newest first; narrow by version/variant.

        Backs the per-package "what happened to it" view and the 410 Gone a
        pinned consumer gets in place of a bare 404.
        """
        async with get_session() as session:
            q = select(PackageTombstoneRow).where(PackageTombstoneRow.name == name)
            if version:
                q = q.where(PackageTombstoneRow.version == version)
            if platform:
                q = q.where(PackageTombstoneRow.platform == platform)
            if arch:
                q = q.where(PackageTombstoneRow.arch == arch)
            if build_type:
                q = q.where(PackageTombstoneRow.build_type == build_type)
            if link:
                q = q.where(PackageTombstoneRow.link == link)
            q = q.order_by(PackageTombstoneRow.nuked_at.desc(), PackageTombstoneRow.id.desc())
            rows = (await session.execute(q)).scalars().all()
            return [_tombstone_dict(r) for r in rows]

    async def get_tombstone_by_filename(self, filename: str) -> dict | None:
        """The newest tombstone for an archive *filename*, or None.

        Lets the download endpoint answer 410 Gone ("nuked, reason, when") for a
        purged archive instead of a bare 404.
        """
        if not filename:
            return None
        async with get_session() as session:
            r = (
                await session.execute(
                    select(PackageTombstoneRow)
                    .where(PackageTombstoneRow.filename == filename)
                    .order_by(PackageTombstoneRow.nuked_at.desc(), PackageTombstoneRow.id.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            return _tombstone_dict(r) if r is not None else None

    async def archive_filename_states(self, filenames: Collection[str]) -> dict[str, str]:
        """Classify archive *filenames* found in storage: "row" or "tombstone".

        "row" when some package row (any yank state) references the file,
        else "tombstone" when a tombstone names it.  Files with neither are
        left out: those are the orphans, bytes nothing in the catalog accounts
        for (DELETE once removed rows only and left them; see
        ``_remove_bundles``).
        """
        wanted = set(filenames)
        if not wanted:
            return {}
        async with get_session() as session:
            urls = (await session.execute(select(PackageRow.archive_url))).scalars().all()
            tombstoned = (
                (await session.execute(select(distinct(PackageTombstoneRow.filename))))
                .scalars()
                .all()
            )
        states = {f: "tombstone" for f in tombstoned if f in wanted}
        for url in urls:
            f = (url or "").rsplit("/", 1)[-1]
            if f in wanted:
                states[f] = "row"
        return states

    async def get_release_tags(self) -> list[dict]:
        """Distinct release tags with variant counts, most-populated first.

        The empty tag (live / untagged packages) is included as ``""``.
        """
        async with get_session() as session:
            q = (
                select(
                    PackageRow.release_tag,
                    sa_func.count(PackageRow.id).label("count"),
                )
                .group_by(PackageRow.release_tag)
                .order_by(sa_func.count(PackageRow.id).desc())
            )
            rows = (await session.execute(q)).all()
        return [{"tag": r.release_tag or "", "count": r.count} for r in rows]

    @changes_catalog
    async def delete_by_link(
        self,
        platform: str,
        link: str,
        *,
        storage_uri: str,
        deleted_by: str = "",
    ) -> list[dict]:
        """Delete all bundles matching a platform and link mode.

        Rows, archives and tombstones together, like ``delete``.  Returns one
        ``_removed_dict`` per deleted bundle.
        """
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageRow).where(
                            PackageRow.platform == platform,
                            PackageRow.link == link,
                        )
                    )
                )
                .scalars()
                .all()
            )
            return await self._remove(
                session,
                rows,
                reason=NUKE_REASON_DELETED,
                removed_by=deleted_by,
                storage_uri=storage_uri,
            )

    async def total_storage_bytes(self) -> int:
        """Return the total size_bytes across all non-yanked packages."""
        async with get_session() as session:
            result = await session.execute(
                select(sa_func.coalesce(sa_func.sum(PackageRow.size_bytes), 0)).where(
                    PackageRow.yanked.is_(False)
                )
            )
            return int(result.scalar_one())

    async def cache_stats(self) -> dict:
        """Return storage statistics: total, per-org, and package count."""
        async with get_session() as session:
            # Total non-yanked
            total_q = await session.execute(
                select(
                    sa_func.count(PackageRow.id),
                    sa_func.coalesce(sa_func.sum(PackageRow.size_bytes), 0),
                ).where(PackageRow.yanked.is_(False))
            )
            total_count, total_bytes = total_q.one()

            # Per-org breakdown
            org_q = await session.execute(
                select(
                    PackageRow.org_slug,
                    sa_func.count(PackageRow.id),
                    sa_func.coalesce(sa_func.sum(PackageRow.size_bytes), 0),
                )
                .where(PackageRow.yanked.is_(False))
                .group_by(PackageRow.org_slug)
            )
            orgs = {row[0] or "": {"count": row[1], "size_bytes": row[2]} for row in org_q.all()}

            return {
                "total_packages": int(total_count),
                "total_size_bytes": int(total_bytes),
                "orgs": orgs,
            }

    @changes_catalog
    async def gc_by_age(
        self,
        max_age_seconds: float,
        *,
        storage_uri: str,
        dry_run: bool = False,
        removed_by: str = "cache-gc",
    ) -> list[dict]:
        """Delete non-yanked, non-release packages older than *max_age_seconds*.

        See ``gc``.
        """
        return await self.gc(
            max_age_seconds=max_age_seconds,
            storage_uri=storage_uri,
            dry_run=dry_run,
            removed_by=removed_by,
        )

    @changes_catalog
    async def purge_yanked(
        self,
        *,
        older_than_days: int,
        storage_uri: str = "",
        dry_run: bool = False,
        nuked_by: str = "retention-gc",
    ) -> list[dict]:
        """Permanently remove bundles yanked longer ago than *older_than_days*.

        Deletes the ARCHIVE as well as the row, like every path through
        ``_remove_bundles`` -- a sweep that dropped only rows would leak the
        bytes forever and leave them downloadable (download_archive gates on
        the file existing and on tombstones, never on the row).

        Returns ``gc_by_age``'s dict shape plus ``yanked_at``, so callers can
        feed the org storage counters unchanged.

        Never purges:
          * ``yanked_at IS NULL`` -- either never yanked, or yanked before the
            column existed (migration 018 deliberately does not backfill, so
            historical yanks are exempt rather than instantly expired);
          * tagged releases (``release_tag != ""``) -- immutable by this
            codebase's convention, matching gc_by_age/gc_by_storage.  A yanked
            tagged release therefore never ages out; `cvcpkg nuke` is the
            explicit path for it.

        *older_than_days* <= 0 means DISABLED and returns nothing.  It does not
        mean "purge everything" -- unlike gc_by_storage(0), where 0 legitimately
        means evict everything but each coordinate's newest bundle.
        Overloading 0 here would turn a misread config into total destruction
        of every yanked bundle.
        """
        import datetime as _dt

        if older_than_days <= 0:
            return []

        cutoff = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=older_than_days)
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageRow).where(
                            PackageRow.yanked.is_(True),
                            PackageRow.yanked_at.is_not(None),
                            PackageRow.yanked_at < cutoff,
                            PackageRow.release_tag == "",
                        )
                    )
                )
                .scalars()
                .all()
            )
            purged = [{**_removed_dict(r), "yanked_at": r.yanked_at} for r in rows]
            if dry_run or not rows:
                return purged

            # Tombstone with reason="retention" -- a package that fell off the
            # schedule is effectively nuked, and a consumer that pinned it
            # should learn it was retired on a schedule, not that it never
            # existed.
            gone = await _remove_bundles(
                session,
                rows,
                reason=NUKE_REASON_RETENTION,
                removed_by=nuked_by,
                storage_uri=storage_uri,
            )
            for rec, g in zip(purged, gone, strict=True):
                rec["archive_deleted"] = g
            return purged

    @changes_catalog
    async def gc_by_storage(
        self,
        max_bytes: int,
        *,
        storage_uri: str,
        dry_run: bool = False,
        removed_by: str = "cache-gc",
    ) -> list[dict]:
        """Evict the oldest non-release packages until storage <= *max_bytes*.

        Never evicts the newest bundle of a coordinate.  See ``gc``.
        """
        return await self.gc(
            max_storage_bytes=max_bytes,
            storage_uri=storage_uri,
            dry_run=dry_run,
            removed_by=removed_by,
        )

    @changes_catalog
    async def gc_by_staleness(
        self,
        valid_chain_hashes: Collection[str],
        *,
        storage_uri: str,
        dry_run: bool = False,
        removed_by: str = "cache-gc",
    ) -> list[dict]:
        """Delete non-release packages whose recipe_version is not in *valid_chain_hashes*.

        See ``gc``.
        """
        return await self.gc(
            valid_chain_hashes=valid_chain_hashes,
            storage_uri=storage_uri,
            dry_run=dry_run,
            removed_by=removed_by,
        )

    @changes_catalog
    async def gc(
        self,
        *,
        storage_uri: str,
        max_age_seconds: float | None = None,
        max_storage_bytes: int | None = None,
        valid_chain_hashes: Collection[str] | None = None,
        dry_run: bool = False,
        removed_by: str = "cache-gc",
    ) -> list[dict]:
        """The cache GC: evict non-yanked, non-release packages by rule.

        Each rule given selects more bundles, in this order:

        * ``max_age_seconds`` -- published longer ago than this;
        * ``valid_chain_hashes`` -- a ``recipe_version`` not in the set;
        * ``max_storage_bytes`` -- oldest published first, until what is
          left (non-yanked, release-tagged included) fits.  This rule never
          takes the newest bundle (by ``version_sort_key``) left in a
          coordinate: with no release tags in use every row is "non-release",
          so without it the oldest bundles would go first even when they are
          a package's only build.

        Storage runs last so it counts the bytes the other rules already
        freed.  The selection happens in one transaction, so a *dry_run*
        returns exactly what a real run would remove, and removes nothing.
        A real run removes each selected bundle's row, archive and tombstone
        (reason ``gc``) together, like ``delete``.

        Returns one ``_removed_dict`` per selected bundle.
        """
        import datetime as _dt

        async with get_session() as session:
            live = (
                (
                    await session.execute(
                        select(PackageRow)
                        .where(PackageRow.yanked.is_(False))
                        .order_by(PackageRow.published_at.asc(), PackageRow.id.asc())
                    )
                )
                .scalars()
                .all()
            )
            selected: dict[int, PackageRow] = {}

            if max_age_seconds is not None:
                cutoff = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(seconds=max_age_seconds)
                # Compare in SQL: SQLite hands datetimes back naive.
                old_ids = set(
                    (
                        await session.execute(
                            select(PackageRow.id).where(
                                PackageRow.published_at < cutoff,
                                PackageRow.yanked.is_(False),
                                PackageRow.release_tag == "",
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for r in live:
                    if r.id in old_ids:
                        selected[r.id] = r

            if valid_chain_hashes is not None:
                valid = set(valid_chain_hashes)
                for r in live:
                    if (
                        not r.release_tag
                        and r.recipe_version
                        and r.recipe_version not in valid
                        and r.id not in selected
                    ):
                        selected[r.id] = r

            if max_storage_bytes is not None:
                left = [r for r in live if r.id not in selected]
                current = sum(r.size_bytes for r in left)
                keep = _newest_per_coordinate(left)
                for r in left:
                    if current <= max_storage_bytes:
                        break
                    if r.release_tag or r.id in keep:
                        continue
                    selected[r.id] = r
                    current -= r.size_bytes

            rows = list(selected.values())
            if dry_run:
                return [_removed_dict(r) for r in rows]
            return await self._remove(
                session,
                rows,
                reason=NUKE_REASON_GC,
                removed_by=removed_by,
                storage_uri=storage_uri,
            )


# ── DB Package Event Store (activity feed) ──────────────────────


def _like_escape(text: str) -> str:
    """*text* with LIKE's wildcards escaped (escape char: backslash)."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _event_from_row(row: PackageEventRow) -> PackageEvent:
    return PackageEvent(
        id=row.id,
        created_at=_ensure_aware(row.created_at),
        kind=row.kind,
        name=row.name,
        version=row.version,
        platform=row.platform,
        arch=row.arch,
        build_type=row.build_type,
        link=row.link,
        org_slug=row.org_slug,
        actor=row.actor,
        size_bytes=row.size_bytes or 0,
        detail=row.detail,
    )


class DbPackageEventStore:
    """Reads the ``package_events`` table the package store writes."""

    @staticmethod
    def _filtered(
        q,
        *,
        kinds: Collection[str] = (),
        name: str = "",
        org_slug: str | None = None,
        platform: str = "",
        arch: str = "",
        actor: str = "",
        exclude_orgs: Collection[str] = (),
    ):
        if kinds:
            q = q.where(PackageEventRow.kind.in_(list(kinds)))
        if name:
            q = q.where(PackageEventRow.name.ilike(f"%{_like_escape(name)}%", escape="\\"))
        if org_slug is not None:
            q = q.where(PackageEventRow.org_slug == org_slug)
        if platform:
            q = q.where(PackageEventRow.platform == platform)
        if arch:
            q = q.where(PackageEventRow.arch == arch)
        if actor:
            q = q.where(PackageEventRow.actor.ilike(f"%{_like_escape(actor)}%", escape="\\"))
        if exclude_orgs:
            q = q.where(PackageEventRow.org_slug.not_in(list(exclude_orgs)))
        return q

    async def list_events(
        self,
        *,
        kinds: Collection[str] = (),
        name: str = "",
        org_slug: str | None = None,
        platform: str = "",
        arch: str = "",
        actor: str = "",
        exclude_orgs: Collection[str] = (),
        max_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[PackageEvent], int, int]:
        """Newest-first page of events, the filtered total, and the snapshot id.

        *max_id* pins the page to events up to that id, so paging stays stable
        while new events arrive; None takes the newest id now.  *name* and
        *actor* match case-insensitive substrings; the rest match exactly.
        *exclude_orgs* drops the events of orgs the caller may not see.
        """
        filters = dict(
            kinds=kinds,
            name=name,
            org_slug=org_slug,
            platform=platform,
            arch=arch,
            actor=actor,
            exclude_orgs=exclude_orgs,
        )
        async with get_session() as session:
            if max_id is None:
                max_id = int(
                    (await session.execute(select(sa_func.max(PackageEventRow.id)))).scalar() or 0
                )
            total = int(
                (
                    await session.execute(
                        self._filtered(
                            select(sa_func.count(PackageEventRow.id)).where(
                                PackageEventRow.id <= max_id
                            ),
                            **filters,
                        )
                    )
                ).scalar()
                or 0
            )
            rows = (
                (
                    await session.execute(
                        self._filtered(
                            select(PackageEventRow).where(PackageEventRow.id <= max_id),
                            **filters,
                        )
                        .order_by(PackageEventRow.id.desc())
                        .limit(limit)
                        .offset(offset)
                    )
                )
                .scalars()
                .all()
            )
            return [_event_from_row(r) for r in rows], total, max_id

    async def since(self, after_id: int, *, limit: int = 500) -> list[PackageEvent]:
        """Events with an id above *after_id*, oldest first (the live feed)."""
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(PackageEventRow)
                        .where(PackageEventRow.id > after_id)
                        .order_by(PackageEventRow.id.asc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
            return [_event_from_row(r) for r in rows]

    async def latest_id(self) -> int:
        async with get_session() as session:
            return int(
                (await session.execute(select(sa_func.max(PackageEventRow.id)))).scalar() or 0
            )


# ── DB Organization Store ───────────────────────────────────────


class DbOrgStore:
    """Organization management backed by the ``organizations`` and ``org_members`` tables."""

    @changes_catalog
    async def create(
        self,
        *,
        slug: str,
        display_name: str,
        description: str = "",
        logo_url: str = "",
        homepage: str = "",
        is_private: bool = False,
        created_by: str,
        storage_limit_bytes: int = 10 * 1024 * 1024 * 1024,
    ) -> OrgInfo:
        async with get_session() as session:
            existing = await session.execute(
                select(OrganizationRow).where(OrganizationRow.slug == slug)
            )
            if existing.scalars().first() is not None:
                raise ValueError(f"organization '{slug}' already exists")

            row = OrganizationRow(
                slug=slug,
                display_name=display_name,
                description=description,
                logo_url=logo_url,
                homepage=homepage,
                is_private=is_private,
                created_by=created_by,
                storage_limit_bytes=storage_limit_bytes,
            )
            session.add(row)
            await session.flush()

            # Creator is automatically the owner
            member = OrgMemberRow(
                org_id=row.id,
                token_name=created_by,
                role=OrgRole.owner.value,
            )
            session.add(member)

            return self._row_to_info(row, await self._used(session, row.slug))

    async def get(self, slug: str) -> OrgInfo | None:
        async with get_session() as session:
            result = await session.execute(
                select(OrganizationRow).where(OrganizationRow.slug == slug)
            )
            row = result.scalars().first()
            if row is None:
                return None
            return self._row_to_info(row, await self._used(session, row.slug))

    async def list_orgs(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        include_private: bool = False,
        caller_token_name: str = "",
    ) -> tuple[list[OrgInfo], int]:
        async with get_session() as session:
            if include_private:
                base_filter = True  # admin: all orgs
            elif caller_token_name:
                # Public orgs + private orgs the caller is a member of.
                member_slugs = (
                    select(OrganizationRow.slug)
                    .join(OrgMemberRow, OrgMemberRow.org_id == OrganizationRow.id)
                    .where(OrgMemberRow.token_name == caller_token_name)
                )
                base_filter = or_(
                    OrganizationRow.is_private == False,  # noqa: E712
                    OrganizationRow.slug.in_(member_slugs),
                )
            else:
                base_filter = OrganizationRow.is_private == False  # noqa: E712
            count_q = select(sa_func.count(OrganizationRow.id)).where(base_filter)
            total = (await session.execute(count_q)).scalar() or 0

            q = (
                select(OrganizationRow)
                .where(base_filter)
                .order_by(OrganizationRow.display_name)
                .offset(offset)
                .limit(limit)
            )
            rows = (await session.execute(q)).scalars().all()
            used = await self._live_used(session, [r.slug for r in rows])
            return [self._row_to_info(r, used.get(r.slug, 0)) for r in rows], total

    async def member_org_slugs(self, token_name: str) -> set[str]:
        """Return the set of org slugs *token_name* is a member of."""
        if not token_name:
            return set()
        async with get_session() as session:
            q = (
                select(OrganizationRow.slug)
                .join(OrgMemberRow, OrgMemberRow.org_id == OrganizationRow.id)
                .where(OrgMemberRow.token_name == token_name)
            )
            return set((await session.execute(q)).scalars().all())

    async def private_slugs(self) -> set[str]:
        """Return the slugs of every private org."""
        async with get_session() as session:
            q = select(OrganizationRow.slug).where(OrganizationRow.is_private == True)  # noqa: E712
            return set((await session.execute(q)).scalars().all())

    @changes_catalog
    async def update(
        self,
        slug: str,
        *,
        display_name: str | None = None,
        description: str | None = None,
        logo_url: str | None = None,
        homepage: str | None = None,
        is_private: bool | None = None,
        storage_limit_bytes: int | None = None,
    ) -> OrgInfo | None:
        async with get_session() as session:
            result = await session.execute(
                select(OrganizationRow).where(OrganizationRow.slug == slug)
            )
            row = result.scalars().first()
            if row is None:
                return None
            if display_name is not None:
                row.display_name = display_name
            if description is not None:
                row.description = description
            if logo_url is not None:
                row.logo_url = logo_url
            if homepage is not None:
                row.homepage = homepage
            if is_private is not None:
                row.is_private = is_private
            if storage_limit_bytes is not None:
                row.storage_limit_bytes = storage_limit_bytes
            await session.flush()
            return self._row_to_info(row, await self._used(session, row.slug))

    async def add_member(self, slug: str, token_name: str, role: OrgRole = OrgRole.member) -> bool:
        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is None:
                raise ValueError(f"organization '{slug}' not found")

            existing = (
                (
                    await session.execute(
                        select(OrgMemberRow).where(
                            OrgMemberRow.org_id == org.id,
                            OrgMemberRow.token_name == token_name,
                        )
                    )
                )
                .scalars()
                .first()
            )
            if existing is not None:
                return False  # already a member

            session.add(
                OrgMemberRow(
                    org_id=org.id,
                    token_name=token_name,
                    role=role.value,
                )
            )
            return True

    async def remove_member(self, slug: str, token_name: str) -> bool:
        from sqlalchemy import delete as sa_delete

        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is None:
                raise ValueError(f"organization '{slug}' not found")

            # Refuse to remove the last owner: doing so would leave the org
            # unmanageable by anyone but a global super-admin, with no
            # self-service recovery. The new one-click web UI makes this easy to
            # trip, so the guard lives in the store where every path crosses it.
            target = (
                (
                    await session.execute(
                        select(OrgMemberRow).where(
                            OrgMemberRow.org_id == org.id,
                            OrgMemberRow.token_name == token_name,
                        )
                    )
                )
                .scalars()
                .first()
            )
            if target is None:
                return False
            if target.role == OrgRole.owner.value:
                owner_count = (
                    await session.execute(
                        select(sa_func.count(OrgMemberRow.id)).where(
                            OrgMemberRow.org_id == org.id,
                            OrgMemberRow.role == OrgRole.owner.value,
                        )
                    )
                ).scalar() or 0
                if owner_count <= 1:
                    raise ValueError(
                        f"cannot remove the last owner of '{slug}'; "
                        "promote another member to owner first"
                    )

            result = await session.execute(
                sa_delete(OrgMemberRow).where(
                    OrgMemberRow.org_id == org.id,
                    OrgMemberRow.token_name == token_name,
                )
            )
            return result.rowcount > 0

    async def get_members(self, slug: str) -> list[OrgMember]:
        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is None:
                return []

            result = await session.execute(
                select(OrgMemberRow)
                .where(OrgMemberRow.org_id == org.id)
                .order_by(OrgMemberRow.added_at)
            )
            return [
                OrgMember(
                    token_name=m.token_name,
                    role=OrgRole(m.role),
                    added_at=m.added_at,
                )
                for m in result.scalars().all()
            ]

    async def is_member(self, slug: str, token_name: str) -> bool:
        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is None:
                return False
            result = await session.execute(
                select(OrgMemberRow).where(
                    OrgMemberRow.org_id == org.id,
                    OrgMemberRow.token_name == token_name,
                )
            )
            return result.scalars().first() is not None

    async def is_owner(self, slug: str, token_name: str) -> bool:
        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is None:
                return False
            result = await session.execute(
                select(OrgMemberRow).where(
                    OrgMemberRow.org_id == org.id,
                    OrgMemberRow.token_name == token_name,
                    OrgMemberRow.role == OrgRole.owner.value,
                )
            )
            return result.scalars().first() is not None

    async def update_storage_used(self, slug: str, delta_bytes: int) -> None:
        """Move the legacy ``organizations.storage_used_bytes`` counter by *delta_bytes*.

        Nothing reads the counter any more (see :meth:`_live_used`).  It is
        kept up to date only so that a rollback to a release that still reads
        it finds it right; drop it, and this, in a later release.
        """
        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is not None:
                org.storage_used_bytes = max(0, org.storage_used_bytes + delta_bytes)
                await session.flush()

    async def check_storage_limit(self, slug: str, additional_bytes: int) -> bool:
        """Return True if adding additional_bytes would stay within the org's limit.

        Usage is the org's live bytes (:meth:`_live_used`): a yanked bundle no
        longer counts, as under the global cap.
        """
        async with get_session() as session:
            org = (
                (await session.execute(select(OrganizationRow).where(OrganizationRow.slug == slug)))
                .scalars()
                .first()
            )
            if org is None:
                return False
            used = await self._used(session, slug)
            return (used + additional_bytes) <= org.storage_limit_bytes

    async def storage_used(self, slug: str) -> int:
        """Bytes *slug*'s live (non-yanked) bundles take: what its cap counts."""
        async with get_session() as session:
            return await self._used(session, slug)

    @staticmethod
    async def _live_used(session, slugs: Collection[str]) -> dict[str, int]:
        """Bytes of each org's live (non-yanked) bundles, by slug; 0 is left out.

        This is what an org's cap counts, the same measure as the global cap:
        a yank frees the bundle's bytes at once and an unyank takes them back.
        It is summed from ``packages`` on each use rather than kept on the
        org's row, so no yank, unyank, delete, purge or mirror sync can leave
        it stale.  ``packages.org_slug`` is indexed.
        """
        if not slugs:
            return {}
        q = (
            select(PackageRow.org_slug, sa_func.coalesce(sa_func.sum(PackageRow.size_bytes), 0))
            .where(PackageRow.org_slug.in_(list(slugs)), PackageRow.yanked.is_(False))
            .group_by(PackageRow.org_slug)
        )
        return {slug: int(total) for slug, total in (await session.execute(q)).all()}

    @classmethod
    async def _used(cls, session, slug: str) -> int:
        return (await cls._live_used(session, [slug])).get(slug, 0)

    @staticmethod
    def _row_to_info(row: OrganizationRow, used: int) -> OrgInfo:
        return OrgInfo(
            slug=row.slug,
            display_name=row.display_name,
            description=row.description,
            logo_url=row.logo_url,
            homepage=row.homepage,
            is_private=row.is_private,
            storage_limit_bytes=row.storage_limit_bytes,
            storage_used_bytes=used,
            created_at=row.created_at,
            created_by=row.created_by,
        )


# ── DB Server Settings Store ────────────────────────────────────


class StoredSetting(NamedTuple):
    """A server-wide setting as an admin stored it."""

    value: int
    updated_at: datetime.datetime | None
    updated_by: str


class DbServerSettingsStore:
    """Server-wide settings an admin stored (``server_settings``), by key.

    Holds only what an admin stored.  A key with no row means "not set here":
    the server then uses the setting's env var or its built-in default.
    """

    async def get(self, key: str) -> int | None:
        """The stored value of *key*, or None when no admin stored one."""
        async with get_session() as session:
            row = await session.get(ServerSettingRow, key)
            return None if row is None else int(row.value)

    async def get_all(self) -> dict[str, StoredSetting]:
        """Every stored setting, by key."""
        async with get_session() as session:
            rows = (await session.execute(select(ServerSettingRow))).scalars().all()
            return {
                r.key: StoredSetting(int(r.value), _ensure_aware(r.updated_at), r.updated_by)
                for r in rows
            }

    async def set(self, key: str, value: int, actor: str) -> None:
        """Store *value* for *key*, replacing any stored value."""
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = await session.get(ServerSettingRow, key)
            if row is None:
                session.add(
                    ServerSettingRow(key=key, value=value, updated_at=now, updated_by=actor)
                )
            else:
                row.value = value
                row.updated_at = now
                row.updated_by = actor
            await session.flush()

    async def unset(self, key: str) -> bool:
        """Drop the stored value of *key*; False when there was none."""
        async with get_session() as session:
            row = await session.get(ServerSettingRow, key)
            if row is None:
                return False
            await session.delete(row)
            await session.flush()
            return True


# ── DB Download Store ───────────────────────────────────────────


class DbDownloadStore:
    """Download event tracking backed by the ``download_events`` table."""

    async def record(
        self,
        package_name: str,
        version: str,
        platform: str = "",
        *,
        arch: str = "",
        client_ip_hash: str = "",
        user_agent: str = "",
        cvcpkg_version: str = "",
        bytes_sent: int = 0,
    ) -> None:
        """Record a download event.

        ``client_ip_hash`` must already be salted+hashed by the caller —
        this store never sees a plain client address.
        """
        async with get_session() as session:
            row = DownloadEventRow(
                package_name=package_name,
                version=version,
                platform=platform,
                arch=arch,
                client_ip_hash=client_ip_hash,
                user_agent=user_agent[:255],
                cvcpkg_version=cvcpkg_version[:64],
                bytes_sent=bytes_sent,
            )
            session.add(row)

    async def get_total_downloads(self, package_name: str = "") -> int:
        """Get total download count, optionally filtered by package name."""
        async with get_session() as session:
            q = select(sa_func.count(DownloadEventRow.id))
            if package_name:
                q = q.where(DownloadEventRow.package_name == package_name)
            result = await session.execute(q)
            return result.scalar() or 0

    @staticmethod
    def _day_bucket():
        """Dialect-safe "date part of downloaded_at" expression.

        ``CAST(... AS DATE)`` is correct on PostgreSQL/MySQL but broken on
        SQLite, where DATE has NUMERIC affinity — ``CAST('2026-07-14 ...' AS
        DATE)`` yields the integer ``2026``, which then blows up SQLAlchemy's
        Date result processor.  SQLite's ``date()`` function returns the
        proper ``YYYY-MM-DD`` string instead.
        """
        from sqlalchemy import Date, cast

        from cvcpkg.server import db as _db

        dialect = ""
        if getattr(_db, "_engine", None) is not None:
            dialect = _db._engine.dialect.name
        if dialect == "sqlite":
            return sa_func.date(DownloadEventRow.downloaded_at)
        return cast(DownloadEventRow.downloaded_at, Date)

    async def get_daily_downloads(
        self,
        package_name: str = "",
        days: int = 30,
    ) -> list[dict]:
        """Get daily download counts for the last N days.

        Returns list of {"date": "YYYY-MM-DD", "count": N} dicts.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        async with get_session() as session:
            q = select(
                self._day_bucket().label("day"),
                sa_func.count(DownloadEventRow.id).label("count"),
            ).where(DownloadEventRow.downloaded_at >= cutoff)
            if package_name:
                q = q.where(DownloadEventRow.package_name == package_name)
            q = q.group_by("day").order_by("day")
            result = await session.execute(q)
            rows = result.all()

        # Fill in missing days with zero counts
        day_counts: dict[str, int] = {}
        for row in rows:
            day_str = row.day.isoformat() if hasattr(row.day, "isoformat") else str(row.day)
            day_counts[day_str] = row.count

        result_list = []
        for i in range(days):
            d = (cutoff + datetime.timedelta(days=i + 1)).date()
            ds = d.isoformat()
            result_list.append({"date": ds, "count": day_counts.get(ds, 0)})
        return result_list

    async def get_top_packages(self, days: int = 30, limit: int = 20) -> list[dict]:
        """Top downloaded packages over the last N days.

        Returns [{"name": ..., "count": N, "bytes_sent": M}, ...] ordered by
        count descending.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        async with get_session() as session:
            q = (
                select(
                    DownloadEventRow.package_name,
                    sa_func.count(DownloadEventRow.id).label("count"),
                    sa_func.coalesce(sa_func.sum(DownloadEventRow.bytes_sent), 0).label("bytes"),
                )
                .where(DownloadEventRow.downloaded_at >= cutoff)
                .group_by(DownloadEventRow.package_name)
                .order_by(sa_func.count(DownloadEventRow.id).desc())
                .limit(limit)
            )
            rows = (await session.execute(q)).all()
        return [
            {"name": r.package_name, "count": r.count, "bytes_sent": int(r.bytes or 0)}
            for r in rows
        ]

    async def get_platform_distribution(self, days: int = 30) -> list[dict]:
        """Download counts grouped by (platform, arch) over the last N days."""
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        async with get_session() as session:
            q = (
                select(
                    DownloadEventRow.platform,
                    DownloadEventRow.arch,
                    sa_func.count(DownloadEventRow.id).label("count"),
                )
                .where(DownloadEventRow.downloaded_at >= cutoff)
                .group_by(DownloadEventRow.platform, DownloadEventRow.arch)
                .order_by(sa_func.count(DownloadEventRow.id).desc())
            )
            rows = (await session.execute(q)).all()
        return [
            {"platform": r.platform or "unknown", "arch": r.arch or "", "count": r.count}
            for r in rows
        ]

    async def get_bandwidth(self, package_name: str = "", days: int = 30) -> dict:
        """Bandwidth accounting over the last N days.

        Returns {"total_bytes": N, "daily": [{"date", "bytes"}, ...]} with
        zero-filled days, oldest first.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        async with get_session() as session:
            q = select(
                self._day_bucket().label("day"),
                sa_func.coalesce(sa_func.sum(DownloadEventRow.bytes_sent), 0).label("bytes"),
            ).where(DownloadEventRow.downloaded_at >= cutoff)
            if package_name:
                q = q.where(DownloadEventRow.package_name == package_name)
            q = q.group_by("day").order_by("day")
            rows = (await session.execute(q)).all()

        day_bytes: dict[str, int] = {}
        for row in rows:
            day_str = row.day.isoformat() if hasattr(row.day, "isoformat") else str(row.day)
            day_bytes[day_str] = int(row.bytes or 0)

        daily = []
        total = 0
        for i in range(days):
            d = (cutoff + datetime.timedelta(days=i + 1)).date()
            ds = d.isoformat()
            b = day_bytes.get(ds, 0)
            total += b
            daily.append({"date": ds, "bytes": b})
        return {"total_bytes": total, "daily": daily}

    async def get_client_versions(self, days: int = 30) -> list[dict]:
        """cvcpkg client version distribution over the last N days.

        Events without a client version (browsers, curl) are aggregated
        under the empty string.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        async with get_session() as session:
            q = (
                select(
                    DownloadEventRow.cvcpkg_version,
                    sa_func.count(DownloadEventRow.id).label("count"),
                )
                .where(DownloadEventRow.downloaded_at >= cutoff)
                .group_by(DownloadEventRow.cvcpkg_version)
                .order_by(sa_func.count(DownloadEventRow.id).desc())
            )
            rows = (await session.execute(q)).all()
        return [{"version": r.cvcpkg_version or "", "count": r.count} for r in rows]


# ── Telemetry store ─────────────────────────────────────────────


class DbTelemetryStore:
    """Opt-in client telemetry backed by ``telemetry_events``.

    Aggregate-only by design: the row carries no address, hostname, or
    user identifier, so every query here is a GROUP BY over environment
    facts.
    """

    async def record(
        self,
        *,
        platform: str = "",
        arch: str = "",
        python_version: str = "",
        cvcpkg_version: str = "",
        ci: bool = False,
        tools: dict[str, str] | None = None,
    ) -> None:
        """Store one telemetry ping."""
        tools_json = json.dumps(
            {str(k)[:32]: str(v)[:64] for k, v in (tools or {}).items()},
            sort_keys=True,
        )[:2048]
        async with get_session() as session:
            session.add(
                TelemetryEventRow(
                    platform=platform[:64],
                    arch=arch[:64],
                    python_version=python_version[:64],
                    cvcpkg_version=cvcpkg_version[:64],
                    ci=bool(ci),
                    tools=tools_json,
                )
            )

    async def get_summary(self, days: int = 30) -> dict:
        """Aggregate telemetry over the last N days."""
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        async with get_session() as session:
            total = (
                await session.execute(
                    select(sa_func.count(TelemetryEventRow.id)).where(
                        TelemetryEventRow.received_at >= cutoff
                    )
                )
            ).scalar() or 0

            async def _grouped(*cols):
                q = (
                    select(*cols, sa_func.count(TelemetryEventRow.id).label("count"))
                    .where(TelemetryEventRow.received_at >= cutoff)
                    .group_by(*cols)
                    .order_by(sa_func.count(TelemetryEventRow.id).desc())
                )
                return (await session.execute(q)).all()

            plat_rows = await _grouped(TelemetryEventRow.platform, TelemetryEventRow.arch)
            py_rows = await _grouped(TelemetryEventRow.python_version)
            ver_rows = await _grouped(TelemetryEventRow.cvcpkg_version)
            ci_rows = await _grouped(TelemetryEventRow.ci)

        return {
            "total": total,
            "platforms": [
                {"platform": r.platform or "unknown", "arch": r.arch or "", "count": r.count}
                for r in plat_rows
            ],
            "python_versions": [
                {"version": r.python_version or "", "count": r.count} for r in py_rows
            ],
            "cvcpkg_versions": [
                {"version": r.cvcpkg_version or "", "count": r.count} for r in ver_rows
            ],
            "ci": [{"ci": bool(r.ci), "count": r.count} for r in ci_rows],
        }


# ── Mirror store ────────────────────────────────────────────────


class DbMirrorStore:
    """DB-backed store for registered mirror servers."""

    @staticmethod
    def _row_to_info(row: MirrorRow) -> MirrorInfo:
        return MirrorInfo(
            url=row.url,
            display_name=row.display_name,
            contact=row.contact,
            registered_at=row.registered_at,
            last_health_check=row.last_health_check,
            last_healthy_at=row.last_healthy_at,
            healthy=row.healthy,
            consecutive_failures=row.consecutive_failures,
            rejected=row.rejected,
            rejected_at=row.rejected_at,
            rejected_by=row.rejected_by,
            packages_count=row.packages_count,
        )

    async def register(
        self,
        url: str,
        display_name: str = "",
        contact: str = "",
    ) -> MirrorInfo:
        """Register a new mirror or update an existing one."""
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = (await session.execute(select(MirrorRow).where(MirrorRow.url == url))).scalar()
            if row is not None:
                # Re-registration: update metadata, clear rejection if set
                row.display_name = display_name or row.display_name
                row.contact = contact or row.contact
                row.rejected = False
                row.rejected_at = None
                row.rejected_by = ""
                row.healthy = True
                row.consecutive_failures = 0
                return self._row_to_info(row)
            row = MirrorRow(
                url=url,
                display_name=display_name,
                contact=contact,
                registered_at=now,
                healthy=True,
            )
            session.add(row)
            await session.flush()
            return self._row_to_info(row)

    async def list_healthy(self) -> list[MirrorInfo]:
        """Return all healthy, non-rejected mirrors."""
        async with get_session() as session:
            q = (
                select(MirrorRow)
                .where(MirrorRow.rejected == False)  # noqa: E712
                .where(MirrorRow.healthy == True)  # noqa: E712
                .order_by(MirrorRow.registered_at)
            )
            rows = (await session.execute(q)).scalars().all()
            return [self._row_to_info(r) for r in rows]

    async def list_all(self) -> list[MirrorInfo]:
        """Return all mirrors including rejected and unhealthy."""
        async with get_session() as session:
            rows = (
                (await session.execute(select(MirrorRow).order_by(MirrorRow.registered_at)))
                .scalars()
                .all()
            )
            return [self._row_to_info(r) for r in rows]

    async def get(self, url: str) -> MirrorInfo | None:
        """Get a single mirror by URL."""
        async with get_session() as session:
            row = (await session.execute(select(MirrorRow).where(MirrorRow.url == url))).scalar()
            return self._row_to_info(row) if row else None

    async def reject(self, url: str, actor: str) -> bool:
        """Mark a mirror as rejected. Returns True if found."""
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = (await session.execute(select(MirrorRow).where(MirrorRow.url == url))).scalar()
            if row is None:
                return False
            row.rejected = True
            row.rejected_at = now
            row.rejected_by = actor
            return True

    async def remove(self, url: str) -> bool:
        """Delete a mirror entirely. Returns True if found."""
        from sqlalchemy import delete

        async with get_session() as session:
            result = await session.execute(delete(MirrorRow).where(MirrorRow.url == url))
            return result.rowcount > 0

    async def record_health_check(self, url: str, *, healthy: bool) -> MirrorInfo | None:
        """Record a health check result. Returns updated info or None."""
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = (await session.execute(select(MirrorRow).where(MirrorRow.url == url))).scalar()
            if row is None:
                return None
            row.last_health_check = now
            if healthy:
                row.healthy = True
                row.last_healthy_at = now
                row.consecutive_failures = 0
            else:
                row.consecutive_failures += 1
                if row.consecutive_failures >= 3:
                    row.healthy = False
            return self._row_to_info(row)

    async def update_packages_count(self, url: str, count: int) -> None:
        """Update the cached package count for a mirror."""
        async with get_session() as session:
            row = (await session.execute(select(MirrorRow).where(MirrorRow.url == url))).scalar()
            if row is not None:
                row.packages_count = count


# ── DB Tag Store ────────────────────────────────────────────────


class DbTagStore:
    """CRUD for curated tag metadata backed by the ``tags`` table."""

    @staticmethod
    def _row_to_info(row: TagRow, package_count: int = 0) -> TagInfo:
        return TagInfo(
            name=row.name,
            org_slug=row.org_slug,
            display_name=row.display_name,
            description=row.description,
            logo_url=row.logo_url,
            package_count=package_count,
            created_at=row.created_at,
            updated_at=row.updated_at,
            created_by=row.created_by,
        )

    async def create(
        self,
        *,
        name: str,
        org_slug: str = "",
        display_name: str = "",
        description: str = "",
        logo_url: str = "",
        created_by: str = "",
    ) -> TagInfo:
        async with get_session() as session:
            existing = (
                await session.execute(
                    select(TagRow).where(TagRow.name == name, TagRow.org_slug == org_slug)
                )
            ).scalar()
            if existing is not None:
                raise ValueError(
                    f"tag '{org_slug}/{name}' already exists"
                    if org_slug
                    else f"tag '{name}' already exists"
                )
            row = TagRow(
                name=name,
                org_slug=org_slug,
                display_name=display_name or name,
                description=description,
                logo_url=logo_url,
                created_by=created_by,
            )
            session.add(row)
            await session.flush()
            return self._row_to_info(row)

    async def update(
        self,
        *,
        name: str,
        org_slug: str = "",
        display_name: str | None = None,
        description: str | None = None,
        logo_url: str | None = None,
    ) -> TagInfo | None:
        async with get_session() as session:
            row = (
                await session.execute(
                    select(TagRow).where(TagRow.name == name, TagRow.org_slug == org_slug)
                )
            ).scalar()
            if row is None:
                return None
            if display_name is not None:
                row.display_name = display_name
            if description is not None:
                row.description = description
            if logo_url is not None:
                row.logo_url = logo_url
            await session.flush()
            # ``updated_at`` carries a SQL-side ``onupdate=func.now()``: after the
            # UPDATE flushes, SQLAlchemy expires the attribute so it will be
            # re-fetched from the DB.  ``_row_to_info`` reads it synchronously,
            # which would trigger a lazy load outside the async greenlet and
            # raise ``MissingGreenlet`` on the aiosqlite backend.  Refresh it
            # here (inside an ``await``) so the value is loaded before we read it.
            await session.refresh(row, ["updated_at"])
            return self._row_to_info(row)

    async def ensure_tags(
        self,
        *,
        tags_csv: str,
        org_slug: str = "",
        created_by: str = "",
    ) -> None:
        """Create stub tag rows for any tags not already in the table.

        Called during publish so that ad-hoc tags are immediately
        browsable.  Admins can curate display_name / description /
        logo later.
        """
        if not tags_csv:
            return
        names = [t.strip().lower() for t in tags_csv.split(",") if t.strip()]
        if not names:
            return
        async with get_session() as session:
            for tag_name in names:
                existing = (
                    await session.execute(
                        select(TagRow).where(
                            TagRow.name == tag_name,
                            TagRow.org_slug == org_slug,
                        )
                    )
                ).scalar()
                if existing is None:
                    session.add(
                        TagRow(
                            name=tag_name,
                            org_slug=org_slug,
                            display_name=tag_name,
                            created_by=created_by,
                        )
                    )
            await session.flush()

    async def delete(self, *, name: str, org_slug: str = "") -> bool:
        from sqlalchemy import delete as sa_delete

        async with get_session() as session:
            result = await session.execute(
                sa_delete(TagRow).where(TagRow.name == name, TagRow.org_slug == org_slug)
            )
            return result.rowcount > 0

    async def get(self, *, name: str, org_slug: str = "") -> TagInfo | None:
        async with get_session() as session:
            row = (
                await session.execute(
                    select(TagRow).where(TagRow.name == name, TagRow.org_slug == org_slug)
                )
            ).scalar()
            if row is None:
                return None
            index = await self._tag_index(session, like=name)
            return self._row_to_info(row, package_count=self._count(index, row.name, row.org_slug))

    async def list_tags(
        self,
        *,
        org_slug: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[list[TagInfo], int]:
        async with get_session() as session:
            q = select(TagRow)
            count_q = select(sa_func.count(TagRow.id))
            if org_slug is not None:
                q = q.where(TagRow.org_slug == org_slug)
                count_q = count_q.where(TagRow.org_slug == org_slug)
            total = (await session.execute(count_q)).scalar() or 0
            rows = (
                (
                    await session.execute(
                        q.order_by(TagRow.org_slug, TagRow.name).offset(offset).limit(limit)
                    )
                )
                .scalars()
                .all()
            )
            if not rows:
                return [], total
            index = await self._tag_index(session)
            result = [
                self._row_to_info(row, package_count=self._count(index, row.name, row.org_slug))
                for row in rows
            ]
            return result, total

    async def list_all_tag_names(self, *, exclude_orgs: Collection[str] = ()) -> list[dict]:
        """Return one summary per tag name, with package counts.

        This collects both curated tags from the ``tags`` table *and*
        ad-hoc tags found in published packages that have no curated
        row yet, so the tag browser shows all tags in use.

        A tag used or curated in several orgs is still a single entry:
        ``package_count`` counts distinct package names carrying it in
        any org, ``orgs`` lists the orgs it appears in, and curated
        metadata comes from the global row first, then the first org
        row that sets it.  Tags and packages in *exclude_orgs* (private
        orgs the caller cannot see) are left out entirely.
        """
        hidden = set(exclude_orgs)
        async with get_session() as session:
            curated = (
                (await session.execute(select(TagRow).order_by(TagRow.org_slug, TagRow.name)))
                .scalars()
                .all()
            )
            index = await self._tag_index(session, exclude_orgs=hidden)

        merged: dict[str, dict] = {}

        def _entry(tag: str) -> dict:
            return merged.setdefault(
                tag,
                {
                    "name": tag,
                    "display_name": "",
                    "description": "",
                    "logo_url": "",
                    "package_count": 0,
                    "orgs": set(),
                },
            )

        # Ordered by org_slug, so the global ("") row is seen first and wins.
        for row in curated:
            if row.org_slug in hidden:
                continue
            e = _entry(row.name.strip().lower())
            if row.org_slug:
                e["orgs"].add(row.org_slug)
            # ensure_tags stubs set display_name = name; that is not curation.
            if not e["display_name"] and row.display_name and row.display_name != row.name:
                e["display_name"] = row.display_name
            e["description"] = e["description"] or row.description
            e["logo_url"] = e["logo_url"] or row.logo_url

        for tag, by_org in index.items():
            e = _entry(tag)
            e["orgs"].update(org for org in by_org if org)
            e["package_count"] = self._count(index, tag, "")

        return [
            {**e, "display_name": e["display_name"] or e["name"], "orgs": sorted(e["orgs"])}
            for e in sorted(merged.values(), key=lambda t: t["name"])
        ]

    @staticmethod
    async def _tag_index(
        session, *, like: str = "", exclude_orgs: Collection[str] = ()
    ) -> dict[str, dict[str, set[str]]]:
        """Map tag -> org slug -> names of non-yanked packages carrying it.

        One scan, matched in Python the way the search tag filter and the
        facets do it: whole comma-separated tokens, case-insensitively.  A
        per-tag ``ILIKE '%tag%'`` count was one query per tag (the tag page
        took a minute) and a substring match (``asset`` counted ``dataset``).
        *like* only narrows the scan for a single-tag lookup.
        """
        q = select(PackageRow.name, PackageRow.tags, PackageRow.org_slug).where(
            PackageRow.tags != "",
            PackageRow.yanked == False,  # noqa: E712
        )
        if like:
            q = q.where(PackageRow.tags.ilike(f"%{like}%"))
        if exclude_orgs:
            q = q.where(PackageRow.org_slug.notin_(list(exclude_orgs)))
        index: dict[str, dict[str, set[str]]] = {}
        for pkg_name, tags_str, org in (await session.execute(q)).all():
            for raw_tag in tags_str.split(","):
                tag = raw_tag.strip().lower()
                if tag:
                    index.setdefault(tag, {}).setdefault(org or "", set()).add(pkg_name)
        return index

    @staticmethod
    def _count(index: dict[str, dict[str, set[str]]], tag_name: str, org_slug: str) -> int:
        """Count distinct package *names* carrying *tag_name* in *org_slug*, or
        in any org when *org_slug* is empty (a global tag)."""
        by_org = index.get(tag_name.strip().lower(), {})
        if org_slug:
            return len(by_org.get(org_slug, ()))
        return len(set().union(*by_org.values()))


# ── DB Builder Store ────────────────────────────────────────────


def _builder_version(labels) -> str | None:
    """The version a builder's ``cvcpkg=<version>[@<commit>]`` label names."""
    if not isinstance(labels, list):
        return None
    for label in labels:
        if isinstance(label, str) and label.startswith("cvcpkg="):
            return label[len("cvcpkg=") :] or None
    return None


def _decode_system_stats(raw: str | None) -> BuilderSystemStats | None:
    if not raw:
        return None
    try:
        return BuilderSystemStats.model_validate_json(raw)
    except ValueError:
        return None


def _encode_system_stats(stats: BuilderSystemStats | dict | None) -> str | None:
    if stats is None:
        return None
    if isinstance(stats, dict):
        stats = BuilderSystemStats.model_validate(stats)
    return stats.model_dump_json(exclude_none=True)


class DbBuilderStore:
    """DB-backed store for registered remote build agents."""

    @staticmethod
    def _normalize_served(org_slug: str, served: list[str] | None) -> list[str]:
        """Return the served-namespace set: always contains *org_slug*, order-
        stable and de-duplicated. An empty/None *served* means "home only"."""
        from cvcpkg.orgs import served_set

        return served_set(org_slug, served)

    @classmethod
    def _decode_served(cls, row: BuilderRow) -> list[str]:
        try:
            served = json.loads(row.served_namespaces or "[]")
            if not isinstance(served, list):
                served = []
        except (json.JSONDecodeError, TypeError):
            served = []
        # Legacy rows (pre-migration) and empty sets fall back to home-only so
        # a builder always at least serves its own namespace.
        return cls._normalize_served(row.org_slug, [s for s in served if isinstance(s, str)])

    @staticmethod
    def _row_to_info(row: BuilderRow) -> BuilderInfo:
        labels_raw = row.labels or "[]"
        caps_raw = row.capabilities or "{}"
        try:
            labels = json.loads(labels_raw)
        except (json.JSONDecodeError, TypeError):
            labels = []
        try:
            capabilities = json.loads(caps_raw)
        except (json.JSONDecodeError, TypeError):
            capabilities = {}
        return BuilderInfo(
            version=_builder_version(labels),
            system=_decode_system_stats(row.system_stats),
            id=row.id,
            name=row.name,
            org_slug=row.org_slug,
            served_namespaces=DbBuilderStore._decode_served(row),
            platform=row.platform,
            arch=row.arch,
            labels=labels,
            capabilities=capabilities,
            status=row.status,
            current_jobs=row.current_jobs,
            max_jobs=row.max_jobs,
            prefer_affinity=row.prefer_affinity,
            free_disk_gb=row.free_disk_gb,
            last_heartbeat=row.last_heartbeat,
            registered_by=row.registered_by,
            created_at=row.created_at,
        )

    async def register(
        self,
        name: str,
        platform: str,
        arch: str,
        registered_by: str,
        *,
        org_slug: str = "",
        served_namespaces: list[str] | None = None,
        labels: list[str] | None = None,
        capabilities: dict | None = None,
        max_jobs: int = 1,
        prefer_affinity: bool = False,
        free_disk_gb: int | None = None,
        system: BuilderSystemStats | dict | None = None,
    ) -> BuilderInfo:
        """Register a new builder or re-register an existing one."""
        now = datetime.datetime.now(datetime.timezone.utc)
        served = self._normalize_served(org_slug, served_namespaces)
        async with get_session() as session:
            row = (
                await session.execute(
                    select(BuilderRow).where(
                        BuilderRow.name == name,
                        BuilderRow.org_slug == org_slug,
                    )
                )
            ).scalar()
            if row is not None:
                row.platform = platform
                row.arch = arch
                row.served_namespaces = json.dumps(served)
                row.labels = json.dumps(labels or [])
                row.capabilities = json.dumps(capabilities or {})
                row.max_jobs = max_jobs
                row.prefer_affinity = prefer_affinity
                # A re-registering builder that advertises nothing (older
                # agent, or --no-free-disk) clears any figure a previous
                # incarnation left: a stale number is worse than none, since
                # "unknown" fails open while a stale one can mispair.
                row.free_disk_gb = free_disk_gb
                # Same reasoning: a new incarnation's figures, or none.
                row.system_stats = _encode_system_stats(system)
                row.status = BuilderStatus.online
                row.last_heartbeat = now
                row.registered_by = registered_by
                return self._row_to_info(row)
            row = BuilderRow(
                name=name,
                org_slug=org_slug,
                served_namespaces=json.dumps(served),
                platform=platform,
                arch=arch,
                labels=json.dumps(labels or []),
                capabilities=json.dumps(capabilities or {}),
                status=BuilderStatus.online,
                current_jobs=0,
                max_jobs=max_jobs,
                prefer_affinity=prefer_affinity,
                free_disk_gb=free_disk_gb,
                system_stats=_encode_system_stats(system),
                last_heartbeat=now,
                registered_by=registered_by,
            )
            session.add(row)
            await session.flush()
            return self._row_to_info(row)

    async def get(self, builder_id: int) -> BuilderInfo | None:
        """Get a builder by ID."""
        async with get_session() as session:
            row = (
                await session.execute(select(BuilderRow).where(BuilderRow.id == builder_id))
            ).scalar()
            return self._row_to_info(row) if row else None

    async def get_by_name(self, name: str, org_slug: str = "") -> BuilderInfo | None:
        """Look up a builder by the identity ``register()`` upserts on.

        ``register`` matches on ``(name, org_slug)``, so this is what lets a
        caller be told whether a re-registration would take over somebody
        else's row instead of creating their own.
        """
        async with get_session() as session:
            row = (
                await session.execute(
                    select(BuilderRow).where(
                        BuilderRow.name == name,
                        BuilderRow.org_slug == org_slug,
                    )
                )
            ).scalar()
            return self._row_to_info(row) if row else None

    async def list_builders(
        self,
        *,
        org_slug: str | None = None,
        platform: str | None = None,
        arch: str | None = None,
        status: str | None = None,
    ) -> list[BuilderInfo]:
        """List builders with optional filters."""
        async with get_session() as session:
            q = select(BuilderRow).order_by(BuilderRow.id)
            if org_slug is not None:
                q = q.where(BuilderRow.org_slug == org_slug)
            if platform is not None:
                q = q.where(BuilderRow.platform == platform)
            if arch is not None:
                q = q.where(BuilderRow.arch == arch)
            if status is not None:
                q = q.where(BuilderRow.status == status)
            rows = (await session.execute(q)).scalars().all()
            return [self._row_to_info(r) for r in rows]

    async def update(
        self,
        builder_id: int,
        *,
        labels: list[str] | None = None,
        capabilities: dict | None = None,
        max_jobs: int | None = None,
        prefer_affinity: bool | None = None,
        served_namespaces: list[str] | None = None,
        free_disk_gb: int | None = None,
    ) -> BuilderInfo | None:
        """Update mutable fields. Returns updated info or None if not found."""
        async with get_session() as session:
            row = (
                await session.execute(select(BuilderRow).where(BuilderRow.id == builder_id))
            ).scalar()
            if row is None:
                return None
            if labels is not None:
                row.labels = json.dumps(labels)
            if capabilities is not None:
                row.capabilities = json.dumps(capabilities)
            if max_jobs is not None:
                row.max_jobs = max_jobs
            if prefer_affinity is not None:
                row.prefer_affinity = prefer_affinity
            if free_disk_gb is not None:
                row.free_disk_gb = free_disk_gb
            if served_namespaces is not None:
                # Re-anchor on the row's home org so it always stays served.
                row.served_namespaces = json.dumps(
                    self._normalize_served(row.org_slug, served_namespaces)
                )
            return self._row_to_info(row)

    async def heartbeat(
        self,
        builder_id: int,
        *,
        status: str = BuilderStatus.online,
        current_jobs: int = 0,
        reconcile: bool = False,
        free_disk_gb: int | None = None,
        system: BuilderSystemStats | dict | None = None,
    ) -> BuilderInfo | None:
        """Record a heartbeat from a builder. Returns updated info or None.

        When *reconcile* is True, ``current_jobs`` is computed from the
        actual number of dispatched/running jobs in the database rather
        than trusting the client-reported value.  This prevents the
        counter from drifting after builder restarts or lost heartbeats.

        *free_disk_gb* is the builder's freshly measured free space on its
        work volume; ``None`` leaves the stored value alone.  It has to be
        "leave alone" rather than "clear", because the scheduler itself calls
        this to bump ``current_jobs`` after a dispatch and must not wipe the
        figure it just matched against.  *system* (host CPU/memory/disk
        figures) is likewise left alone when ``None``.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = (
                await session.execute(select(BuilderRow).where(BuilderRow.id == builder_id))
            ).scalar()
            if row is None:
                return None
            row.last_heartbeat = now
            row.status = status
            if free_disk_gb is not None:
                row.free_disk_gb = free_disk_gb
            if system is not None:
                row.system_stats = _encode_system_stats(system)
            if reconcile:
                db_count = (
                    await session.execute(
                        select(sa_func.count())
                        .select_from(BuildJobRow)
                        .where(BuildJobRow.builder_id == builder_id)
                        .where(
                            BuildJobRow.status.in_(
                                [BuildJobStatus.dispatched, BuildJobStatus.running]
                            )
                        )
                    )
                ).scalar() or 0
                row.current_jobs = db_count
            else:
                row.current_jobs = current_jobs
            return self._row_to_info(row)

    async def unregister(self, builder_id: int) -> bool:
        """Remove a builder. Returns True if found and deleted."""
        from sqlalchemy import delete

        async with get_session() as session:
            result = await session.execute(delete(BuilderRow).where(BuilderRow.id == builder_id))
            return result.rowcount > 0

    async def reap_stale(self, max_age_seconds: int = 180) -> list[BuilderInfo]:
        """Mark builders as offline if their last heartbeat exceeds max_age_seconds.

        Returns the list of builders that were reaped.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
            seconds=max_age_seconds
        )
        async with get_session() as session:
            q = (
                select(BuilderRow)
                .where(BuilderRow.status != BuilderStatus.offline)
                .where(
                    or_(
                        BuilderRow.last_heartbeat < cutoff,
                        BuilderRow.last_heartbeat.is_(None),
                    )
                )
            )
            rows = (await session.execute(q)).scalars().all()
            reaped = []
            for row in rows:
                row.status = BuilderStatus.offline
                row.current_jobs = 0
                reaped.append(self._row_to_info(row))
            return reaped


# ── DB Build Job Store ──────────────────────────────────────────


class DbBuildJobStore:
    """DB-backed store for build job queue and DAG scheduling."""

    @staticmethod
    def _decode_required_caps(row: BuildJobRow) -> list[str]:
        try:
            caps = json.loads(row.required_capabilities or "[]")
        except (json.JSONDecodeError, TypeError):
            return []
        if not isinstance(caps, list):
            return []
        return [c for c in caps if isinstance(c, str)]

    @staticmethod
    def _row_to_info(row: BuildJobRow, dep_ids: list[int] | None = None) -> BuildJobInfo:
        return BuildJobInfo(
            id=row.id,
            dag_id=row.dag_id,
            org_slug=row.org_slug,
            recipe_name=row.recipe_name,
            recipe_version=row.recipe_version,
            recipe_hash=row.recipe_hash,
            platform=row.platform,
            arch=row.arch,
            config=row.config,
            link=row.link,
            required_capabilities=DbBuildJobStore._decode_required_caps(row),
            min_disk_gb=row.min_disk_gb,
            builder_id=row.builder_id,
            claimed_by=row.claimed_by or "",
            status=row.status,
            priority=row.priority,
            timeout_seconds=row.timeout_seconds,
            submitted_by=row.submitted_by,
            submitted_at=row.submitted_at,
            started_at=row.started_at,
            finished_at=row.finished_at,
            log_url=row.log_url,
            log_size_bytes=row.log_size_bytes,
            error_message=row.error_message,
            result_archive_url=row.result_archive_url,
            depends_on=dep_ids if dep_ids is not None else [],
            updated_at=_ensure_aware(row.updated_at),
        )

    async def _load_dep_ids(self, session, job_id: int) -> list[int]:
        """Load prerequisite job IDs for a given job."""
        q = select(BuildJobDepRow.depends_on_job_id).where(BuildJobDepRow.job_id == job_id)
        rows = (await session.execute(q)).scalars().all()
        return list(rows)

    async def _load_dep_ids_for(self, session, job_ids: list[int]) -> dict[int, list[int]]:
        """Prerequisite job IDs for several jobs in one query, keyed by job ID."""
        out: dict[int, list[int]] = {}
        if not job_ids:
            return out
        q = select(BuildJobDepRow.job_id, BuildJobDepRow.depends_on_job_id).where(
            BuildJobDepRow.job_id.in_(job_ids)
        )
        for job_id, dep_id in (await session.execute(q)).all():
            out.setdefault(job_id, []).append(dep_id)
        return out

    async def create(
        self,
        recipe_name: str,
        platform: str,
        arch: str,
        submitted_by: str,
        *,
        recipe_version: str = "",
        recipe_hash: str = "",
        config: str = "release",
        link: str = "shared",
        required_capabilities: list[str] | None = None,
        min_disk_gb: int | None = None,
        org_slug: str = "",
        dag_id: str | None = None,
        priority: int = 0,
        timeout_seconds: int | None = None,
        depends_on: list[int] | None = None,
    ) -> BuildJobInfo:
        """Create a new build job."""
        async with get_session() as session:
            row = BuildJobRow(
                dag_id=dag_id,
                org_slug=org_slug,
                recipe_name=recipe_name,
                recipe_version=recipe_version,
                recipe_hash=recipe_hash,
                platform=platform,
                arch=arch,
                config=config,
                link=link,
                required_capabilities=json.dumps(required_capabilities or []),
                min_disk_gb=min_disk_gb,
                status=BuildJobStatus.pending,
                priority=priority,
                timeout_seconds=timeout_seconds,
                submitted_by=submitted_by,
            )
            session.add(row)
            await session.flush()

            dep_ids = []
            if depends_on:
                for dep_id in depends_on:
                    dep_row = BuildJobDepRow(job_id=row.id, depends_on_job_id=dep_id)
                    session.add(dep_row)
                dep_ids = list(depends_on)

            return self._row_to_info(row, dep_ids)

    async def create_dag(
        self,
        jobs: list[dict],
        dag_id: str,
        submitted_by: str,
    ) -> list[BuildJobInfo]:
        """Create multiple jobs as a DAG in a single transaction.

        Each dict in *jobs* should contain keys matching
        ``BuildJobSubmitRequest`` fields.  ``depends_on`` values are
        indices (0-based) into the *jobs* list (resolved to real IDs
        after insertion).
        """
        async with get_session() as session:
            created_rows: list[BuildJobRow] = []
            idx_deps: list[list[int]] = []  # index-based deps per job

            for job in jobs:
                row = BuildJobRow(
                    dag_id=dag_id,
                    org_slug=job.get("org_slug", ""),
                    recipe_name=job["recipe_name"],
                    recipe_version=job.get("recipe_version", ""),
                    recipe_hash=job.get("recipe_hash", ""),
                    platform=job["platform"],
                    arch=job["arch"],
                    config=job.get("config", "release"),
                    link=job.get("link", "shared"),
                    required_capabilities=json.dumps(job.get("required_capabilities") or []),
                    min_disk_gb=job.get("min_disk_gb"),
                    status=BuildJobStatus.pending,
                    priority=job.get("priority", 0),
                    timeout_seconds=job.get("timeout_seconds"),
                    submitted_by=submitted_by,
                )
                session.add(row)
                created_rows.append(row)
                idx_deps.append(job.get("depends_on", []))

            await session.flush()  # assigns IDs

            # Resolve index-based deps to real IDs and insert edges.
            # Deduplicate to avoid violating the (job_id, depends_on_job_id)
            # unique constraint when callers include repeated indices.
            for i, row in enumerate(created_rows):
                seen: set[int] = set()
                for dep_idx in idx_deps[i]:
                    if 0 <= dep_idx < len(created_rows) and dep_idx not in seen:
                        seen.add(dep_idx)
                        dep_row = BuildJobDepRow(
                            job_id=row.id,
                            depends_on_job_id=created_rows[dep_idx].id,
                        )
                        session.add(dep_row)

            await session.flush()

            # Build results with dep IDs (deduplicated)
            results = []
            for i, row in enumerate(created_rows):
                real_dep_ids = list(
                    dict.fromkeys(
                        created_rows[di].id for di in idx_deps[i] if 0 <= di < len(created_rows)
                    )
                )
                results.append(self._row_to_info(row, real_dep_ids))
            return results

    async def get(self, job_id: int) -> BuildJobInfo | None:
        """Get a build job by ID."""
        async with get_session() as session:
            row = (
                await session.execute(select(BuildJobRow).where(BuildJobRow.id == job_id))
            ).scalar()
            if row is None:
                return None
            dep_ids = await self._load_dep_ids(session, job_id)
            return self._row_to_info(row, dep_ids)

    async def list_jobs(
        self,
        *,
        org_slug: str | None = None,
        dag_id: str | None = None,
        status: str | None = None,
        platform: str | None = None,
        arch: str | None = None,
        config: str | None = None,
        link: str | None = None,
        recipe_name: str | None = None,
        builder_id: int | None = None,
        limit: int = 100,
        offset: int = 0,
        visible_to: str | None = None,
    ) -> tuple[list[BuildJobInfo], int]:
        """List jobs with filters. Returns (jobs, total_count).

        When *visible_to* is not None, results are restricted to public jobs,
        jobs in public orgs, and — for a named caller — jobs in private orgs the
        caller belongs to (so the total count can't leak a private org's job
        count). None (default) means no visibility filtering (admin/internal).
        """
        async with get_session() as session:
            q = select(BuildJobRow)
            count_q = select(sa_func.count(BuildJobRow.id))
            if org_slug is not None:
                q = q.where(BuildJobRow.org_slug == org_slug)
                count_q = count_q.where(BuildJobRow.org_slug == org_slug)
            if dag_id is not None:
                if dag_id.endswith("*"):
                    # A literal LIKE pattern (not startswith's ``:p || '%'``), so
                    # postgres plans it against ix_build_jobs_dag_id_pattern; the
                    # prefix's own LIKE wildcards are escaped, so "_" is literal.
                    prefix = dag_id[:-1]
                    esc = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    q = q.where(BuildJobRow.dag_id.like(esc + "%", escape="\\"))
                    count_q = count_q.where(BuildJobRow.dag_id.like(esc + "%", escape="\\"))
                else:
                    q = q.where(BuildJobRow.dag_id == dag_id)
                    count_q = count_q.where(BuildJobRow.dag_id == dag_id)
            if status is not None:
                q = q.where(BuildJobRow.status == status)
                count_q = count_q.where(BuildJobRow.status == status)
            if platform is not None:
                q = q.where(BuildJobRow.platform == platform)
                count_q = count_q.where(BuildJobRow.platform == platform)
            if arch is not None:
                q = q.where(BuildJobRow.arch == arch)
                count_q = count_q.where(BuildJobRow.arch == arch)
            if config is not None:
                q = q.where(BuildJobRow.config == config)
                count_q = count_q.where(BuildJobRow.config == config)
            if link is not None:
                q = q.where(BuildJobRow.link == link)
                count_q = count_q.where(BuildJobRow.link == link)
            if recipe_name is not None:
                q = q.where(BuildJobRow.recipe_name == recipe_name)
                count_q = count_q.where(BuildJobRow.recipe_name == recipe_name)
            if builder_id is not None:
                q = q.where(BuildJobRow.builder_id == builder_id)
                count_q = count_q.where(BuildJobRow.builder_id == builder_id)
            if visible_to is not None:
                _vis = or_(
                    BuildJobRow.org_slug == "",
                    BuildJobRow.org_slug.in_(
                        select(OrganizationRow.slug).where(
                            OrganizationRow.is_private == False  # noqa: E712
                        )
                    ),
                )
                if visible_to:
                    _member = (
                        select(OrganizationRow.slug)
                        .join(OrgMemberRow, OrgMemberRow.org_id == OrganizationRow.id)
                        .where(OrgMemberRow.token_name == visible_to)
                    )
                    _vis = or_(_vis, BuildJobRow.org_slug.in_(_member))
                q = q.where(_vis)
                count_q = count_q.where(_vis)

            total = (await session.execute(count_q)).scalar() or 0
            q = (
                q.order_by(BuildJobRow.submitted_at.desc(), BuildJobRow.id.desc())
                .limit(limit)
                .offset(offset)
            )
            rows = (await session.execute(q)).scalars().all()
            results = []
            for row in rows:
                dep_ids = await self._load_dep_ids(session, row.id)
                results.append(self._row_to_info(row, dep_ids))
            return results, total

    async def cancel(self, job_id: int, *, force: bool = False) -> BuildJobInfo | None:
        """Cancel a job. Returns updated info or None.

        Without *force*, only pending/dispatched jobs transition to
        cancelled (running jobs are left untouched — this is the safe
        default that avoids racing with an in-flight builder).

        With *force=True*, dispatched/running jobs are also cancelled
        (and ``finished_at`` set). This is the recovery path when a
        builder has died or is stuck and no completion is coming.
        Callers using force=True should typically also invoke
        :meth:`cancel_downstream` to propagate the cancellation.

        The row comes back whether or not this call changed it; use
        :meth:`cancel_and_report` to tell a fresh cancel from a no-op.
        """
        info, _changed = await self.cancel_and_report(job_id, force=force)
        return info

    async def cancel_and_report(
        self, job_id: int, *, force: bool = False
    ) -> tuple[BuildJobInfo | None, bool]:
        """Cancel a job and say whether *this* call cancelled it.

        Returns ``(info, changed)``: *info* is the job as it stands (None if
        it does not exist) and *changed* is True only when this call moved it
        to cancelled.  A job that was already cancelled comes back with
        ``status == "cancelled"`` and ``changed == False`` -- the case the
        cancel endpoint must not answer with a second audit entry, webhook
        and ``job.cancel`` push.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        allowed = [BuildJobStatus.pending, BuildJobStatus.dispatched]
        if force:
            allowed.append(BuildJobStatus.running)
        async with get_session() as session:
            # One conditional UPDATE, like claim() and _finish(): reading the
            # row and then writing it let a complete that committed in between
            # be overwritten -- a succeeded job flipped to cancelled, and the
            # force path then cascade-cancelled its dependents.
            result = await session.execute(
                update(BuildJobRow)
                .where(BuildJobRow.id == job_id, BuildJobRow.status.in_(allowed))
                .values(status=BuildJobStatus.cancelled, finished_at=now)
                .execution_options(synchronize_session=False)
            )
            row = (
                await session.execute(
                    select(BuildJobRow)
                    .where(BuildJobRow.id == job_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar()
            if row is None:
                return None, False
            if result.rowcount == 0:
                return self._row_to_info(row), False
            builder_id = row.builder_id
            if force and builder_id is not None:
                # Reconcile builder's current_jobs from actual DB state
                active = (
                    await session.execute(
                        select(sa_func.count())
                        .select_from(BuildJobRow)
                        .where(BuildJobRow.builder_id == builder_id)
                        .where(BuildJobRow.id != job_id)
                        .where(
                            BuildJobRow.status.in_(
                                [BuildJobStatus.dispatched, BuildJobStatus.running]
                            )
                        )
                    )
                ).scalar() or 0
                builder_row = (
                    await session.execute(select(BuilderRow).where(BuilderRow.id == builder_id))
                ).scalar()
                if builder_row is not None:
                    builder_row.current_jobs = active
            dep_ids = await self._load_dep_ids(session, job_id)
            return self._row_to_info(row, dep_ids), True

    async def changed_since(
        self, since: datetime.datetime, *, limit: int = 500
    ) -> list[BuildJobInfo]:
        """Jobs whose row changed at or after *since*, oldest change first.

        Backs the live builds feed.  Dependency ids are left out (each would
        cost a query per job); the pages read them from the job itself.
        """
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(BuildJobRow)
                        .where(BuildJobRow.updated_at >= since)
                        .order_by(BuildJobRow.updated_at.asc(), BuildJobRow.id.asc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
            return [self._row_to_info(r) for r in rows]

    async def latest_update(self) -> datetime.datetime | None:
        """The newest ``updated_at`` in the queue, or None when it is empty."""
        async with get_session() as session:
            newest = (await session.execute(select(sa_func.max(BuildJobRow.updated_at)))).scalar()
        return _ensure_aware(newest)

    async def list_active_by_builder(self, builder_id: int) -> list[BuildJobInfo]:
        """Return jobs currently assigned to a builder in dispatched or running state."""
        async with get_session() as session:
            q = (
                select(BuildJobRow)
                .where(BuildJobRow.builder_id == builder_id)
                .where(BuildJobRow.status.in_([BuildJobStatus.dispatched, BuildJobStatus.running]))
            )
            rows = (await session.execute(q)).scalars().all()
            results = []
            for row in rows:
                dep_ids = await self._load_dep_ids(session, row.id)
                results.append(self._row_to_info(row, dep_ids))
            return results

    # ── Conditional state transitions ──────────────────────────────
    #
    # Every status change below is ONE conditional UPDATE whose WHERE clause
    # carries the state the change is allowed from -- the shape claim(),
    # _finish(), cancel() and reap_timed_out() already use.  Reading the row
    # and then writing it let a concurrent writer that committed in between
    # be silently overwritten: a cancel landing inside dispatch() came back
    # as "dispatched" (and was then claimed and built), and a claim landing
    # inside pause() came back as "paused" while the builder was building it
    # (resume then dispatched a second copy).  With the predicate in the
    # UPDATE the database decides: on Postgres (READ COMMITTED) the UPDATE
    # waits on the competing writer's row lock and re-checks the predicate
    # against the committed row; on SQLite the write lock serializes the two.

    async def _transition(
        self,
        job_id: int,
        from_statuses: tuple[BuildJobStatus, ...],
        values: dict,
    ) -> tuple[BuildJobInfo | None, bool]:
        """Apply *values* to one job only while its status is in *from_statuses*.

        Returns ``(info, changed)``: the job as it stands after the attempt
        (None when it does not exist) and whether this call changed it.
        """
        async with get_session() as session:
            result = await session.execute(
                update(BuildJobRow)
                .where(BuildJobRow.id == job_id, BuildJobRow.status.in_(from_statuses))
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            # populate_existing: the UPDATE bypassed the ORM, so refresh the
            # identity-mapped instance rather than reading back stale values.
            row = (
                await session.execute(
                    select(BuildJobRow)
                    .where(BuildJobRow.id == job_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar()
            if row is None:
                return None, False
            dep_ids = await self._load_dep_ids(session, job_id)
            return self._row_to_info(row, dep_ids), result.rowcount == 1

    @staticmethod
    def _dag_predicate(dag_id: str, *, allow_prefix: bool = False):
        """WHERE clause selecting a DAG's jobs (``prefix*`` when *allow_prefix*)."""
        if allow_prefix and dag_id.endswith("*"):
            # escape LIKE metacharacters in the fixed prefix, then match.
            prefix = dag_id[:-1].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            return BuildJobRow.dag_id.like(prefix + "%", escape="\\")
        return BuildJobRow.dag_id == dag_id

    async def _transition_dag(
        self,
        dag_pred,
        from_statuses: tuple[BuildJobStatus, ...],
        values: dict,
    ) -> int:
        """Apply *values* to every job matching *dag_pred* whose status is in
        *from_statuses*, in one UPDATE.  Returns how many jobs changed."""
        async with get_session() as session:
            result = await session.execute(
                update(BuildJobRow)
                .where(dag_pred, BuildJobRow.status.in_(from_statuses))
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            return result.rowcount or 0

    async def cancel_dag(self, dag_id: str) -> int:
        """Cancel all pending/dispatched jobs in a DAG. Returns count cancelled.

        A trailing ``*`` makes it a prefix match, e.g. ``cancel_dag("pr-288-*")``
        cancels every sub-DAG of a PR run -- submit-dag splits one logical DAG
        into ``<base>-<platform>-<arch>-<config>-<link>`` sub-DAGs, and a
        superseded CI run leaves several such orphans behind.

        A job a builder claims while this runs stays running: the status
        predicate is part of the UPDATE, not a separate read.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        return await self._transition_dag(
            self._dag_predicate(dag_id, allow_prefix=True),
            (BuildJobStatus.pending, BuildJobStatus.dispatched),
            {"status": BuildJobStatus.cancelled, "finished_at": now},
        )

    async def pause(self, job_id: int) -> BuildJobInfo | None:
        """Pause a pending or dispatched job. Returns the job as it stands, or None.

        A job claimed (now running) or finished while this runs is left
        alone and comes back with that status.
        """
        info, _changed = await self.pause_and_report(job_id)
        return info

    async def pause_and_report(self, job_id: int) -> tuple[BuildJobInfo | None, bool]:
        """:meth:`pause`, also saying whether this call paused the job."""
        return await self._transition(
            job_id,
            (BuildJobStatus.pending, BuildJobStatus.dispatched),
            {"status": BuildJobStatus.paused},
        )

    async def resume(self, job_id: int) -> BuildJobInfo | None:
        """Resume a paused job back to pending. Returns the job as it stands, or None.

        Only a job that is still paused moves: one cancelled while this runs
        stays cancelled.
        """
        info, _changed = await self.resume_and_report(job_id)
        return info

    async def resume_and_report(self, job_id: int) -> tuple[BuildJobInfo | None, bool]:
        """:meth:`resume`, also saying whether this call resumed the job."""
        return await self._transition(
            job_id, (BuildJobStatus.paused,), {"status": BuildJobStatus.pending}
        )

    async def pause_dag(self, dag_id: str) -> int:
        """Pause all pending/dispatched jobs in a DAG. Returns count paused."""
        return await self._transition_dag(
            self._dag_predicate(dag_id),
            (BuildJobStatus.pending, BuildJobStatus.dispatched),
            {"status": BuildJobStatus.paused},
        )

    async def resume_dag(self, dag_id: str) -> int:
        """Resume all paused jobs in a DAG back to pending. Returns count resumed."""
        return await self._transition_dag(
            self._dag_predicate(dag_id),
            (BuildJobStatus.paused,),
            {"status": BuildJobStatus.pending},
        )

    _TERMINAL_STATUSES = frozenset(
        {
            BuildJobStatus.succeeded,
            BuildJobStatus.failed,
            BuildJobStatus.cancelled,
            BuildJobStatus.timed_out,
            BuildJobStatus.unschedulable,
        }
    )

    async def is_dag_complete(self, dag_id: str) -> bool | None:
        """Return True if every job in the DAG is in a terminal state.

        Returns None if the DAG has no jobs.
        """
        async with get_session() as session:
            rows = (
                (
                    await session.execute(
                        select(BuildJobRow.status).where(BuildJobRow.dag_id == dag_id)
                    )
                )
                .scalars()
                .all()
            )
            if not rows:
                return None
            return all(s in self._TERMINAL_STATUSES for s in rows)

    async def dag_summary(self, dag_id: str) -> dict:
        """Return a status summary dict for a DAG."""
        async with get_session() as session:
            rows = (
                (await session.execute(select(BuildJobRow).where(BuildJobRow.dag_id == dag_id)))
                .scalars()
                .all()
            )
            total = len(rows)
            succeeded = sum(1 for r in rows if r.status == BuildJobStatus.succeeded)
            failed = sum(1 for r in rows if r.status == BuildJobStatus.failed)
            unschedulable = sum(1 for r in rows if r.status == BuildJobStatus.unschedulable)
            return {
                "dag_id": dag_id,
                "total": total,
                "succeeded": succeeded,
                "failed": failed,
                "unschedulable": unschedulable,
            }

    async def claim(
        self,
        job_id: int,
        builder_id: int | None,
        *,
        claimant: str = "",
    ) -> BuildJobInfo | None:
        """A worker claims a pending or dispatched job → running.

        *builder_id* is None for an unregistered worker (a platform with no
        persistent builder draining its own queue); *claimant* then records
        who is building it so the job is still attributable.

        The transition is a single conditional UPDATE, with the
        pending/dispatched predicate in the WHERE clause.  When two workers
        race for the same job the database serializes them: exactly one UPDATE
        matches a row, and the loser matches zero and raises
        BuildJobAlreadyClaimedError.

        Reading the row and then writing it -- the previous shape -- let both
        workers observe 'dispatched' and both write 'running'.  Worse, the old
        code *returned the job info* to a worker that had not won, so the loser
        went on to build a variant another worker was already building.  That
        produced duplicate concurrent builds of one variant whose publishes
        then collided, and (because the builder swallowed publish errors) two
        jobs that both reported success while nothing reached the catalog.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            result = await session.execute(
                update(BuildJobRow)
                .where(
                    BuildJobRow.id == job_id,
                    BuildJobRow.status.in_((BuildJobStatus.pending, BuildJobStatus.dispatched)),
                )
                .values(
                    status=BuildJobStatus.running,
                    builder_id=builder_id,
                    claimed_by=claimant,
                    started_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount == 0:
                # Nothing matched.  Distinguish *why*, because the two cases
                # mean opposite things to a worker.
                row = (
                    await session.execute(select(BuildJobRow).where(BuildJobRow.id == job_id))
                ).scalar()
                if row is None:
                    return None
                if row.status == BuildJobStatus.running:
                    # Somebody is building it right now.  Refuse: handing the
                    # row back is what let a second worker build the same
                    # variant.
                    raise BuildJobAlreadyClaimedError(
                        job_id, holder=row.claimed_by or "", builder_id=row.builder_id
                    )
                # Terminal or paused: not claimable, but nobody is building it
                # either.  Hand the row back so the caller can see why
                # (cancelled, already succeeded, ...) -- long-standing
                # behaviour that callers rely on to skip the job quietly.
                dep_ids = await self._load_dep_ids(session, job_id)
                return self._row_to_info(row, dep_ids)
            # populate_existing: the UPDATE bypassed the ORM, so refresh the
            # identity-mapped instance rather than reading back stale values.
            row = (
                await session.execute(
                    select(BuildJobRow)
                    .where(BuildJobRow.id == job_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar()
            dep_ids = await self._load_dep_ids(session, job_id)
            return self._row_to_info(row, dep_ids)

    # The states a job can be completed or failed from: dispatched to a
    # builder, or claimed and running.  The same set list_active_by_builder
    # and the builder's current_jobs reconciliation count as "active".
    # ``dispatched`` has to be here because the scheduler fails the
    # dispatched-but-unclaimed jobs of a builder that went offline.
    _FINISHABLE_STATUSES = (BuildJobStatus.dispatched, BuildJobStatus.running)

    async def complete(
        self,
        job_id: int,
        *,
        result_archive_url: str = "",
        builder_id: int | None = None,
        claimant: str = "",
    ) -> BuildJobInfo | None:
        """Mark an active job as succeeded and reconcile builder job count.

        Returns None if the job does not exist.  Raises
        BuildJobNotActiveError -- leaving the row untouched -- if the job is
        not dispatched or running; see :meth:`_finish`.  *builder_id* /
        *claimant* name the reporter; when given, the report only lands while
        that worker still holds the job (BuildJobNotHeldError otherwise).
        """
        values: dict = {"error_message": ""}
        if result_archive_url:
            values["result_archive_url"] = result_archive_url
        return await self._finish(
            job_id, BuildJobStatus.succeeded, values, builder_id=builder_id, claimant=claimant
        )

    async def fail(
        self,
        job_id: int,
        *,
        error_message: str = "",
        builder_id: int | None = None,
        claimant: str = "",
    ) -> BuildJobInfo | None:
        """Mark an active job as failed and reconcile builder job count.

        Returns None if the job does not exist.  Raises
        BuildJobNotActiveError -- leaving the row untouched -- if the job is
        not dispatched or running; see :meth:`_finish`.  The caller cascades
        to dependents (:meth:`cancel_downstream`) only after a fail that
        actually landed.  *builder_id* / *claimant* as for :meth:`complete`.
        """
        values: dict = {}
        if error_message:
            values["error_message"] = error_message
        return await self._finish(
            job_id, BuildJobStatus.failed, values, builder_id=builder_id, claimant=claimant
        )

    async def _finish(
        self,
        job_id: int,
        status: BuildJobStatus,
        values: dict,
        *,
        builder_id: int | None = None,
        claimant: str = "",
    ) -> BuildJobInfo | None:
        """Move an active job to the terminal *status*, once.

        The transition is a single conditional UPDATE with the active-state
        predicate in the WHERE clause -- the same shape as :meth:`claim` --
        so two reports racing for one job are serialized by the database and
        exactly one of them lands.

        Previously this read the row and overwrote its status whatever it
        was, so the last report won.  A job that ran twice (two copies on one
        builder, see the builder's in-flight dedupe) had its outcome decided
        by whichever copy reported last, and a late ``fail`` on a job that had
        already succeeded flipped it to failed -- whose caller then
        cascade-cancelled the dependents.  A complete arriving after a
        timeout, a force-cancel or the reaper's fail likewise resurrected a
        job whose dependents had already been cancelled.

        A refused report raises BuildJobNotActiveError carrying the job as it
        stands; ``is_repeat`` on it tells a harmless repeat of the same
        outcome from a conflicting one.

        *builder_id* (or, failing that, *claimant*) names the reporter.  When
        given, the holder is part of the same WHERE clause, so a report from a
        worker that no longer holds the job -- one whose attempt was paused,
        resumed and re-dispatched elsewhere -- cannot finish the next
        attempt; it raises BuildJobNotHeldError.  Callers that name no
        reporter (older builders, the scheduler's offline reaper) are checked
        on status alone, as before.

        A job whose holder no longer exists has no holder to compare with:
        deleting a builder (``DELETE /v1/builders/{id}``) while it is building
        sets the job's builder_id to NULL (the foreign key is ON DELETE SET
        NULL).  That builder's report still names its old id, and refusing it
        would leave the job running until the build timeout reaps it -- so a
        report naming a builder lands on such an orphan, as it did before the
        holder check existed.  If that claim also recorded a claimant, the
        report has to name the same one.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        claimant = (claimant or "").strip()
        where = [BuildJobRow.id == job_id, BuildJobRow.status.in_(self._FINISHABLE_STATUSES)]
        if builder_id is not None:
            where.append(
                or_(
                    BuildJobRow.builder_id == builder_id,
                    # Orphaned by an admin deleting the holder mid-job.
                    and_(BuildJobRow.builder_id.is_(None), BuildJobRow.claimed_by == claimant),
                )
            )
        elif claimant:
            where.append(BuildJobRow.claimed_by == claimant)
        async with get_session() as session:
            result = await session.execute(
                update(BuildJobRow)
                .where(*where)
                .values(status=status, finished_at=now, **values)
                .execution_options(synchronize_session=False)
            )
            # populate_existing: the UPDATE bypassed the ORM, so refresh the
            # identity-mapped instance rather than reading back stale values.
            row = (
                await session.execute(
                    select(BuildJobRow)
                    .where(BuildJobRow.id == job_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar()
            if row is None:
                return None
            dep_ids = await self._load_dep_ids(session, job_id)
            if result.rowcount == 0:
                info = self._row_to_info(row, dep_ids)
                named_reporter = builder_id is not None or bool(claimant)
                if named_reporter and row.status in self._FINISHABLE_STATUSES:
                    # Still active, so the status was not what stopped it:
                    # the job is held by someone other than the reporter.
                    holder = (
                        f"builder #{row.builder_id}"
                        if row.builder_id is not None
                        else (row.claimed_by or "")
                    )
                    reporter = f"builder #{builder_id}" if builder_id is not None else claimant
                    raise BuildJobNotHeldError(
                        job_id,
                        status=row.status,
                        attempted=status,
                        holder=holder,
                        reporter=reporter,
                        info=info,
                    )
                raise BuildJobNotActiveError(job_id, status=row.status, attempted=status, info=info)
            # Reconcile builder's current_jobs from actual DB state
            holder_id = row.builder_id
            if holder_id is not None:
                active = (
                    await session.execute(
                        select(sa_func.count())
                        .select_from(BuildJobRow)
                        .where(BuildJobRow.builder_id == holder_id)
                        .where(BuildJobRow.status.in_(self._FINISHABLE_STATUSES))
                    )
                ).scalar() or 0
                builder_row = (
                    await session.execute(select(BuilderRow).where(BuilderRow.id == holder_id))
                ).scalar()
                if builder_row is not None:
                    builder_row.current_jobs = active
            return self._row_to_info(row, dep_ids)

    async def find_ready_jobs(self) -> list[BuildJobInfo]:
        """Find pending jobs whose dependencies are all succeeded.

        Returns jobs ordered by priority (desc) then id (asc).
        """
        async with get_session() as session:
            # A pending job is blocked while any job it depends on has not
            # succeeded.  NOT EXISTS correlated on the pending job, so postgres
            # looks up only that job's edges (ix_build_job_deps_job_id).  This was
            # a NOT IN over every unmet edge in the table, which joined all of
            # build_job_deps (~40k rows on cvcpkg.org) against build_jobs on
            # every scheduler tick, i.e. every 5 s.
            dep_job = aliased(BuildJobRow)
            unmet = (
                select(BuildJobDepRow.job_id)
                .join(dep_job, dep_job.id == BuildJobDepRow.depends_on_job_id)
                .where(BuildJobDepRow.job_id == BuildJobRow.id)
                .where(dep_job.status != BuildJobStatus.succeeded)
            )
            q = (
                select(BuildJobRow)
                .where(BuildJobRow.status == BuildJobStatus.pending)
                .where(~unmet.exists())
                .order_by(BuildJobRow.priority.desc(), BuildJobRow.id)
            )
            rows = (await session.execute(q)).scalars().all()
            dep_ids = await self._load_dep_ids_for(session, [row.id for row in rows])
            return [self._row_to_info(row, dep_ids.get(row.id, [])) for row in rows]

    async def dispatch(self, job_id: int, builder_id: int) -> BuildJobInfo | None:
        """Mark a pending job as dispatched to *builder_id*.

        Returns the dispatched job, or None when nothing was dispatched: the
        job does not exist, or it is no longer pending (cancelled, paused or
        claimed since the scheduler listed it).  The caller must then neither
        push ``job.dispatch`` to the builder nor count the job against it.

        One conditional UPDATE (see :meth:`_transition`): reading the row and
        then writing it brought a job cancelled in between back to life as
        "dispatched", and the builder then claimed and built it.
        """
        info, changed = await self._transition(
            job_id,
            (BuildJobStatus.pending,),
            {"status": BuildJobStatus.dispatched, "builder_id": builder_id},
        )
        return info if changed else None

    async def reap_timed_out(self, default_timeout: int = 86400) -> list[BuildJobInfo]:
        """Mark running jobs that exceed their timeout as timed_out.

        Uses per-job ``timeout_seconds`` if set, otherwise *default_timeout*.

        The reference time is ``started_at`` when set, else ``submitted_at``.
        A ``running`` row is *supposed* to have ``started_at``, but a builder
        that abandons a job (crashed, killed mid-build, or a claim that set
        the status without a start timestamp) can leave one with
        ``started_at IS NULL``.  The old query excluded those, so such rows
        stayed ``running`` forever — and because the heartbeat reconciles a
        builder's ``current_jobs`` from its running jobs, two stuck rows
        pinned a max-jobs=2 builder at capacity and it silently stopped
        taking work (this wedged both openbsd builders).  Falling back to
        ``submitted_at`` (always set, and old for a genuinely stuck row)
        lets the reaper clear them.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            q = select(BuildJobRow).where(BuildJobRow.status == BuildJobStatus.running)
            rows = (await session.execute(q)).scalars().all()
            reaped = []
            for row in rows:
                timeout = row.timeout_seconds or default_timeout
                started = row.started_at or row.submitted_at
                if started is None:
                    continue
                # SQLite returns naive datetimes; ensure UTC-aware
                if started.tzinfo is None:
                    started = started.replace(tzinfo=datetime.timezone.utc)
                deadline = started + datetime.timedelta(seconds=timeout)
                if now <= deadline:
                    continue
                # Conditional on still running, like claim() and _finish(): a
                # complete or fail that committed after the SELECT above wins,
                # and the job is not reported, so the caller cascades nothing.
                # An unconditional write here turned a just-succeeded job into
                # timed_out and cancelled everything downstream of it.
                result = await session.execute(
                    update(BuildJobRow)
                    .where(
                        BuildJobRow.id == row.id,
                        BuildJobRow.status == BuildJobStatus.running,
                    )
                    .values(
                        status=BuildJobStatus.timed_out,
                        finished_at=now,
                        error_message=f"exceeded {timeout}s timeout",
                    )
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount == 0:
                    continue
                fresh = (
                    await session.execute(
                        select(BuildJobRow)
                        .where(BuildJobRow.id == row.id)
                        .execution_options(populate_existing=True)
                    )
                ).scalar()
                dep_ids = await self._load_dep_ids(session, row.id)
                reaped.append(self._row_to_info(fresh, dep_ids))
            return reaped

    async def reap_unschedulable(
        self,
        schedulable_targets: set[tuple[str, str]],
        schedulable_platforms: set[str],
        *,
        min_age_seconds: int,
        builder_offers: list[tuple[set[tuple[str, str]], set[str], set[str]]] | None = None,
    ) -> list[BuildJobInfo]:
        """Mark long-pending jobs that no registered builder can serve.

        A job is *unschedulable* when its (platform, arch) is covered by no
        registered builder — neither by an exact ``platform``/``arch`` match
        nor by a platform-only cross-build capability — and it has been
        pending for at least *min_age_seconds*.  Such jobs would otherwise
        sit in ``pending`` forever, since no builder will ever claim them.

        ``schedulable_targets`` is the set of exact ``(platform, arch)``
        pairs a registered builder advertises; ``schedulable_platforms`` is
        the set of platforms advertised by legacy platform-only cross-build
        targets (any arch).  Both are derived purely from builders
        registered with this server — the server has no other notion of
        what can be built.

        A job with ``required_capabilities`` additionally needs a single
        builder that covers its target AND advertises every required
        capability; target coverage and the capability may not be pieced
        together from different builders.  ``builder_offers`` carries the
        per-builder view needed for that joint check — one
        ``(targets, platforms, capabilities)`` triple per registered builder.
        When it is ``None`` (legacy callers), capability requirements are
        not evaluated and only target coverage is checked.

        A job's ``min_disk_gb`` is deliberately NOT part of this check, even
        though it gates dispatch the same way a capability does.  A capability
        is a property of the host and does not come back; free disk is
        transient — the builder's own GC sweep, or a neighbouring job
        finishing, can make an "impossible" job possible minutes later.
        Reaping on it would cancel the job's whole downstream dependency chain
        because the fleet was momentarily full.  Such a job stays ``pending``;
        ``builds submit-dag`` is where an operator is told up front that no
        builder has the space.

        Returns the jobs that were reaped so the caller can cancel their
        downstream dependents and emit events.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        cutoff = now - datetime.timedelta(seconds=min_age_seconds)
        async with get_session() as session:
            q = select(BuildJobRow).where(
                BuildJobRow.status == BuildJobStatus.pending,
                BuildJobRow.submitted_at.isnot(None),
            )
            rows = (await session.execute(q)).scalars().all()
            reaped: list[BuildJobInfo] = []
            for row in rows:
                submitted = row.submitted_at
                # SQLite returns naive datetimes; ensure UTC-aware
                if submitted.tzinfo is None:
                    submitted = submitted.replace(tzinfo=datetime.timezone.utc)
                if submitted > cutoff:
                    continue  # still within the grace period
                required_caps = set(self._decode_required_caps(row))
                if required_caps and builder_offers is not None:
                    # Joint check: one builder must cover the target AND all
                    # required capabilities.
                    if any(
                        required_caps <= caps and self._offer_covers_target(row, targets, platforms)
                        for targets, platforms, caps in builder_offers
                    ):
                        continue
                    fresh = await self._reap_pending_as_unschedulable(
                        session,
                        row.id,
                        now,
                        f"no registered builder for {row.platform}/{row.arch} "
                        f"with capability {', '.join(sorted(required_caps))}",
                    )
                    if fresh is not None:
                        reaped.append(fresh)
                    continue
                if row.platform == "any":
                    # A platform-independent (noarch) job is built on the
                    # reference build platform (it needs that host's interpreter/
                    # toolchain), so it is schedulable iff a builder for that
                    # target is registered -- never reap it merely for lacking an
                    # ("any", "noarch") builder (no builder registers as that),
                    # but DO reap it when nothing can actually build it.
                    from cvcpkg.platform import noarch_build_target

                    if noarch_build_target() in schedulable_targets:
                        continue
                if (row.platform, row.arch) in schedulable_targets:
                    continue
                if row.platform in schedulable_platforms:
                    continue
                fresh = await self._reap_pending_as_unschedulable(
                    session,
                    row.id,
                    now,
                    f"no registered builder for {row.platform}/{row.arch}",
                )
                if fresh is not None:
                    reaped.append(fresh)
            return reaped

    async def _reap_pending_as_unschedulable(
        self, session, job_id: int, now: datetime.datetime, reason: str
    ) -> BuildJobInfo | None:
        """Mark one job unschedulable only if it is STILL pending.

        Conditional, like reap_timed_out(): a job that was dispatched,
        claimed, paused or cancelled after the reaper's listing keeps that
        state and is not reported, so the caller cascades nothing for it.
        Writing the listed row unconditionally turned a job a just-registered
        builder had claimed into "unschedulable" and cancelled everything
        downstream of it.
        """
        result = await session.execute(
            update(BuildJobRow)
            .where(BuildJobRow.id == job_id, BuildJobRow.status == BuildJobStatus.pending)
            .values(
                status=BuildJobStatus.unschedulable,
                finished_at=now,
                error_message=reason,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 0:
            return None
        fresh = (
            await session.execute(
                select(BuildJobRow)
                .where(BuildJobRow.id == job_id)
                .execution_options(populate_existing=True)
            )
        ).scalar()
        dep_ids = await self._load_dep_ids(session, job_id)
        return self._row_to_info(fresh, dep_ids)

    @staticmethod
    def _offer_covers_target(
        row: BuildJobRow,
        targets: set[tuple[str, str]],
        platforms: set[str],
    ) -> bool:
        """True when one builder's offered targets cover *row*'s target.

        Mirrors the target matching in ``reap_unschedulable``'s legacy path
        (exact pair, legacy platform-only cross target, noarch build target)
        but scoped to a single builder so it can be combined with that same
        builder's capability set.
        """
        if row.platform == "any":
            from cvcpkg.platform import noarch_build_target

            return noarch_build_target() in targets
        if (row.platform, row.arch) in targets:
            return True
        return row.platform in platforms

    async def cancel_downstream(self, failed_job_id: int) -> int:
        """Cancel all pending/dispatched jobs that depend (transitively) on a failed job.

        Returns count of cancelled jobs.

        The dependency graph is walked first (reads only) and the dependents
        are then cancelled in ONE conditional UPDATE: a dependent that a
        worker claimed (or that finished) after the walk started keeps its
        state.  Reading each row and then writing it let a concurrent claim be
        overwritten to "cancelled" while the worker was building it; one
        statement also takes the row locks in a single pass rather than one
        per dependent, so two cascades over shared dependents cannot lock
        them in opposite orders.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            # BFS over the dependency edges.  Every dependent is visited
            # whatever its status: a job that already left "pending" still has
            # dependents of its own that can no longer run.
            to_visit = [failed_job_id]
            visited: set[int] = set()
            downstream: set[int] = set()
            while to_visit:
                current_id = to_visit.pop(0)
                if current_id in visited:
                    continue
                visited.add(current_id)
                q = select(BuildJobDepRow.job_id).where(
                    BuildJobDepRow.depends_on_job_id == current_id
                )
                for ds_id in (await session.execute(q)).scalars().all():
                    if ds_id not in visited:
                        downstream.add(ds_id)
                        to_visit.append(ds_id)
            downstream.discard(failed_job_id)
            if not downstream:
                return 0
            result = await session.execute(
                update(BuildJobRow)
                .where(
                    BuildJobRow.id.in_(sorted(downstream)),
                    BuildJobRow.status.in_((BuildJobStatus.pending, BuildJobStatus.dispatched)),
                )
                .values(
                    status=BuildJobStatus.cancelled,
                    finished_at=now,
                    error_message=f"cancelled: dependency {failed_job_id} failed",
                )
                .execution_options(synchronize_session=False)
            )
            return result.rowcount or 0

    # ── Log management ──────────────────────────────────────────

    async def append_log(
        self,
        job_id: int,
        data: str,
        *,
        logs_dir: Path,
    ) -> BuildJobInfo | None:
        """Append a chunk of log data to a job's log file.

        Creates the log file on first append.  Updates ``log_url`` and
        ``log_size_bytes`` on the DB row.
        """
        async with get_session() as session:
            row = (
                await session.execute(select(BuildJobRow).where(BuildJobRow.id == job_id))
            ).scalar()
            if row is None:
                return None

            # Determine log file path
            if row.dag_id:
                log_sub = logs_dir / row.dag_id
            else:
                log_sub = logs_dir / "standalone"
            log_path = log_sub / f"{job_id}.log"
            # Defense in depth: a crafted dag_id must never escape logs_dir.
            if logs_dir.resolve() not in log_path.resolve().parents:
                raise ValueError(f"log path escapes logs_dir (dag_id={row.dag_id!r})")
            log_sub.mkdir(parents=True, exist_ok=True)

            # Append data
            with open(log_path, "ab") as f:
                f.write(data.encode() if isinstance(data, str) else data)

            # Update row metadata
            size = log_path.stat().st_size
            # Use forward slashes so the URL is consistent on Windows too.
            row.log_url = log_path.relative_to(logs_dir).as_posix()
            row.log_size_bytes = size

            dep_ids = await self._load_dep_ids(session, job_id)
            return self._row_to_info(row, dep_ids)

    async def get_log_path(
        self,
        job_id: int,
        *,
        logs_dir: Path,
    ) -> Path | None:
        """Return the filesystem path for a job's log, or None."""
        async with get_session() as session:
            row = (
                await session.execute(select(BuildJobRow).where(BuildJobRow.id == job_id))
            ).scalar()
            if row is None or not row.log_url:
                return None
            path = logs_dir / row.log_url
            if not path.is_file():
                return None
            return path

    async def delete_log(
        self,
        job_id: int,
        *,
        logs_dir: Path,
    ) -> bool:
        """Delete a job's log file.  Returns True if deleted."""
        async with get_session() as session:
            row = (
                await session.execute(select(BuildJobRow).where(BuildJobRow.id == job_id))
            ).scalar()
            if row is None:
                return False
            if row.log_url:
                path = logs_dir / row.log_url
                if path.is_file():
                    path.unlink()
            row.log_url = None
            row.log_size_bytes = None
            return True

    async def next_job_for_builder(self, builder_id: int) -> BuildJobInfo | None:
        """Find the next dispatched or pending job for a builder.

        Returns the first dispatched job assigned to this builder,
        or None.  Used by the long-poll ``next-job`` endpoint.
        """
        async with get_session() as session:
            q = (
                select(BuildJobRow)
                .where(
                    BuildJobRow.builder_id == builder_id,
                    BuildJobRow.status == BuildJobStatus.dispatched,
                )
                .order_by(BuildJobRow.priority.desc(), BuildJobRow.id.asc())
                .limit(1)
            )
            row = (await session.execute(q)).scalar()
            if row is None:
                return None
            dep_ids = await self._load_dep_ids(session, row.id)
            return self._row_to_info(row, dep_ids)

    async def purge_old_logs(
        self,
        *,
        older_than_days: int,
        logs_dir: Path,
        status_filter: str | None = None,
        delete_logs: bool = True,
    ) -> int:
        """Delete logs for finished jobs older than *older_than_days*.

        Returns the count of log entries purged.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
            days=older_than_days
        )
        async with get_session() as session:
            q = select(BuildJobRow).where(
                BuildJobRow.log_url.isnot(None),
                BuildJobRow.finished_at.isnot(None),
                BuildJobRow.finished_at < cutoff,
            )
            if status_filter:
                q = q.where(BuildJobRow.status == status_filter)
            rows = (await session.execute(q)).scalars().all()
            count = 0
            for row in rows:
                if delete_logs and row.log_url:
                    path = logs_dir / row.log_url
                    if path.is_file():
                        path.unlink()
                row.log_url = None
                row.log_size_bytes = None
                count += 1
            return count

    async def get_org_log_usage(self, org_slug: str) -> int:
        """Return total log bytes for an org."""
        async with get_session() as session:
            result = (
                await session.execute(
                    select(sa_func.coalesce(sa_func.sum(BuildJobRow.log_size_bytes), 0)).where(
                        BuildJobRow.org_slug == org_slug
                    )
                )
            ).scalar()
            return int(result or 0)

    async def purge_old_jobs(
        self,
        *,
        older_than_days: int,
        logs_dir: Path,
        status_filter: str | None = None,
        delete_logs: bool = True,
    ) -> int:
        """Purge finished build jobs older than *older_than_days*.

        Deletes the job rows entirely (and their log files if
        *delete_logs* is True).  Returns the count of jobs purged.
        """
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
            days=older_than_days
        )
        async with get_session() as session:
            q = select(BuildJobRow).where(
                BuildJobRow.finished_at.isnot(None),
                BuildJobRow.finished_at < cutoff,
            )
            if status_filter:
                q = q.where(BuildJobRow.status == status_filter)
            rows = (await session.execute(q)).scalars().all()
            count = 0
            for row in rows:
                if delete_logs and row.log_url:
                    path = logs_dir / row.log_url
                    if path.is_file():
                        path.unlink()
                # Delete dep rows
                from sqlalchemy import delete as sa_delete

                await session.execute(
                    sa_delete(BuildJobDepRow).where(
                        or_(
                            BuildJobDepRow.job_id == row.id,
                            BuildJobDepRow.depends_on_job_id == row.id,
                        )
                    )
                )
                await session.delete(row)
                count += 1
            return count


class DbRecipeStore:
    """DB-backed store for server-managed recipe bundles."""

    @staticmethod
    def _row_to_info(row: RecipeRow) -> RecipeInfo:
        return RecipeInfo(
            id=row.id,
            name=row.name,
            version=row.version,
            recipe_hash=row.recipe_hash,
            org_slug=row.org_slug,
            bundle_size=row.bundle_size,
            uploaded_by=row.uploaded_by,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def upload(
        self,
        name: str,
        bundle_path: str,
        bundle_size: int,
        uploaded_by: str,
        *,
        version: str = "",
        recipe_hash: str = "",
        org_slug: str = "",
    ) -> RecipeInfo:
        """Upload or update a recipe bundle.

        If a recipe with the same ``(name, org_slug)`` already exists,
        it is updated in place.  Returns the recipe info.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            q = select(RecipeRow).where(
                RecipeRow.name == name,
                RecipeRow.org_slug == org_slug,
            )
            row = (await session.execute(q)).scalar()
            if row is not None:
                row.version = version
                row.recipe_hash = recipe_hash
                row.bundle_path = bundle_path
                row.bundle_size = bundle_size
                row.uploaded_by = uploaded_by
                row.updated_at = now
            else:
                row = RecipeRow(
                    name=name,
                    version=version,
                    recipe_hash=recipe_hash,
                    org_slug=org_slug,
                    bundle_path=bundle_path,
                    bundle_size=bundle_size,
                    uploaded_by=uploaded_by,
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
                await session.flush()
            return self._row_to_info(row)

    async def get(self, name: str, *, org_slug: str = "") -> RecipeInfo | None:
        """Get a recipe by name (and org)."""
        async with get_session() as session:
            q = select(RecipeRow).where(
                RecipeRow.name == name,
                RecipeRow.org_slug == org_slug,
            )
            row = (await session.execute(q)).scalar()
            if row is None:
                return None
            return self._row_to_info(row)

    async def get_bundle_path(self, name: str, *, org_slug: str = "") -> str | None:
        """Return the bundle_path for a recipe, or None."""
        async with get_session() as session:
            q = select(RecipeRow.bundle_path).where(
                RecipeRow.name == name,
                RecipeRow.org_slug == org_slug,
            )
            result = (await session.execute(q)).scalar()
            return result

    async def list_recipes(
        self,
        *,
        org_slug: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[RecipeInfo], int]:
        """List recipes with optional org filter."""
        async with get_session() as session:
            q = select(RecipeRow)
            count_q = select(sa_func.count(RecipeRow.id))
            if org_slug is not None:
                q = q.where(RecipeRow.org_slug == org_slug)
                count_q = count_q.where(RecipeRow.org_slug == org_slug)
            total = (await session.execute(count_q)).scalar() or 0
            q = q.order_by(RecipeRow.name.asc()).limit(limit).offset(offset)
            rows = (await session.execute(q)).scalars().all()
            return [self._row_to_info(r) for r in rows], total

    async def bundle_index(self) -> list[tuple[str, str, str, str]]:
        """``(name, org_slug, bundle_path, stamp)`` for every recipe, in one query.

        *stamp* changes whenever the stored bundle does (its hash, size and
        upload time), so a caller can cache what it derives from each bundle
        and re-read only the ones that changed.
        """
        async with get_session() as session:
            rows = (
                await session.execute(
                    select(
                        RecipeRow.name,
                        RecipeRow.org_slug,
                        RecipeRow.bundle_path,
                        RecipeRow.recipe_hash,
                        RecipeRow.bundle_size,
                        RecipeRow.updated_at,
                    ).order_by(RecipeRow.name.asc(), RecipeRow.org_slug.asc())
                )
            ).all()
        return [
            (
                r.name,
                r.org_slug or "",
                r.bundle_path,
                f"{r.recipe_hash}:{r.bundle_size}:{_ensure_aware(r.updated_at).isoformat()}",
            )
            for r in rows
        ]

    async def signature(self) -> tuple[int, str]:
        """``(count, newest updated_at)``: changes on any push or delete."""
        async with get_session() as session:
            count, newest = (
                await session.execute(
                    select(sa_func.count(RecipeRow.id), sa_func.max(RecipeRow.updated_at))
                )
            ).one()
        return int(count or 0), (_ensure_aware(newest).isoformat() if newest else "")

    async def delete(self, name: str, *, org_slug: str = "") -> bool:
        """Delete a recipe.  Returns True if a row was deleted."""
        async with get_session() as session:
            q = select(RecipeRow).where(
                RecipeRow.name == name,
                RecipeRow.org_slug == org_slug,
            )
            row = (await session.execute(q)).scalar()
            if row is None:
                return False
            await session.delete(row)
            return True


# ── DB Webhook Store ────────────────────────────────────────────


_AUTO_DISABLE_THRESHOLD = 5


class DbWebhookStore:
    """DB-backed store for webhook registrations."""

    @staticmethod
    def _row_to_info(row: WebhookRow) -> WebhookInfo:
        events_raw = row.events or "[]"
        try:
            events = json.loads(events_raw)
        except (json.JSONDecodeError, TypeError):
            events = []
        return WebhookInfo(
            id=row.id,
            url=row.url,
            events=events,
            org_slug=row.org_slug,
            active=row.active,
            registered_by=row.registered_by,
            created_at=row.created_at,
            last_delivery_at=row.last_delivery_at,
            consecutive_failures=row.consecutive_failures,
        )

    async def register(
        self,
        url: str,
        events: list[str],
        registered_by: str,
        *,
        org_slug: str = "",
        secret: str | None = None,
    ) -> WebhookInfo:
        """Register a new webhook."""
        if secret is None:
            secret = secrets.token_urlsafe(32)
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            row = WebhookRow(
                url=url,
                events=json.dumps(events),
                org_slug=org_slug,
                secret=secret,
                active=True,
                registered_by=registered_by,
                created_at=now,
                consecutive_failures=0,
            )
            session.add(row)
            await session.flush()
            return self._row_to_info(row)

    async def get(self, webhook_id: int) -> WebhookInfo | None:
        """Get a webhook by ID."""
        async with get_session() as session:
            row = (
                await session.execute(select(WebhookRow).where(WebhookRow.id == webhook_id))
            ).scalar()
            if row is None:
                return None
            return self._row_to_info(row)

    async def get_secret(self, webhook_id: int) -> str | None:
        """Return the secret for a webhook, or None."""
        async with get_session() as session:
            result = (
                await session.execute(select(WebhookRow.secret).where(WebhookRow.id == webhook_id))
            ).scalar()
            return result

    async def list_webhooks(
        self,
        *,
        org_slug: str | None = None,
        active_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[WebhookInfo], int]:
        """List webhooks with optional filters."""
        async with get_session() as session:
            q = select(WebhookRow)
            count_q = select(sa_func.count(WebhookRow.id))
            if org_slug is not None:
                q = q.where(WebhookRow.org_slug == org_slug)
                count_q = count_q.where(WebhookRow.org_slug == org_slug)
            if active_only:
                q = q.where(WebhookRow.active.is_(True))
                count_q = count_q.where(WebhookRow.active.is_(True))
            total = (await session.execute(count_q)).scalar() or 0
            q = q.order_by(WebhookRow.id.asc()).limit(limit).offset(offset)
            rows = (await session.execute(q)).scalars().all()
            return [self._row_to_info(r) for r in rows], total

    async def update(
        self,
        webhook_id: int,
        *,
        url: str | None = None,
        events: list[str] | None = None,
        active: bool | None = None,
    ) -> WebhookInfo | None:
        """Update a webhook.  Returns updated info or None if not found."""
        async with get_session() as session:
            row = (
                await session.execute(select(WebhookRow).where(WebhookRow.id == webhook_id))
            ).scalar()
            if row is None:
                return None
            if url is not None:
                row.url = url
            if events is not None:
                row.events = json.dumps(events)
            if active is not None:
                row.active = active
            await session.flush()
            return self._row_to_info(row)

    async def delete(self, webhook_id: int) -> bool:
        """Delete a webhook.  Returns True if a row was deleted."""
        async with get_session() as session:
            row = (
                await session.execute(select(WebhookRow).where(WebhookRow.id == webhook_id))
            ).scalar()
            if row is None:
                return False
            await session.delete(row)
            return True

    async def record_delivery(self, webhook_id: int) -> None:
        """Record a successful delivery — reset consecutive failures."""
        now = datetime.datetime.now(datetime.timezone.utc)
        async with get_session() as session:
            await session.execute(
                update(WebhookRow)
                .where(WebhookRow.id == webhook_id)
                .values(
                    last_delivery_at=now,
                    consecutive_failures=0,
                )
            )

    async def record_failure(self, webhook_id: int) -> bool:
        """Record a delivery failure.

        Increments ``consecutive_failures``.  If the count reaches
        ``_AUTO_DISABLE_THRESHOLD`` the webhook is automatically
        deactivated.

        Returns True if the webhook was auto-disabled.
        """
        async with get_session() as session:
            row = (
                await session.execute(select(WebhookRow).where(WebhookRow.id == webhook_id))
            ).scalar()
            if row is None:
                return False
            row.consecutive_failures = row.consecutive_failures + 1
            disabled = row.consecutive_failures >= _AUTO_DISABLE_THRESHOLD
            if disabled:
                row.active = False
            await session.flush()
            return disabled

    async def list_active_for_event(
        self,
        event: str,
        *,
        org_slug: str = "",
    ) -> list[WebhookInfo]:
        """Return active webhooks subscribed to *event*."""
        async with get_session() as session:
            q = select(WebhookRow).where(
                WebhookRow.active.is_(True),
                WebhookRow.org_slug == org_slug,
            )
            rows = (await session.execute(q)).scalars().all()
            result: list[WebhookInfo] = []
            for r in rows:
                events_raw = r.events or "[]"
                try:
                    ev = json.loads(events_raw)
                except (json.JSONDecodeError, TypeError):
                    ev = []
                if event in ev or "*" in ev:
                    result.append(self._row_to_info(r))
            return result
