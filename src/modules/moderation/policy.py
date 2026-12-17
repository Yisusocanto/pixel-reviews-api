import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from src.core.exceptions import ConflictError
from src.schemas.moderation import (
    VERDICT_STATUS_MAP,
    Judge,
    ModerationInfo,
    ModerationStatus,
    Verdict,
)


class ModerationRecordLike(Protocol):
    content_version: int
    judge: Judge


@dataclass(frozen=True, slots=True)
class VerdictDecision:
    result: Literal["applied", "stale", "duplicate"]
    new_status: ModerationStatus | None = None
    new_reason: str | None = None
    new_moderated_version: int | None = None


@dataclass(frozen=True, slots=True)
class AdminDecision:
    verdict: Verdict
    new_status: ModerationStatus
    reason: str | None
    moderated_version: int


@dataclass(frozen=True, slots=True)
class ContentEditDecision:
    new_content_version: int
    new_status: ModerationStatus
    new_moderated_version: int | None
    should_enqueue: bool


def evaluate_worker_verdict(
    content_version: int,
    moderated_version: int,
    incoming_version: int,
    verdict: Verdict,
    reason: str | None,
) -> VerdictDecision:
    if incoming_version != content_version:
        return VerdictDecision(result="stale")

    if incoming_version == moderated_version:
        return VerdictDecision(result="duplicate")

    return VerdictDecision(
        result="applied",
        new_status=VERDICT_STATUS_MAP.get(verdict, ModerationStatus.NEEDS_REVIEW),
        new_reason=reason if verdict != Verdict.APPROVE else None,
        new_moderated_version=incoming_version,
    )


def evaluate_admin_decision(
    content_version: int,
    expected_version: int,
    decision: Literal["approve", "reject"],
    requested_reason: str | None,
    current_reason: str | None,
    entity_label: str,
) -> AdminDecision:
    if expected_version != content_version:
        raise ConflictError(f"{entity_label} content was modified by the author. Please reload.")

    if decision == "approve":
        return AdminDecision(
            verdict=Verdict.APPROVE,
            new_status=ModerationStatus.APPROVED,
            reason=None,
            moderated_version=content_version,
        )

    return AdminDecision(
        verdict=Verdict.REJECT,
        new_status=ModerationStatus.REJECTED,
        reason=requested_reason or current_reason or "policy_violation",
        moderated_version=content_version,
    )


def evaluate_content_edit(
    current_status: ModerationStatus,
    current_content_version: int,
    has_text: bool,
) -> ContentEditDecision:
    next_version = current_content_version + 1
    if not has_text:
        return ContentEditDecision(
            new_content_version=next_version,
            new_status=ModerationStatus.APPROVED,
            new_moderated_version=next_version,
            should_enqueue=False,
        )

    next_status = (
        ModerationStatus.REJECTED
        if current_status == ModerationStatus.REJECTED
        else ModerationStatus.PENDING
    )
    return ContentEditDecision(
        new_content_version=next_version,
        new_status=next_status,
        new_moderated_version=None,
        should_enqueue=True,
    )


def can_appeal_content(
    moderation_status: ModerationStatus,
    content_version: int,
    moderated_version: int,
    history: Sequence[ModerationRecordLike],
) -> bool:
    if moderation_status != ModerationStatus.REJECTED or content_version != moderated_version:
        return False

    already_appealed_or_decided = any(
        m.content_version == content_version and m.judge in (Judge.USER_APPEAL, Judge.ADMIN)
        for m in history
    )
    return not already_appealed_or_decided


def build_owner_moderation_info(
    owner_id: uuid.UUID,
    viewer_id: uuid.UUID | None,
    moderation_status: ModerationStatus,
    moderation_reason: str | None,
    content_version: int,
    moderated_version: int,
    history: Sequence[ModerationRecordLike],
) -> ModerationInfo | None:
    if viewer_id is None or owner_id != viewer_id:
        return None

    return ModerationInfo(
        status=moderation_status,
        reason=moderation_reason,
        can_appeal=can_appeal_content(
            moderation_status=moderation_status,
            content_version=content_version,
            moderated_version=moderated_version,
            history=history,
        ),
    )


def is_version_appealed(
    content_version: int,
    history: Sequence[ModerationRecordLike],
) -> bool:
    return any(
        m.content_version == content_version and m.judge == Judge.USER_APPEAL for m in history
    )
