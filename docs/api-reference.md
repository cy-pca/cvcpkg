# cvcpkg-server API Reference

Base URL: `https://cvcpkg.org` (or your deployment)

Interactive docs: `GET /docs` (Swagger UI) or `GET /redoc` (ReDoc)

## Authentication

All write endpoints require a bearer token:

```
Authorization: Bearer cvctok_...
```

Tokens are created via the admin API or CLI, or through
[self-service registration](#registration--token-requests).  Three roles exist:

| Role | Read | Publish | Admin |
|---|---|---|---|
| `reader` | ✅ | ❌ | ❌ |
| `publisher` | ✅ | ✅ | ❌ |
| `admin` | ✅ | ✅ | ✅ |

Read endpoints are unauthenticated by default.  To require tokens for
reads too, start the server with `cvcpkg-server run --require-auth-reads`;
the flag sets the server environment variable
`CVCPKG_SERVER_REQUIRE_AUTH_READS=1`.  In the docker-compose production
stack the shorter `REQUIRE_AUTH_READS` variable in `.env.production` maps
onto `CVCPKG_SERVER_REQUIRE_AUTH_READS` inside the container.

---

## Health & Monitoring

### `GET /healthz`

Health check endpoint. Returns server status.

**Response** `200 OK`:

```json
{
  "status": "ok",
  "version": "1.3.0",
  "storage_scheme": "file",
  "packages_count": 42,
  "uptime_seconds": 86400.5,
  "features": ["publish-metadata-body"]
}
```

`features` lists optional API behaviours a client must not assume of every
server.  `publish-metadata-body`: `POST /v1/publish` and
`POST /v1/upload/init` take `required_deps` and `provides` in the request
body (see below).

### `GET /metrics`

Prometheus-compatible metrics in text exposition format.

**Response** `200 OK` (`text/plain; version=0.0.4`):

```
cvcpkg_up 1
cvcpkg_uptime_seconds 86400.5
cvcpkg_packages_total 42
cvcpkg_requests_total 1234
cvcpkg_requests_by_method{method="GET"} 1100
cvcpkg_requests_by_method{method="POST"} 130
cvcpkg_requests_by_method{method="DELETE"} 4
cvcpkg_responses{status="2xx"} 1200
cvcpkg_responses{status="4xx"} 30
cvcpkg_responses{status="5xx"} 4
cvcpkg_publishes_total 42
cvcpkg_bytes_uploaded_total 52428800
```

---

## Catalog

### `GET /v1/catalog`

Fetch the full package catalog.

**Query Parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `include_yanked` | bool | `false` | Include yanked bundles.  Meant for downstream mirrors, which must tell a deliberate upstream yank apart from a bundle that merely vanished |

**Auth**: Optional (configurable).

**Response** `200 OK`:

```json
{
  "schema_version": 1,
  "revision": 15,
  "bundles": [
    {
      "name": "zlib",
      "version": "1.3.1+cvc.1",
      "platform": "linux",
      "arch": "x86_64",
      "build_type": "release",
      "link": "shared",
      "sha256": "abc123...",
      "size_bytes": 524288,
      "archive_url": "/v1/download/zlib-1.3.1+cvc.1-linux-x86_64-release-shared.tar.zst",
      "published_at": "2026-05-25T12:00:00+00:00",
      "yanked": false
    }
  ]
}
```

---

## Packages

### `GET /v1/packages`

List packages with filtering and pagination.

**Query Parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `name` | string | `""` | Filter by component name |
| `platform` | string | `""` | Filter by platform |
| `arch` | string | `""` | Filter by architecture |
| `build_type` | string | `""` | Filter by build type (`release`/`debug`) |
| `link` | string | `""` | Filter by link mode (`shared`/`static`) |
| `recipe_version` | string | `""` | Filter by recipe version (chain hash); enables exact-match cache lookups |
| `release` | string | `""` | Filter by release tag; `"live"` = no release tag |
| `org` | string | `""` | Filter by organization slug |
| `search` | string | `""` | Full-text search across all attributes |
| `include_yanked` | bool | `false` | Include yanked packages in results |
| `limit` | int | `100` | Page size (1–1000) |
| `offset` | int | `0` | Offset for pagination |

**Response** `200 OK`:

```json
{
  "total": 42,
  "packages": [
    {
      "name": "zlib",
      "version": "1.3.1+cvc.1",
      "platform": "linux",
      "arch": "x86_64",
      "build_type": "release",
      "link": "shared",
      "sha256": "abc123...",
      "size_bytes": 524288,
      "archive_url": "/v1/download/...",
      "published_at": "2026-05-25T12:00:00+00:00",
      "yanked": false,
      "signature": "",
      "key_fingerprint": "",
      "release_tag": "v1.3.0",
      "recipe_version": "a1b2c3d"
    }
  ]
}
```

### `GET /v1/packages/{name}`

List all variants/versions for a specific component.

**Query Parameters**: `org` (filter by organization slug),
`include_yanked` (bool, default `false`).

**Response**: Same format as `GET /v1/packages`.

### `GET /v1/search`

Search the catalog with filters, pagination, and aggregated facet buckets
— this is what backs the search page.

With a `q`, packages come best match first: the package named `q`, then
names starting with it, names containing it, tags containing it, and last
the packages where only another field (description, maintainer, ...)
matches. Ties go by name. `q` is trimmed and matched case-insensitively.

**Auth**: None (a token, if sent, widens results to private orgs the
caller belongs to).

**Query Parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `q` | string | `""` | Full-text substring search across name/tags/etc. |
| `platform` | string | `""` | Filter by platform |
| `arch` | string | `""` | Filter by architecture |
| `build_type` | string | `""` | Filter by build type (`release`/`debug`) |
| `link` | string | `""` | Filter by link mode (`shared`/`static`) |
| `release` | string | `""` | Filter by release tag (`"live"` = unreleased builds) |
| `org` | string | `""` | Filter by organization slug |
| `tag` | string | `""` | Filter by a single tag name |
| `recipe_version` | string | `""` | Filter by recipe version |
| `include_yanked` | bool | `false` | Include yanked packages |
| `limit` | int | `50` | Page size (0–200), in units of `group` |
| `offset` | int | `0` | Offset for pagination, in units of `group` |
| `facets` | bool | `true` | Compute facet buckets over the filtered result set |
| `group` | string | `"build"` | `build`: page bundle rows in `packages`. `package`: page packages (org/name) in `groups`, one summary each, and leave `packages` empty |
| `sort` | string | `""` | Order the whole result by one key before `limit`/`offset` page it; a leading `-` sorts descending. See [Sorting](#sorting-a-search) |

**Response** `200 OK`: `total` (matching bundle rows), `package_count`
(distinct packages), `total_size_bytes`, `packages` (same shape as
`GET /v1/packages`), `groups`, `group`, `sort` (the sort applied, `""` for
the default order), `limit`, `offset`, `query`, and `facets` with bucket
lists for `platforms`, `archs`, `build_types`, `links`, `releases`, `orgs`,
`tags`, and `licenses`.

Each entry of `groups` (with `group=package`) is `{name, org, version,
platforms, archs, builds, size_bytes}`: the newest matching version, the
sorted platforms and architectures, and the number and total size of the
matching bundle rows. A page of `limit` packages is full however many
builds each one has, which is why the search page asks for
`group=package`.

#### Sorting a search

`sort` is one key, with a leading `-` for descending: `sort=name`,
`sort=-size`. Empty or absent keeps the default order: best match first
with a `q`, by name without one. The sort applies to every matching row or
package before `limit` and `offset` cut the page, so a table that pages
through the result sees all of it in that order.

| `group` | Keys |
|---|---|
| `build` | `name`, `version`, `platform`, `arch`, `build_type`, `link`, `size` (`size_bytes`), `published` (`published_at`), `org` |
| `package` | `name`, `org`, `version` (the newest matching version), `builds` (number of matching rows), `size` (their total `size_bytes`) |

- **Text** keys compare case-insensitively, then exactly.
- **Versions** compare in version order, the order that picks a package's
  latest: `1.10` after `1.9`, `+cvc.10` after `+cvc.2`, a pre-release before
  its release, and an unparseable version before every parseable one.
- **Ties** keep the default order, in both directions: `-` reverses the key
  only. After that a unique id decides: on the database backend the row id
  (rows of one package come newest-published first), for packages their
  org/name, on the file index (and a mirror) a bundle's place in the index.
  So paging with `limit`/`offset` never repeats or skips a row.
- **Totals and facets** are the same with or without a sort.
- A key the group does not have is a `422` whose `detail[0].msg` names the
  keys, e.g. `sort=platform&group=package` or `sort=bogus`.

On the database backend every key but `version` is an SQL `ORDER BY`.
SQL cannot order version strings, so `sort=version` reads the versions of
all matching rows (for `group=package`, each package's distinct versions),
orders them in the server, then loads the page's rows. It costs one more
query over the matching rows, like the one the facets already make.

### `GET /v1/deps`

Return forward and reverse dependency maps derived from recipes (the
server's local recipe set plus recipes orgs have pushed with
`cvcpkg recipe push`).  Powers the "Dependencies" / "Used By" blocks on
package pages.

**Auth**: None (unless the server requires auth for reads).

**Response** `200 OK`: `{"forward": {...}, "reverse": {...}, "meta": {...},
"recipe_names": [...]}` — `meta` carries per-recipe description, homepage,
license, and maintainer fields.

### `GET /v1/download/{filename}`

Download a package archive.  `HEAD` is also supported so clients can
check size before downloading.

**Response**: `200 OK` with `application/octet-stream` body. Includes
`Content-Disposition` and `Content-Length` headers.

**Errors**: `404` if the archive does not exist; `410 Gone` if it was
nuked (see [tombstones](#nuked-package-tombstones)).

---

## Recipes (read)

Read-only access to the recipe behind a package, used by the package
pages.  All four endpoints accept an `org` query parameter
(empty = public namespace); private-org recipes require membership.
Distinct from the publisher-facing `/v1/recipes/{name}` store used by
remote builds.

`GET /v1/recipes` (the list of recipes pushed to the server, which the
`/recipes` page shows) is public too: anyone, anonymous callers included,
sees recipes with no org or in a public org; a private org's only its members
and admins.  `limit` is at most 1000, so page with `offset`.

### `GET /v1/recipe/{name}`

Return the raw `recipe.yaml` for a named recipe as `text/yaml`.
`404` if the recipe is unknown.

### `GET /v1/recipe/{name}/files`

List every artifact belonging to a recipe (the yaml, build/test scripts,
patches, media).  Each entry carries `path`, `name`, `size`, `kind`
(`recipe`/`yaml`/`script`/`patch`/`image`/`binary`/`text`), `media_type`,
`shared` (lives under `_common/`), and `too_large`.

### `GET /v1/recipe/{name}/file`

Return the contents of one artifact.

**Query Parameters**: `path` (**required** — path within the recipe set),
`org`.

**Errors**: `404` unknown file, `413` file too large to display inline.

### `GET /v1/recipe/{name}/archive`

Download the recipe and its scripts as one archive, including the shared
`_common/` helpers.  Extracting into a `recipes/` directory yields a
well-formed recipe directory, so the package page can offer:

```bash
mkdir -p recipes
curl -fsSL https://cvcpkg.org/v1/recipe/zlib/archive | tar -xz -C recipes
cvcpkg install-deps recipes/zlib --prefix ./prefix                         # its dependencies, prebuilt
cvcpkg build zlib --recipes-dir recipes --no-deps --prefix ./prefix        # build and install
cvcpkg pack zlib --recipes-dir recipes --prefix ./prefix --output-dir ./dist   # package it
```

**Query Parameters**: `format` (`tar.gz` default, or `zip`), `org`.

---

## Builds (read)

Build jobs and their logs are public reads, under the same rule: a job with
no org or in a public org is visible to anyone, anonymous callers included;
a private org's job only to its members and admins (others get `404`).  A
token is needed only on a server that requires auth for reads.  Submitting,
cancelling and every builder-facing endpoint still need a publisher token.

| Endpoint | Returns |
|---|---|
| `GET /v1/builds` | Jobs, newest first; filters `status`, `platform`, `arch`, `config`, `link`, `dag_id` (a trailing `*` matches a prefix), `recipe_name`, `org_slug`, `builder_id`; `limit` (1–1000), `offset` |
| `GET /v1/builds/{id}` | One job, including `updated_at` (when anything about it last changed) |
| `GET /v1/builds/{id}/log` | The job's log as `text/plain` |
| `GET /v1/builds/{id}/log/stream` | The log as Server-Sent Events until the job ends (kept for older clients; the pages use `/v1/live/ws`) |

---

## Publishing

### `POST /v1/publish`

Upload and publish a package bundle.

**Auth**: `publisher` or `admin`.

**Rate Limited**: Yes (configurable via `CVCPKG_RATE_LIMIT_RPM`).

**Size Limited**: Yes — `cvcpkg-server run --max-upload-bytes` / `CVCPKG_MAX_UPLOAD_BYTES`, default 4 GiB.  Accepts a byte count or a human size (`8GB`, `512MB`); units are binary.

**Query Parameters**:

| Param | Type | Required | Description |
|---|---|---|---|
| `name` | string | ✅ | Component name |
| `version` | string | ✅ | Component version |
| `platform` | string | ❌ | Target platform (e.g. `linux`) |
| `arch` | string | ❌ | Target architecture (e.g. `x86_64`) |
| `build_type` | string | ❌ | `release` or `debug` (default: `release`) |
| `link` | string | ❌ | `shared` or `static` (default: `shared`) |
| `signature` | string | ❌ | Base64url Ed25519 signature |
| `key_fingerprint` | string | ❌ | SHA-256 fingerprint of signing key |
| `release_tag` | string | ❌ | Release tag (e.g. `v1.3.0`) |
| `recipe_version` | string | ❌ | Recipe revision hash |
| `required_deps` | string | ❌ | JSON list of runtime deps, `[{"name", "org"?, "version"?}, ...]` (default `[]`) |
| `provides` | string | ❌ | JSON list of virtual slot names this package fills (default `[]`) |
| `requires_capabilities` | string | ❌ | JSON list of host capabilities the bundle needs, e.g. `["cuda"]` (default `[]`). The resolver never picks the bundle on a host that lacks one; `/v1/catalog` serves it per bundle |
| `conflicts` | string | ❌ | JSON list of packages this one may not share a prefix with, e.g. `["mujoco"]` on `mujoco3` (default `[]`). `/v1/catalog` serves it per bundle, and `cvcpkg install` refuses the pair whichever is installed first (see [mutual-exclusion.md](mutual-exclusion.md)) |

**Body**: `multipart/form-data` with a `file` field containing the `.tar.zst` archive.
`required_deps`, `provides`, `requires_capabilities` and `conflicts` may also be
sent as form fields of the same name, and a form field wins over the query parameter.  A bundle with hundreds
of deps needs this: front-end proxies refuse request lines over about 8 KB
(cvcpkg.org answers `414`).  Servers that support it list
`publish-metadata-body` in `/healthz` `features`; `cvcpkg publish` uses the
form fields only when the query would be too long.

**Response** `200 OK`:

```json
{
  "name": "zlib",
  "version": "1.3.1+cvc.1",
  "sha256": "abc123...",
  "archive_url": "/v1/download/zlib-1.3.1+cvc.1-linux-x86_64-release-shared.tar.zst",
  "message": "published"
}
```

The archive is named after its coordinates unless another package's archive
already has that name: a row relabelled after it was published, or an org's
twin of a public package. It is then stored as
`<name>-<version>-<platform>-<arch>-<build_type>-<link>.<sha256[:16]>.tar.zst`,
so always download from the `archive_url` returned. The chunked
`.../complete` names it the same way.

**Errors**:

| Code | Meaning |
|---|---|
| `401` | Missing or invalid token |
| `403` | Insufficient role |
| `409` | Duplicate package (same name+version+platform+arch+build_type+link), or both the archive's names are other packages' archives |
| `413` | Upload exceeds size limit |
| `422` | Invalid metadata, e.g. `required_deps` or `provides` not a JSON list, or a `requires_capabilities` or `conflicts` entry that is not a non-empty name |
| `429` | Rate limit exceeded |

### Chunked uploads

For large archives, or where a single `POST /v1/publish` is impractical,
publish in resumable chunks.  All five endpoints require `publisher` or
`admin`.  A session belongs to the token that created it — writes
(`PATCH`, `.../complete`) and cancellation (`DELETE`) by other actors get
`403`; the status endpoint (`GET`) only requires a publisher/admin token
and does not check ownership.

#### `POST /v1/upload/init`

Initialise a chunked upload session.  Takes the same query parameters as
`POST /v1/publish` (including the metadata params `description`,
`homepage`, `license`, `maintainer`, `tags`, `required_deps`,
`provides`, `requires_capabilities`, `conflicts`, and `org`, which publish
also accepts) plus `total_size` (bytes, `0` = unknown).  An optional JSON body
`{"required_deps": [...], "provides": [...], "requires_capabilities": [...], "conflicts": [...]}`
carries those as lists instead of query parameters, and wins over them
(`publish-metadata-body`).
Rate limited; duplicates are rejected with `409` up front.

**Response** `201 Created`:

```json
{
  "upload_id": "…",
  "chunk_size": 8388608,
  "max_size": 4294967296,
  "expires_in": 3600
}
```

Chunk size defaults to 8 MiB (`CVCPKG_CHUNK_SIZE`); idle sessions expire
after `expires_in` seconds (default 3600, `CVCPKG_UPLOAD_SESSION_TTL`).

#### `PATCH /v1/upload/{upload_id}`

Append a chunk.  Body is the raw chunk bytes
(`Content-Type: application/octet-stream`).  Include
`Content-Range: bytes {start}-{end}/{total}` for resume safety — the
server returns `409` with the current offset if `start` does not match
`bytes_received`.  Returns `{upload_id, bytes_received, total_size}`.

#### `GET /v1/upload/{upload_id}`

Status of an in-progress upload: `bytes_received`, `total_size`, `name`,
`version`.

#### `POST /v1/upload/{upload_id}/complete`

Finalise: verify integrity and register the package.  Optional
`expected_sha256` query parameter — on mismatch the session is discarded
with `422`.  Returns the same response as `POST /v1/publish`; `409` if a
concurrent publish raced this session to the same coordinates.

#### `DELETE /v1/upload/{upload_id}`

Cancel and discard an in-progress session.  Returns `204`.

### `POST /v1/packages/{name}/{version}/yank`

Mark a package as yanked. Auth: `publisher` or `admin` — a publisher may only
yank packages it published, or that belong to an org it is a member of.

| Query param | Effect |
| --- | --- |
| `platform` | Only yank bundles for this platform |
| `arch` | Only yank bundles for this arch |
| `link` | Only yank bundles for this link mode (`shared`/`static`) |
| `build_type` | Only yank bundles for this build type (`release`/`debug`) |

**Omitting a scope param matches every value of it**, so a call with no params
yanks *every* variant of that version. A call that matches nothing returns
`200` with `{"count": 0}` rather than an error — check `count`.

```json
{ "message": "yanked readline==8.3+cvc.1 [platform=linux]", "count": 1 }
```

Yanking hides bundles from the catalog and from dependency resolution. It does
not delete the archive, and it is reversible. Note it is stronger than cargo's
yank: the catalog **omits** yanked bundles rather than flagging them, so a pin
to a yanked version stops resolving too — that install falls back to building
from source, or fails.

Prefer the CLI, which previews the affected bundles, warns when a yank would
leave a variant with no active bundle, and refuses a no-op instead of reporting
`count: 0`:

```console
$ cvcpkg yank readline 8.3+cvc.1 --platform linux --arch x86_64 \
      --config release --link shared
```

### `POST /v1/packages/{name}/{version}/unyank`

Remove yank status. Auth: `admin` only — unlike yank, a publisher cannot
un-retire even its own package. Takes the same scope query params.

```console
$ cvcpkg unyank readline 8.3+cvc.1 --platform linux --arch x86_64
```

To find a yanked bundle to restore (yanked bundles are hidden from the normal
catalog), reveal them with search:

```console
$ cvcpkg search readline --yanked-only     # or --include-yanked to show both
```

### `POST /v1/packages/{name}/{version}/nuke`

**Irreversibly** delete a yanked bundle's catalog row **and its archive bytes**.
Auth: `admin` only. Takes the same scope query params as yank.

Unlike yank (reversible; the archive stays) this destroys the archive; use it
to reclaim storage before yank retention elapses. The bundle **must already be
yanked** — nuking a live bundle returns `409` (yank it first), so nuke only
ever accelerates retention. `404` if nothing matches.

```console
$ cvcpkg nuke readline 8.3+cvc.1 --platform linux --arch x86_64 \
      --config release --link shared
```

The CLI has no `--yes`: you confirm by typing `name==version` (or
`--confirm name==version` for automation).

### Yank retention

A yanked bundle is permanently purged (row **and** archive) once it has been
yanked longer than `CVCPKG_YANK_RETENTION_DAYS` (default **0 = disabled**; the
recommended value is `365`). Rows yanked before the `yanked_at` column existed
(`yanked_at IS NULL`) and tagged releases (`release_tag != ""`) are never
auto-purged. A mirror never purges — it may hold the last copy of a bundle its
upstream retired.

Run it on demand, admin only (dry-run by default):

```
POST /v1/admin/gc/yanked?older_than_days=365&dry_run=true
```

Retention purges are audited under the `nuke` action with actor `retention-gc`.

### Orphan archives

An orphan is an archive file in storage that no package row references (in any
yank state), or an upload temp file left behind by a request or server that
died mid-upload. Find them, admin only and dry-run by default:

```
POST /v1/admin/gc/orphans?dry_run=true&min_age_seconds=3600&staging_min_age_seconds=86400
```

Each orphan carries `filename`, `size_bytes`, `kind` and `tombstoned`:

- `kind: archive` — a `*.tar.zst` with no row. `tombstoned` is `true` when a
  tombstone names it (its bundle was removed but the archive delete failed, so
  downloads already answer `410`), `false` when nothing accounts for it (left
  by `DELETE` before it removed archives; still downloadable until deleted).
  Archives modified within `min_age_seconds` (default 3600) are skipped, since
  populate moves an archive into place before inserting its row.
- `kind: staging` — a `tmp*.upload`, `.chunk`, `.populate`, `.mirror` or
  `.downloading` file in the local archives directory, older than
  `staging_min_age_seconds` (default one day) and not owned by a live
  chunked-upload session.

`dry_run=false` deletes them and writes no tombstone. A mirror lists its orphans
but refuses to delete them (`409`): its archive directory also caches proxied
downloads that have no row.

### Nuked-package tombstones

A nuked bundle's catalog row is hard-deleted (freeing the slot for republish),
so a lightweight **tombstone** records that it existed and why it went away.
Every path that removes a row for good writes one, carrying `reason`, `nuked_by`,
`nuked_at`, and forensic context (sha256, sizes, the original `published_at` and
`yanked_at`). The reasons:

| `reason` | Written by |
|---|---|
| `manual` | an admin's `cvcpkg nuke` |
| `retention` | the yank-retention purge |
| `deleted` | `DELETE /v1/packages/{name}/{version}`, `DELETE /v1/packages/by-link/{platform}/{link}`, the `/admin` UI's delete |
| `gc` | the cache GC (`POST /v1/cache/gc`, `DELETE /v1/cache`) |
| `upstream` | a mirror following its upstream's nuke (the row stays, yanked) |

`GET /v1/packages/{name}/tombstones` — records for `name`, newest first;
narrow with the same scope query params. Private-org tombstones are visible only
to a member or admin.

Because of tombstones, **downloading a nuked archive returns `410 Gone`** with
the reason and date (e.g. `readline==8.3+cvc.1 was nuked (retention) on
2026-07-17`) rather than a bare `404` — a consumer whose lockfile pinned it
learns it was retired, not that it never existed. A genuinely unknown archive is
still `404`.

### `DELETE /v1/packages/{name}/{version}`

Delete a package's bundles: each catalog row, its archive bytes, and a
tombstone (`reason: deleted`), so the download answers `410`. Auth: `admin`
only. **Legacy scope** — it accepts only `platform`/`link` (not
`arch`/`build_type`), and unlike `nuke` it does not require the bundle to be
yanked first. Prefer `nuke`. Returns `removed` and `archives_deleted`; an
archive another remaining row still references is kept.

### `DELETE /v1/packages/by-link/{platform}/{link}`

Delete every bundle with this platform and link mode, the same way: rows,
archives and tombstones. Auth: `admin` only. `404` if nothing matches.

---

## Build Cache

The server doubles as a build cache: bundles published without a
`release_tag` are cache entries, keyed by recipe chain hash.

### `GET /v1/cache/status`

Cache probe: is a bundle for this exact recipe state already published?

**Auth**: None; a private org requires a token with membership.

**Query Parameters**: `name`, `chain_hash`, `platform` (**required**);
`arch`, `build_type`, `link`, `org` (optional narrowing).

**Response** `200 OK`: `{"hit": false}` or `hit: true` plus the bundle's
coordinates, `archive_url`, `sha256`, and `size_bytes`.

### `GET /v1/cache`

List non-release cache entries (packages with an empty `release_tag`).
Auth: `publisher` or `admin`.

**Query Parameters**: `name`, `platform`, `arch`, `limit` (1–1000,
default 100), `offset`.

### `DELETE /v1/cache`

Bulk-purge non-release cache entries. Auth: `admin`.

**Query Parameters**: `older_than` — only delete entries older than this
duration (e.g. `14d`).  **Without it, every non-release package is
removed except the newest bundle of each coordinate** (the same rule as
`max_storage_bytes: 0` below).  Archives and tombstones go with the rows.
Returns `deleted_count` and the deleted rows.

### `GET /v1/cache/stats`

Storage statistics: totals, package counts, and a per-org breakdown.
Auth: `publisher` or `admin` — non-admins see only orgs they belong to
in the breakdown.

### `POST /v1/cache/gc`

Run garbage collection on cached packages. Auth: `admin`.

**Body**: JSON with one or more of `max_age_seconds` (delete non-release
packages older than this), `valid_chain_hashes` (list of current chain
hashes — entries whose `recipe_version` is not in the set are stale and
removed), `max_storage_bytes` (evict the oldest-published to fit under the
cap). `422` if none are given; every rule is validated before anything is
deleted. Rules apply in that order, so the storage rule counts the bytes the
others already freed.

`max_storage_bytes` **never evicts the newest bundle of a coordinate** (name,
platform, arch, build type, link and org; newest by version, `+cvc.N`
included). "Non-release" means an empty `release_tag`, which on a registry
that does not use release tags is every row, so without this rule the oldest
bundles would go first even when they are a package's only build.

Each evicted bundle loses its row and its archive, and gets a tombstone
(`reason: gc`), so its download answers `410`.

Pass `"dry_run": true` to get the same list without deleting anything.
Returns `dry_run`, `deleted_count`, `deleted_bytes`, and `deleted` (one entry
per bundle with its coordinates, `size_bytes`, `org_slug` and
`archive_deleted`).

---

## Token Management

### `POST /v1/tokens`

Create a new API token. Auth: `admin`.

**Body**:

```json
{
  "name": "ci-publisher",
  "role": "publisher",
  "expires_in_days": 365
}
```

**Response** `200 OK`:

```json
{
  "name": "ci-publisher",
  "role": "publisher",
  "token": "cvctok_...",
  "expires_at": "2027-05-25T00:00:00+00:00"
}
```

> **The token value is shown only once.** Store it securely.

### `GET /v1/tokens`

List all tokens (without secrets). Auth: `admin`.

### `DELETE /v1/tokens/{name}`

Revoke a token by name. Auth: `admin`.

### `POST /v1/tokens/{name}/rotate`

Rotate a token's secret **in place**: the token keeps its name, role,
expiry, and org memberships — only the secret changes. Auth: `admin`
(any token) or the token itself (self-rotation).

**Body** (optional):

```json
{
  "grace_minutes": 60
}
```

`grace_minutes` (0–10080, default 0) keeps the pre-rotation secret
working while stored copies (CI secrets, config files) are updated;
`0` kills it immediately. Revoking the token ends both secrets at once.

**Response** `200 OK`:

```json
{
  "name": "ci-publisher",
  "role": "publisher",
  "token": "cvctok_...",
  "expires_at": "2027-05-25T00:00:00+00:00",
  "previous_valid_until": "2026-07-16T13:00:00+00:00"
}
```

> **The new token value is shown only once.** Store it securely.

See [Token Rotation](token-rotation.md) for the full workflow, security
model, and CI examples.

---

## Registration & Token Requests

Self-service signup.  The policy is set at server start with
`cvcpkg-server run --registration-mode open|admin-gated` (or
`CVCPKG_REGISTRATION_MODE`; default `open`).

### `POST /v1/register`

Register for a token. No auth; rate limited.

**Body**:

```json
{
  "name": "alice",
  "email": "alice@example.com",
  "role": "publisher",
  "description": "optional",
  "metadata": ""
}
```

`name` (a valid C identifier) and `email` are required.  In **open**
mode the token is created immediately and returned once — the requested
role is ignored; open self-registration is always `reader`.  In
**admin-gated** mode a pending request is recorded instead and the
response carries a `request_id` (requires the database backend).
`409` if the username is taken.

### `GET /v1/token-requests`

List registration requests. Auth: `admin`.  Optional `status` filter
(`pending`/`approved`/`denied`).

### `POST /v1/token-requests/{request_id}/approve`

Approve a pending request. Auth: `admin`.  Creates the token with the
role the requester asked for and returns the raw token value in the
response — the admin must relay it to the requester.  `409` if already
resolved.

### `POST /v1/token-requests/{request_id}/deny`

Deny a pending request. Auth: `admin`.  `409` if already resolved.

---

## Audit Trail

### `GET /v1/audit`

Query the tamper-evident audit log. Auth: `admin`.

**Query Parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `limit` | int | `100` | Page size (1–1000) |
| `offset` | int | `0` | Offset |
| `action` | string | — | Filter by action (`publish`, `yank`, `delete`, etc.) |
| `target` | string | `""` | Filter by target (e.g. `zlib==1.3.1`) |

### `GET /v1/audit/verify`

Verify the integrity of the audit hash chain. Auth: `admin`.

**Response** `200 OK`:

```json
{
  "ok": true,
  "message": "chain intact (15 entries)"
}
```

If tampering is detected: `409 Conflict` with `"ok": false`.

---

## Activity Feed

Every publish, yank, unyank, delete and nuke records one event per bundle
variant, in the same transaction as the change. The `/activity` page shows them
and updates live. Unlike the audit trail, the feed is public: anyone may read
it, except that a private org's events are shown only to its members and
admins. Cache-GC evictions are deletes with detail `cache GC` (actor: the admin
who ran the GC); a mirror evicting to fit its budget shows as `mirror-evict`, and
the yank-retention GC's nukes as `retention-gc`.

### `GET /v1/activity`

Newest first. Auth: none (a token only widens what a private org's member
sees; on a `require_auth_for_reads` server, a reader token).

| Param | Type | Default | Description |
|---|---|---|---|
| `kind` | string, repeatable | all | `publish`, `yank`, `unyank`, `delete`, `nuke` |
| `name` | string | — | Package name contains (case-insensitive) |
| `org` | string | — | Only this org's events (`""` = only events with no org) |
| `platform`, `arch` | string | — | Exact match |
| `actor` | string | — | Actor name contains (case-insensitive) |
| `max_id` | int | newest | Only events up to this id |
| `limit` | int | `50` | Page size (1–200) |
| `offset` | int | `0` | Offset |

**Response** `200 OK`:

```json
{
  "events": [
    {"id": 9123, "created_at": "2026-10-17T16:53:14Z", "kind": "yank",
     "name": "python312", "version": "3.12.10+cvc.14", "platform": "netbsd",
     "arch": "x86_64", "build_type": "release", "link": "shared",
     "org_slug": "", "actor": "joe", "size_bytes": 81234567, "detail": ""}
  ],
  "total": 9123,
  "max_id": 9123
}
```

`max_id` is the newest event the page was cut from. Pass it back with the next
`offset` to page through a stable snapshot while new events arrive. Events
created before the feed existed were reconstructed from the catalog and
tombstones (`detail: "backfilled"`); unyanks and deletes from before then
left no trace.

### `WS /v1/live/ws`

Pushes new activity events and builder changes to browser pages. The first
frame the client sends is a hello:

```json
{"type": "hello", "topics": ["activity", "builders", "builds"], "token": "cvctok_...",
 "log": {"job": 123, "offset": 0}}
```

`token` is optional, as for `GET /v1/activity`. It travels in the frame
rather than the URL so it stays out of access logs. `log` is optional: it
tails build job 123's log for this connection from byte `offset` (a page
resuming after a reconnect passes the last `next` it got). The server answers:

| Message | When |
|---|---|
| `{"type": "ready", "topics": [...], "latest_id": N}` | Subscribed. `latest_id` is the newest event; a page that loaded an older snapshot re-fetches |
| `{"type": "activity", "events": [...]}` | New events the viewer may see (`activity`) |
| `{"type": "builders", "builders": [...]}` | Every visible builder, once, on subscribe (`builders`) |
| `{"type": "builder", "builder": {...}}` | One builder changed (a heartbeat, a status change, a dispatch) |
| `{"type": "builder_removed", "id": N}` | A builder was unregistered |
| `{"type": "builds", "jobs": [...]}` | Build jobs that changed: submitted, dispatched, started, finished, cancelled, or their log grew (`builds`) |
| `{"type": "log", "job": N, "offset": B, "next": E, "data": "..."}` | The tailed log's bytes `B`..`E`, as text |
| `{"type": "log_reset", "job": N}` | The log was replaced (the job was retried); start over |
| `{"type": "log_end", "job": N, "status": "..."}` | The job finished and its log is complete (`not_found` if the viewer may not see it) |
| `{"type": "resync"}` | The client fell behind and messages were dropped; reload over REST |

Close codes: `4000` bad hello, `4001` invalid token (or reads require one),
`4004` no database backend, `1013` too many viewers. The server re-checks the
token and org membership every `CVCPKG_WS_REAUTH_INTERVAL` seconds (30). It
polls the database every `CVCPKG_LIVE_POLL_INTERVAL` seconds (2) while anyone
is connected, so changes made by another worker or process arrive within that
interval. Changes made in the serving process arrive at once.

---

## Organizations

### `POST /v1/orgs`

Create an organization. Auth: `publisher` or `admin`.

**Body**:

```json
{
  "slug": "my-team",
  "display_name": "My Team",
  "description": "optional description",
  "homepage": "https://example.com",
  "is_private": false
}
```

**Response** `201 Created`:

```json
{
  "slug": "my-team",
  "display_name": "My Team",
  "description": "optional description",
  "logo_url": "",
  "homepage": "https://example.com",
  "is_private": false,
  "storage_limit_bytes": 10737418240,
  "storage_used_bytes": 0,
  "created_at": "2026-05-25T12:00:00+00:00",
  "created_by": "alice"
}
```

The creator is automatically added as an **owner**.

**Errors**: `409` duplicate slug, `422` invalid slug format.

### `GET /v1/orgs`

List public organizations. No auth required.

**Query Parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `limit` | int | `100` | Page size (1–1000) |
| `offset` | int | `0` | Offset for pagination |

**Response** `200 OK`:

```json
{
  "total": 3,
  "organizations": [ OrgInfo, ... ]
}
```

Private organizations are excluded unless the caller is a member or admin.

### `GET /v1/orgs/{slug}`

Get organization details, members, and packages. No auth required for
public orgs; private orgs return `404` to non-members.

**Response** `200 OK`:

```json
{
  "org": { OrgInfo },
  "members": [
    {
      "token_name": "alice",
      "role": "owner",
      "added_at": "2026-05-25T12:00:00+00:00",
      "kind": "user"
    }
  ],
  "packages": [ PackageInfo, ... ]
}
```

### `PATCH /v1/orgs/{slug}`

Update organization settings. Auth: org owner or `admin`.

**Body** (all fields optional):

```json
{
  "display_name": "New Name",
  "description": "updated",
  "homepage": "https://example.com",
  "is_private": true,
  "storage_limit_bytes": 21474836480
}
```

Only admins can change `storage_limit_bytes`.

**Response** `200 OK`: Updated `OrgInfo`.

### `POST /v1/orgs/{slug}/logo`

Upload an organization logo. Auth: org owner or `admin`.

**Body**: `multipart/form-data` with a `file` field.

Accepted types: `image/png`, `image/jpeg`, `image/svg+xml`, `image/webp`.
Max size: 512 KB.

**Response** `200 OK`:

```json
{
  "message": "logo uploaded",
  "logo_url": "/v1/orgs/my-team/logo"
}
```

### `GET /v1/orgs/{slug}/logo`

Serve the organization logo. No auth required.

**Response**: `200 OK` with the image content and appropriate `Content-Type`.
`404` if no logo has been uploaded.

### `POST /v1/orgs/{slug}/members`

Add a member to the organization. Auth: any valid token whose holder is an
**org owner** of `{slug}`, or a global `admin`. (Org ownership is sufficient —
a global `reader` who owns the org may manage it.)

A member is named either by an **SSO username** (a *principal* — a person who
has signed in at least once) or by a **machine-token** name. The name must
already exist; a name matching neither is refused (`404`) rather than creating
an orphaned grant. A person's delegated tokens and browser sessions all present
as their username, so adding the username grants the role to all of them.

**Query Parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `token_name` | string | — | **(required)** SSO username or machine-token name to add |
| `role` | string | `member` | `member`, or `owner` (org admin — may manage members) |
| `principal_kind` | string | `auto` | `user` (must be an existing principal), `token` (must be a live machine token), or `auto` (either) |

**Response** `200 OK`:

```json
{
  "message": "added 'alice' to 'my-team' as owner"
}
```

**Errors**: `403` not an owner/admin, `404` org not found or the name is
neither a principal nor a live token, `409` already a member (or the named
principal is disabled), `422` invalid `principal_kind`.

### `DELETE /v1/orgs/{slug}/members/{token_name}`

Remove a member from the organization. Auth: org owner or `admin`.

**Response** `200 OK`:

```json
{
  "message": "removed 'alice' from 'my-team'"
}
```

**Errors**: `403` not an owner, `404` member not found.

### Publishing to an Organization

Pass `org` as a query parameter when publishing:

```
POST /v1/publish?name=my-lib&version=1.0.0&org=my-team
```

The server validates org membership and storage limits before accepting the
upload. Returns `403` if the publisher is not a member, or `413` if the
upload would exceed the org's storage limit.

---

## Webhooks

Event notifications delivered as HTTP POSTs.  All management endpoints
are `admin`-only and require the database backend.

Deliveries are JSON bodies of the form
`{"event": …, "timestamp": …, "data": {…}}` with headers
`X-CvcPkg-Event`, `X-CvcPkg-Delivery` (unique id), and
`X-CvcPkg-Signature: sha256=<hex>` — an HMAC-SHA256 of the body keyed by
the webhook's secret.  Failed deliveries are retried with backoff.
Events include the package lifecycle (`package.published`,
`package.yanked`, `package.unyanked`, `package.deleted`, `package.nuked`),
the `build.*` lifecycle (`build.started`, `build.completed`,
`build.succeeded`, `build.failed`, `build.cancelled`, `build.timed_out`,
`build.unschedulable`), and `builder.online` / `builder.offline`.  Subscribe
to `*` for every event.

A webhook with an `org_slug` receives only that org's package events, and a
global webhook (empty `org_slug`) only packages with no org, so a private org's
packages never reach another org's or a global endpoint.

`package.published` names one bundle (`name`, `version`, `platform`, `arch`,
`org`).  The other package events fire once per package version and org that
changed, and list the bundles that changed:

```json
{"event": "package.yanked", "timestamp": "2026-10-17T18:02:11Z",
 "data": {"name": "python312", "version": "3.12.10+cvc.14", "org": "",
          "variants": [{"platform": "netbsd", "arch": "x86_64",
                        "build_type": "release", "link": "shared"}],
          "count": 1, "actor": "joe"}}
```

A yank or unyank lists only the bundles whose state it changed; re-yanking an
already-yanked bundle fires nothing.  `package.deleted` and `package.nuked`
add `reason`:

| Event | `reason` | Fired by |
|---|---|---|
| `package.deleted` | `deleted` | `DELETE /v1/packages/{name}/{version}`, `DELETE /v1/packages/by-link/...`, the `/admin` delete button (actor `admin-ui`) |
| `package.deleted` | `gc` | `POST /v1/cache/gc`, `DELETE /v1/cache` |
| `package.deleted` | `mirror-evict` | a mirror evicting bundles to fit its storage budget |
| `package.nuked` | `manual` | `POST /v1/packages/{name}/{version}/nuke` |
| `package.nuked` | `retention` | the yank-retention GC (actor `retention-gc`) and `POST /v1/admin/gc/yanked` |

A mirror or edge following its upstream's yanks and nukes during a populate
sync does not fire these events.

### `POST /v1/webhooks`

Register a webhook.

**Body**: `url` (**required** — must be an http(s) URL resolving to a
public address), `events` (**required**, non-empty list), `org_slug`
(optional scope; empty = global).

### `GET /v1/webhooks`

List webhooks.  Optional `org_slug` filter, `limit` (1–1000), `offset`.

### `GET /v1/webhooks/{webhook_id}`

Get one webhook's details.

### `PATCH /v1/webhooks/{webhook_id}`

Update `url`, `events`, and/or `active`.

### `DELETE /v1/webhooks/{webhook_id}`

Delete a webhook.

### `POST /v1/webhooks/{webhook_id}/test`

Send a signed `webhook.test` payload to the endpoint now.  Returns the
delivery's status code, or `502` if delivery failed.

---

## Mirrors

Registry of downstream mirror servers.  See
[clusters-and-federation.md](clusters-and-federation.md) for how
mirroring works.

### `POST /v1/mirrors/register`

Register a mirror with the primary. Auth: `admin`.  Requires the
database backend; unavailable on a server that is itself in mirror mode.
Re-registering an existing URL clears a previous rejection and resets
health state.

**Body**: `url` (**required**, `http(s)://`), `display_name`, `contact`.

### `GET /v1/mirrors`

List healthy mirrors for client failover.  No auth required (unless the
server requires auth for reads).

### `GET /v1/mirrors/all`

List all mirrors including rejected and unhealthy ones. Auth: `admin`.

### `POST /v1/mirrors/reject`

Reject a mirror (query param `url`), removing it from the public list
while keeping it in the database for audit. Auth: `admin`.

### `DELETE /v1/mirrors`

Permanently remove a mirror (query param `url`). Auth: `admin`.

### `GET /v1/mirror/download/{filename}`

Only on a server running in mirror mode: proxy a package download from
the upstream, caching the archive locally for subsequent requests.

---

## Feed

### `GET /v1/feed.xml`

RSS 2.0 feed of the latest published packages.  Optional `limit`
(1–200, default 50).  No auth required (unless the server requires auth
for reads).

---

## Analytics & Telemetry

Aggregate download, bandwidth, and client-environment statistics.  This
is a summary — see
[analytics-and-telemetry.md](analytics-and-telemetry.md) for data
collection, privacy model, and CLI usage.

### `GET /v1/downloads/stats`

Daily download counts for charting (used by package pages).  No auth
required.  Params: `name` (empty = all packages), `days` (1–365,
default 30).

### `GET /v1/analytics/downloads`

Download totals and top packages. Auth: `admin`.  Params: `name`,
`days`, `limit`.

### `GET /v1/analytics/bandwidth`

Total bytes served plus a daily series. Auth: `admin`.  Params: `name`,
`days`.

### `GET /v1/analytics/platforms`

Download distribution by platform/arch and client version. Auth:
`admin`.  Param: `days`.

### `GET /v1/analytics/trends`

Zero-filled daily download buckets. Auth: `admin`.  Params: `name`,
`days`.

### `POST /v1/telemetry`

Accept an opt-in, anonymous client telemetry ping (sent only when
`CVCPKG_TELEMETRY=1` or via `cvcpkg telemetry send`).  No auth; rate
limited.  Returns `204`.

### `GET /v1/analytics/telemetry`

Aggregated telemetry summary: platform/python/client mix and CI share.
Auth: `admin`.  Param: `days`.

---

## Admin

### `GET /v1/admin/settings`

Current server-wide settings: `global_cache_storage_limit_bytes`,
`org_storage_limit_bytes`, `max_upload_bytes`, `rate_limit_rpm` (each the
value in force).  Auth: `admin`.

`settings` adds, for the two storage caps, where the value comes from:

```json
"settings": {
  "global_cache_storage_limit_bytes": {
    "value": 322122547200, "source": "db",
    "env_var": "CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES",
    "updated_at": "2026-12-13T20:00:00+00:00", "updated_by": "admin",
    "fallback": {"value": 268435456000, "source": "env"}
  },
  "org_storage_limit_bytes": {
    "value": 10737418240, "source": "default",
    "env_var": "CVCPKG_ORG_STORAGE_LIMIT_BYTES"
  }
}
```

`source` is `db` (an admin stored it), `env` (its env var), `default`, or
`runtime` (changed in memory on a mirror or a server without a database).
`fallback` is what applies again if the stored value is dropped.
`persistent` is `true` when a `PATCH` on this server is stored.

### `PATCH /v1/admin/settings`

Change the storage caps. Auth: `admin`.  `cvcpkg server settings set` and
`unset` call this.

**Body**: a JSON object with one or both of `global_cache_storage_limit_bytes`
(the cap on all non-yanked bytes, `0` = unlimited) and
`org_storage_limit_bytes` (the cap a new organization starts with).  Each is a
byte count, a size such as `"250GiB"`, or `null` to drop the stored value.
Any other key is a `422`.

On a server with a database that is not a mirror, the values are stored in the
`server_settings` table: they take effect at once, win over the env vars, and
survive restarts and deploys.  `null` drops the stored value, so the env var
(or the built-in default) applies again.  A mirror, or a server without a
database, changes the value in memory only, until the next restart, and
refuses `null`.  Each change writes one `admin_settings_update` audit entry.

To change one organization's cap, `PATCH /v1/orgs/{slug}` with
`storage_limit_bytes` (or `cvcpkg org set-storage-limit`).

### `POST /v1/admin/backup`

Trigger a database backup. Auth: `admin`.  Writes a timestamped
snapshot under `<state_dir>/backups` and returns its path and size; the
strategy depends on the backend (sqlite `VACUUM INTO`, `pg_dump`, or
`mysqldump`).  Requires the database backend.

### `GET /admin/oidc/login` / `GET /admin/oidc/callback`

Browser endpoints for the admin dashboard's OIDC single sign-on
(authorization-code flow with PKCE).  `404` unless an OIDC provider is
configured; only identities that map to the `admin` role get a
dashboard session.  See [oidc-identity.md](oidc-identity.md).

---

## Error Format

All errors return JSON:

```json
{
  "detail": "error description"
}
```

Standard HTTP status codes are used:

| Code | Meaning |
|---|---|
| `200` | Success |
| `401` | Authentication required |
| `403` | Forbidden (role too low) |
| `404` | Resource not found |
| `409` | Conflict (duplicate / tampered) |
| `413` | Payload too large |
| `429` | Rate limited |
| `500` | Internal server error |
