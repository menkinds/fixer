"""Copy a Google Tasks JSON snapshot into FIXER. Copy only.

This module reads no Google service. It does not call tachikoma, a hook, or Lucy.
Imported rows have triage NULL, so they are never eligible for dispatch.
"""

import uuid
from datetime import datetime, timezone

from . import db

KEY_PREFIX = "gtasks:"


class SnapshotError(ValueError):
    """The JSON has no list of task lists."""


def lane_for_list(title: str) -> str | None:
    t = title.strip().lower()
    if t.startswith("menkinds/"):
        return "personal"
    if t == "halo":
        return "company"
    return None


def _iso(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _lists(data) -> list[dict]:
    if isinstance(data, dict):
        data = data.get("lists") if isinstance(data.get("lists"), list) else data.get("items")
    if not isinstance(data, list):
        raise SnapshotError("snapshot must hold a list of task lists")
    return [x for x in data if isinstance(x, dict)]


def _tasks(lst: dict) -> list:
    for key in ("tasks", "items"):
        if isinstance(lst.get(key), list):
            return lst[key]
    return []


def build_report(data, dry_run: bool = False) -> dict:
    """Import the snapshot (or only plan it when dry_run). Return the report."""
    lists = _lists(data)
    report: dict = {
        "dry_run": dry_run, "lists": [], "skipped_unknown_list": [], "skipped_tasks": [],
        "missing_notes": [], "title_differs": [], "title_collisions": [], "parent_tasks": [],
        "titles": {"personal": {}, "company": {}},
        "totals": {"source": 0, "imported": 0, "already": 0, "skipped": 0},
    }
    with db.immediate() as conn:
        seen: set[str] = set()
        for lst in lists:
            list_title = _text(lst.get("title"))
            tasks = [t for t in _tasks(lst)]
            lane = lane_for_list(list_title)
            entry = {"list": list_title, "lane": lane, "source": len(tasks), "imported": 0, "already": 0, "skipped": 0}
            report["lists"].append(entry)
            report["totals"]["source"] += len(tasks)
            if lane is None:
                entry["skipped"] = len(tasks)
                report["totals"]["skipped"] += len(tasks)
                report["skipped_unknown_list"].append({"list": list_title, "tasks": len(tasks)})
                continue
            titles = report["titles"][lane].setdefault(list_title, [])
            for t in tasks:
                gid = _text(t.get("id")) if isinstance(t, dict) else ""
                title = _text(t.get("title")) if isinstance(t, dict) else ""
                if not isinstance(t, dict) or t.get("deleted") is True or not gid or not title:
                    reason = "deleted" if isinstance(t, dict) and t.get("deleted") is True else "missing id or title"
                    entry["skipped"] += 1
                    report["totals"]["skipped"] += 1
                    report["skipped_tasks"].append({"list": list_title, "id": gid or None, "title": title or None,
                                                    "reason": reason})
                    continue
                if _text(t.get("parent")):
                    report["parent_tasks"].append({"list": list_title, "title": title})
                key = KEY_PREFIX + gid
                row = conn.execute("SELECT title FROM tasks WHERE source_key = ?", (key,)).fetchone()
                if row is not None or key in seen:
                    entry["already"] += 1
                    report["totals"]["already"] += 1
                    titles.append({"title": title, "result": "already"})
                    if row is not None and row[0] != title:
                        report["title_differs"].append({"list": list_title, "source_title": title,
                                                        "fixer_title": row[0]})
                    continue
                seen.add(key)
                notes = t.get("notes")
                body = notes if isinstance(notes, str) and notes.strip() else None
                if body is None:
                    report["missing_notes"].append({"list": list_title, "title": title})
                if conn.execute("SELECT 1 FROM tasks WHERE lane = ? AND title = ? AND source_key IS NULL",
                                (lane, title)).fetchone():
                    report["title_collisions"].append({"list": list_title, "title": title})
                due = t.get("due") if _iso(t.get("due")) else None
                stamp = _iso(t.get("updated")) or _iso(t.get("created"))
                now = stamp.astimezone(timezone.utc).isoformat(timespec="seconds") if stamp else db._now()
                status = "archived" if _text(t.get("status")) == "completed" else "new"
                if not dry_run:
                    conn.execute(
                        "INSERT INTO tasks (id, lane, title, body, status, triage, source_key, due,"
                        " created_at, updated_at) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)",
                        (uuid.uuid4().hex, lane, title, body, status, key, due, now, now))
                entry["imported"] += 1
                report["totals"]["imported"] += 1
                titles.append({"title": title, "result": "imported", "status": status})
    return report
