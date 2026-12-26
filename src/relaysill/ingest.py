import ipaddress
import os
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .db import Database, utcnow
from .model import (
    ATTRIBUTES,
    MAX_PAGE,
    MAX_POSITION,
    bounded,
    dump,
    fields,
    fingerprint,
    identifier,
    load_json,
    parse_event,
)

WIRE_LIMIT = 65_536
PAGE_BYTES = 2_000_000
PAGE_BUDGET = 40
HTTP_TIMEOUT = 5


@dataclass(frozen=True)
class Source:
    name: str
    adapter: str
    target: str
    kinds: frozenset[str]
    rank: int
    aliases: dict
    credential: str | None = None

    def contract(self):
        public = [
            self.adapter,
            self.target,
            sorted(self.kinds),
            self.rank,
            self.aliases,
            self.credential,
        ]
        return fingerprint(dump(public).encode())


class SourceFailure(ValueError):
    pass


class ConcurrentSync(SourceFailure):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _validate_url(target: str):
    try:
        endpoint = urlsplit(target)
        loopback = endpoint.hostname == "localhost"
        if endpoint.hostname and not loopback:
            try:
                loopback = ipaddress.ip_address(endpoint.hostname).is_loopback
            except ValueError:
                pass
        port = endpoint.port
        if (
            not endpoint.hostname
            or not target.isascii()
            or " " in target
            or chr(92) in target
            or "?" in target
            or "#" in target
            or endpoint.username is not None
            or endpoint.password is not None
            or endpoint.fragment
            or endpoint.query
            or port == 0
            or (endpoint.scheme != "https" and not (endpoint.scheme == "http" and loopback))
        ):
            raise ValueError
    except ValueError as exc:
        raise ValueError(
            "API target must be HTTPS or HTTP loopback, with no query or credentials"
        ) from exc


def load_config(path: Path) -> list[Source]:
    with path.open("rb") as stream:
        raw = stream.read(256_001)
    if len(raw) > 256_000:
        raise ValueError("configuration exceeds byte limit")
    entries = fields(load_json(raw), ("sources",))["sources"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 32:
        raise ValueError("configure 1 to 32 sources")
    result = []
    names = set()
    for entry in entries:
        fields(entry, ("name", "adapter", "target", "kinds", "rank", "aliases", "credential"))
        name = identifier(entry["name"])
        if name in names:
            raise ValueError("duplicate source name")
        names.add(name)
        adapter = identifier(entry["adapter"])
        target = entry["target"]
        if (
            not isinstance(target, str)
            or not 1 <= len(target) <= 2048
            or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in target)
        ):
            raise ValueError("invalid source target")
        credential = entry["credential"]
        if credential is not None:
            if (
                not isinstance(credential, str)
                or not re.fullmatch("[A-Z][A-Z0-9_]{0,63}", credential)
                or adapter != "http"
                or not target.startswith("https://")
            ):
                raise ValueError("credential must name an environment variable for an HTTPS API")
        if adapter == "http":
            _validate_url(target)
        elif adapter in ("ndjson", "sqlite"):
            target = str((path.parent / target).resolve())
        else:
            raise ValueError("unsupported source adapter")
        kinds = entry["kinds"]
        if (
            not isinstance(kinds, list)
            or not kinds
            or any(not isinstance(x, str) or x not in ATTRIBUTES for x in kinds)
            or len(set(kinds)) != len(kinds)
        ):
            raise ValueError("invalid source kinds")
        rank = bounded(entry["rank"], 0, 100)
        aliases = entry["aliases"]
        if not isinstance(aliases, dict) or set(aliases) - {
            "sku",
            "site",
            "supplier",
            "customer",
            "order",
        }:
            raise ValueError("invalid alias namespace")
        for mapping in aliases.values():
            if not isinstance(mapping, dict):
                raise ValueError("invalid alias mapping")
            for old, canonical in mapping.items():
                identifier(old)
                identifier(canonical)
                if canonical != old and canonical in mapping:
                    raise ValueError("aliases must map directly to a canonical identifier")
        result.append(Source(name, adapter, target, frozenset(kinds), rank, aliases, credential))
    return result


class Page(list):
    partial = False


def _file_page(source, cursor, anchor=None):
    if not Path(source.target).is_file():
        raise SourceFailure("source unavailable or not a regular file")
    with Path(source.target).open("rb") as stream:
        if cursor > stream.seek(0, os.SEEK_END):
            raise SourceFailure("file is shorter than its committed offset")
        if cursor:
            start = max(0, cursor - WIRE_LIMIT)
            stream.seek(start)
            tail = stream.read(cursor - start)
            if not tail.endswith(b"\n") or (
                anchor and fingerprint(tail[:-1].rsplit(b"\n", 1)[-1] + b"\n") != anchor
            ):
                raise SourceFailure("file checkpoint changed. Verify rotation before resuming.")
        stream.seek(cursor)
        page = Page()
        size = 0
        for _ in range(MAX_PAGE):
            line = stream.readline(WIRE_LIMIT + 1)
            if len(line) > WIRE_LIMIT:
                raise SourceFailure("file row exceeds framing limit")
            if not line.endswith(b"\n"):
                page.partial = bool(line)
                break
            size += len(line)
            if size > PAGE_BYTES:
                break
            page.append((stream.tell(), line))
        return page


def _database_page(source, cursor, anchor=None):
    location = Path(source.target).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(location, uri=True, timeout=3)) as conn:
        conn.execute("PRAGMA trusted_schema = OFF")
        conn.execute("PRAGMA query_only = ON")
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, WIRE_LIMIT + 4096)
        conn.execute("BEGIN")
        if cursor:
            check = conn.execute(
                "SELECT CAST(payload AS BLOB) FROM source_events WHERE sequence=?", (cursor,)
            ).fetchone()
            if check is None or (
                anchor and fingerprint((check[0] or b"")[: WIRE_LIMIT + 1]) != anchor
            ):
                raise SourceFailure(
                    "SQLite checkpoint changed. Verify sequence reset before resuming."
                )
        rows = conn.execute(
            """SELECT sequence, CAST(substr(CAST(payload AS BLOB),1,?) AS BLOB)
                               FROM source_events WHERE sequence > ?
                               ORDER BY sequence LIMIT ?""",
            (WIRE_LIMIT + 1, cursor, MAX_PAGE),
        )
        page = []
        size = 0
        for position, raw in rows:
            if not isinstance(raw, bytes):
                raw = b""
            size += len(raw)
            if size > PAGE_BYTES:
                break
            page.append((position, raw))
        return page


def _http_page(source, cursor, anchor=None):
    params = urlencode({"after": cursor, "limit": MAX_PAGE})
    request = Request(source.target + "?" + params, headers={"Accept": "application/json"})
    if source.credential:
        token = os.environ.get(source.credential, "")
        if not re.fullmatch(r"[!-~]{1,2048}", token):
            raise SourceFailure("API credential missing or invalid")
        request.add_header("Authorization", "Bearer " + token)
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=HTTP_TIMEOUT) as response:
        if response.status != 200:
            raise SourceFailure("API must return a complete page with HTTP 200")
        if response.headers.get_content_type() != "application/json":
            raise SourceFailure("API returned an unexpected content type")
        length = response.headers.get("Content-Length")
        deadline = time.monotonic() + HTTP_TIMEOUT * 2
        raw = bytearray()
        while len(raw) <= PAGE_BYTES:
            block = response.read1(min(65536, PAGE_BYTES + 1 - len(raw)))
            if not block:
                break
            if time.monotonic() > deadline:
                raise TimeoutError("API page timed out")
            raw.extend(block)
        if length is not None and int(length) != len(raw):
            raise SourceFailure("API response length does not match the page")
    if len(raw) > PAGE_BYTES:
        raise SourceFailure("API page exceeds byte limit")
    envelope = load_json(raw)
    if isinstance(envelope, dict) and "high_water" in envelope:
        high = bounded(envelope.pop("high_water"), cursor, MAX_POSITION)
    else:
        high = None
    items = fields(envelope, ("items",))["items"]
    if not isinstance(items, list) or len(items) > MAX_PAGE:
        raise SourceFailure("invalid API page size")
    result = []
    for item in items:
        fields(item, ("sequence", "event"))
        encoded = dump(item["event"]).encode()
        result.append((item["sequence"], encoded))
    if high is not None and (
        (not result and high > cursor)
        or (result and bounded(result[-1][0], 1, MAX_POSITION) > high)
    ):
        raise SourceFailure("API page disagrees with high water mark")
    return result


def fetch(source, cursor, anchor=None):
    adapter = {"ndjson": _file_page, "sqlite": _database_page, "http": _http_page}[source.adapter]
    try:
        for attempt in range(3):
            try:
                page = adapter(source, cursor, anchor)
                break
            except (OSError, HTTPException) as exc:
                if (
                    source.adapter != "http"
                    or attempt == 2
                    or (
                        isinstance(exc, HTTPError)
                        and exc.code not in (408, 429, 500, 502, 503, 504)
                    )
                ):
                    raise
                time.sleep(0.1 * (attempt + 1))
        last = cursor
        for sequence, _ in page:
            bounded(sequence, last + 1, MAX_POSITION)
            last = sequence
        return page
    except SourceFailure:
        raise
    except (OSError, sqlite3.Error, HTTPException, URLError, ValueError, RecursionError) as exc:
        raise SourceFailure(
            "source unavailable or page does not match the connector contract"
        ) from exc


def _ensure_source(db, source):
    with db.connect(write=True) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO sources(name,contract) VALUES (?,?)",
            (source.name, source.contract()),
        )
        row = conn.execute(
            "SELECT contract,cursor,anchor FROM sources WHERE name=?", (source.name,)
        ).fetchone()
        if row["contract"] != source.contract():
            message = "source contract changed. Verify the original configuration before resuming."
            conn.execute(
                "UPDATE sources SET checked_at=?, failure=?, complete=0 WHERE name=?",
                (utcnow(), message, source.name),
            )
            return None
        conn.execute(
            "UPDATE sources SET adapter=?,checked_at=?,complete=0 WHERE name=?",
            (source.adapter, utcnow(), source.name),
        )
        return row["cursor"], row["anchor"]


def commit_page(db: Database, source: Source, cursor: int, page, *, fault=None):
    parsed = []
    for position, raw in page:
        try:
            parsed.append((position, raw, parse_event(raw, source.kinds, source.aliases), None))
        except ValueError as exc:
            parsed.append((position, raw, None, str(exc)))
    totals = {"accepted": 0, "duplicates": 0, "quarantined": 0}
    now = utcnow()
    with db.connect(write=True) as conn:
        current = conn.execute(
            "SELECT cursor,contract FROM sources WHERE name=?", (source.name,)
        ).fetchone()
        if not current or current["cursor"] != cursor or current["contract"] != source.contract():
            raise ConcurrentSync("checkpoint changed while reading the source")
        next_cursor = cursor
        observed = None
        for pos, raw, event, issue in parsed:
            bounded(pos, next_cursor + 1, MAX_POSITION)
            next_cursor = pos
            if event:
                previous = conn.execute(
                    "SELECT original FROM observations WHERE source=? AND event_id=?",
                    (source.name, event.event_id),
                ).fetchone()
                if previous and previous["original"] == event.original:
                    totals["duplicates"] += 1
                    continue
                if previous:
                    issue = "event identity reused with different content"
                else:
                    entity = event.entity
                    if event.kind in ("inbound", "finance", "support"):
                        entity = source.name + "/" + entity
                    conn.execute(
                        """INSERT INTO observations
                        (source,position,event_id,kind,entity,effective,recorded,rank,data,original)
                        VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (
                            source.name,
                            pos,
                            event.event_id,
                            event.kind,
                            entity,
                            event.effective,
                            now,
                            source.rank,
                            dump(event.data),
                            event.original,
                        ),
                    )
                    observed = max(observed or "", event.effective)
                    totals["accepted"] += 1
                    continue
            conn.execute(
                "INSERT INTO quarantine VALUES (?,?,?,?,?)",
                (source.name, pos, issue, fingerprint(raw), now),
            )
            totals["quarantined"] += 1
        if fault:
            fault()
        conn.execute(
            """UPDATE sources
                        SET cursor=?, checked_at=?, success_at=?, failure=NULL,
                            batches=batches+?, duplicates=duplicates+?, complete=?,
                            anchor=coalesce(?,anchor),
                            observed_at=CASE WHEN observed_at IS NULL OR observed_at<? THEN ? ELSE observed_at END WHERE name=?""",
            (
                next_cursor,
                now,
                now,
                bool(page),
                totals["duplicates"],
                not page and not getattr(page, "partial", False),
                fingerprint(page[-1][1]) if page else None,
                observed,
                observed,
                source.name,
            ),
        )
    return next_cursor, totals


def sync(db, source, *, page_budget=PAGE_BUDGET, fault=None):
    bounded(page_budget, 1, PAGE_BUDGET)
    checkpoint = _ensure_source(db, source)
    if checkpoint is None:
        raise SourceFailure(
            "source contract changed. Verify the original configuration before resuming."
        )
    cursor, anchor = checkpoint
    totals = {"accepted": 0, "duplicates": 0, "quarantined": 0}
    for _ in range(page_budget):
        try:
            page = fetch(source, cursor, anchor)
        except SourceFailure as exc:
            with db.connect(write=True) as conn:
                conn.execute(
                    """UPDATE sources SET checked_at=?, failure=?, complete=0
                                WHERE name=? AND cursor=?""",
                    (utcnow(), str(exc), source.name, cursor),
                )
            raise
        cursor, batch = commit_page(db, source, cursor, page, fault=fault)
        if page:
            anchor = fingerprint(page[-1][1])
        for key, value in batch.items():
            totals[key] += value
        if not page:
            return {"cursor": cursor, "caught_up": not getattr(page, "partial", False), **totals}
    return {"cursor": cursor, "caught_up": False, **totals}
