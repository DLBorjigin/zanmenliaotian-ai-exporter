"""Read-only, export-scoped lookup across authorized voice databases."""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
import sqlite3

from .chat_data import _columns, _connect, _quote, _tables


class VoiceLookup:
    def __init__(self, databases: list[Path], resources: ExitStack):
        self.stats: list[dict] = []
        self._queries = []
        for path in databases:
            connection = _connect(path)
            resources.callback(connection.close)
            info = {"status": "missing_table", "rows": None, "matched_messages": 0}
            self.stats.append(info)
            table = _tables(connection).get("voiceinfo")
            if not table:
                continue
            columns = _columns(connection, table)
            name = _quote(table)
            info["rows"] = connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            server = columns.get("svr_id") or columns.get("server_id")
            if not server or not {"local_id", "voice_data"} <= columns.keys():
                info["status"] = "missing_columns"
                continue
            info["status"] = "ready"
            where = f"local_id = ? AND {_quote(server)} = ?"
            sql = f"SELECT voice_data FROM {name} WHERE {where}"
            # Avoid a full table scan per message on unindexed shards. Keep only
            # identifiers in memory, and recheck both IDs before reading a blob.
            plan = connection.execute("EXPLAIN QUERY PLAN " + sql, (1, 1))
            rows = None
            if any(row[3].startswith("SCAN ") for row in plan) and "_rowid_" not in columns:
                try:
                    cursor = connection.execute(
                        f"SELECT local_id, {_quote(server)}, _rowid_ FROM {name}"
                    )
                except sqlite3.OperationalError as exc:
                    if "no such column: _rowid_" not in str(exc):
                        raise
                else:
                    rows = {}
                    for local, remote, rowid in cursor:
                        try:
                            key = (int(local), int(remote))
                        except (TypeError, ValueError, OverflowError):
                            continue
                        rows.setdefault(key, []).append(rowid)
                    sql += " AND _rowid_ = ?"
            self._queries.append((connection, sql, rows, info))

    def lookup(self, local: int, server: int) -> tuple[str, bytes | None]:
        if not local or not server:
            return "voice_id_missing", None
        data = None
        found = conflict = False
        for connection, sql, rows, info in self._queries:
            key = (local, server)
            params = [key] if rows is None else ((*key, i) for i in rows.get(key, ()))
            matched = False
            for args in params:
                for (blob,) in connection.execute(sql, args):
                    found = True
                    if not isinstance(blob, bytes) or not blob:
                        continue
                    if blob.startswith(b"\x02#!SILK_V3"):
                        blob = blob[1:]
                    matched = True
                    if data is not None and data != blob:
                        conflict = True
                    data = blob
            if matched:
                info["matched_messages"] += 1
        if conflict:
            return "ambiguous_voice_match", None
        if data is not None:
            return "packaged", data
        if len(self._queries) != len(self.stats):
            return "voice_schema_incomplete", None
        return ("voice_data_missing" if found else "not_found"), None
