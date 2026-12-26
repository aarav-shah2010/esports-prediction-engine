"""Fail-closed data-quality checks for raw market/match records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Mapping


@dataclass(frozen=True)
class QualityIssue:
    code: str
    record_id: str
    detail: str


@dataclass(frozen=True)
class QualityReport:
    total: int
    valid: int
    issues: tuple[QualityIssue, ...]

    @property
    def pass_rate(self) -> float:
        return self.valid / self.total if self.total else 0.0


def inspect_market_rows(rows: Iterable[Mapping[str, object]]) -> QualityReport:
    issues: list[QualityIssue] = []
    seen: set[str] = set()
    total = valid = 0
    for row in rows:
        total += 1
        record_id = str(row.get("ticker") or row.get("market_id") or f"row-{total}")
        row_issues: list[QualityIssue] = []
        if record_id in seen:
            row_issues.append(QualityIssue("duplicate_id", record_id, "identifier repeated"))
        seen.add(record_id)
        if not row.get("title") and not row.get("question"):
            row_issues.append(QualityIssue("missing_question", record_id, "question/title missing"))
        for field in ("yes_bid_dollars", "yes_ask_dollars"):
            if row.get(field) not in (None, ""):
                try:
                    value = float(row[field])
                    if not 0 <= value <= 1:
                        row_issues.append(QualityIssue("invalid_price", record_id, field))
                except (TypeError, ValueError):
                    row_issues.append(QualityIssue("invalid_price", record_id, field))
        parsed_times: dict[str, datetime] = {}
        for field in ("open_time", "close_time"):
            value = row.get(field)
            if value in (None, ""):
                continue
            try:
                parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
            except (TypeError, ValueError):
                row_issues.append(QualityIssue("invalid_timestamp", record_id, field))
                continue
            if parsed.tzinfo is None:
                row_issues.append(QualityIssue("naive_timestamp", record_id, field))
                continue
            parsed_times[field] = parsed
        if "open_time" in parsed_times and "close_time" in parsed_times and parsed_times["close_time"] < parsed_times["open_time"]:
            row_issues.append(QualityIssue("time_order", record_id, "close_time precedes open_time"))
        if row_issues:
            issues.extend(row_issues)
        else:
            valid += 1
    return QualityReport(total, valid, tuple(issues))


def inspect_match_rows(rows: Iterable[Mapping[str, object]]) -> QualityReport:
    """Validate normalized match labels before feature generation."""

    issues: list[QualityIssue] = []
    seen: set[str] = set()
    total = valid = 0
    for row in rows:
        total += 1
        record_id = str(row.get("match_id") or row.get("id") or f"match-{total}")
        row_issues: list[QualityIssue] = []
        if record_id in seen:
            row_issues.append(QualityIssue("duplicate_id", record_id, "match identifier repeated"))
        seen.add(record_id)
        team_a = str(row.get("team_a") or "").strip()
        team_b = str(row.get("team_b") or "").strip()
        winner = str(row.get("winner") or "").strip()
        if not team_a or not team_b or not winner:
            row_issues.append(QualityIssue("missing_participant", record_id, "team_a/team_b/winner required"))
        elif team_a == team_b:
            row_issues.append(QualityIssue("same_participant", record_id, "team_a equals team_b"))
        elif winner not in {team_a, team_b}:
            row_issues.append(QualityIssue("winner_not_participant", record_id, "winner is not team_a or team_b"))
        raw_time = row.get("played_at") or row.get("timestamp")
        if raw_time in (None, ""):
            row_issues.append(QualityIssue("missing_timestamp", record_id, "played_at/timestamp required"))
        else:
            try:
                parsed = datetime.fromisoformat(str(raw_time).strip().replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    row_issues.append(QualityIssue("naive_timestamp", record_id, "match timestamp lacks timezone"))
            except (TypeError, ValueError):
                row_issues.append(QualityIssue("invalid_timestamp", record_id, "match timestamp is not ISO-8601"))
        score_a, score_b = row.get("score_a"), row.get("score_b")
        if score_a not in (None, "") or score_b not in (None, ""):
            try:
                numeric_a, numeric_b = float(score_a), float(score_b)
                if numeric_a < 0 or numeric_b < 0:
                    row_issues.append(QualityIssue("negative_score", record_id, "scores cannot be negative"))
                elif numeric_a == numeric_b:
                    row_issues.append(QualityIssue("tied_score", record_id, "winner label is ambiguous for a tied score"))
            except (TypeError, ValueError):
                row_issues.append(QualityIssue("invalid_score", record_id, "scores must be numeric"))
        if row_issues:
            issues.extend(row_issues)
        else:
            valid += 1
    return QualityReport(total, valid, tuple(issues))


def inspect_fixture_rows(rows: Iterable[Mapping[str, object]]) -> QualityReport:
    """Check upcoming fixture identity, schedule, and cancellation integrity."""

    issues: list[QualityIssue] = []
    fingerprints: dict[str, tuple[str, str, str]] = {}
    total = valid = 0
    for row in rows:
        total += 1
        record_id = str(row.get("match_id") or row.get("id") or f"fixture-{total}")
        row_issues: list[QualityIssue] = []
        team_a = str(row.get("team_a_id") or "").strip()
        team_b = str(row.get("team_b_id") or "").strip()
        raw_time = row.get("scheduled_start") or row.get("start_time")
        parsed_time: datetime | None = None
        if not team_a or not team_b:
            row_issues.append(QualityIssue("missing_participant", record_id, "stable team IDs are required"))
        elif team_a == team_b:
            row_issues.append(QualityIssue("same_participant", record_id, "team IDs must be distinct"))
        if raw_time in (None, ""):
            row_issues.append(QualityIssue("missing_timestamp", record_id, "scheduled start is required"))
        else:
            try:
                parsed_time = datetime.fromisoformat(str(raw_time).strip().replace("Z", "+00:00"))
                if parsed_time.tzinfo is None:
                    row_issues.append(QualityIssue("naive_timestamp", record_id, "scheduled start lacks timezone"))
            except (TypeError, ValueError):
                row_issues.append(QualityIssue("invalid_timestamp", record_id, "scheduled start is not ISO-8601"))
        status = str(row.get("status") or "scheduled").casefold()
        if status in {"canceled", "cancelled", "postponed"}:
            row_issues.append(QualityIssue("inactive_fixture", record_id, status))
        fingerprint = (team_a, team_b, parsed_time.isoformat() if parsed_time else str(raw_time))
        previous = fingerprints.get(record_id)
        if previous is not None:
            code = "duplicate_id" if previous == fingerprint else "conflicting_revision"
            detail = "fixture repeated" if previous == fingerprint else "same match ID has different teams or scheduled time"
            row_issues.append(QualityIssue(code, record_id, detail))
        else:
            fingerprints[record_id] = fingerprint
        if row_issues:
            issues.extend(row_issues)
        else:
            valid += 1
    return QualityReport(total, valid, tuple(issues))
