import uuid
from dataclasses import dataclass

import pytest

from src.core.exceptions import ConflictError
from src.modules.moderation.policy import (
    build_owner_moderation_info,
    can_appeal_content,
    evaluate_admin_decision,
    evaluate_content_edit,
    evaluate_worker_verdict,
    is_version_appealed,
)
from src.schemas.moderation import Judge, ModerationStatus, Verdict


@dataclass(frozen=True)
class StubModerationRecord:
    content_version: int
    judge: Judge


def test_evaluate_worker_verdict_handles_stale_duplicate_and_outcomes() -> None:
    stale = evaluate_worker_verdict(
        content_version=2,
        moderated_version=1,
        incoming_version=1,
        verdict=Verdict.APPROVE,
        reason=None,
    )
    assert stale.result == "stale"
    assert stale.new_status is None

    duplicate = evaluate_worker_verdict(
        content_version=2,
        moderated_version=2,
        incoming_version=2,
        verdict=Verdict.REJECT,
        reason="spam",
    )
    assert duplicate.result == "duplicate"

    approved = evaluate_worker_verdict(
        content_version=2,
        moderated_version=1,
        incoming_version=2,
        verdict=Verdict.APPROVE,
        reason="ignored_on_approve",
    )
    assert approved.result == "applied"
    assert approved.new_status == ModerationStatus.APPROVED
    assert approved.new_reason is None
    assert approved.new_moderated_version == 2

    rejected = evaluate_worker_verdict(
        content_version=2,
        moderated_version=1,
        incoming_version=2,
        verdict=Verdict.REJECT,
        reason="harassment",
    )
    assert rejected.result == "applied"
    assert rejected.new_status == ModerationStatus.REJECTED
    assert rejected.new_reason == "harassment"

    doubt = evaluate_worker_verdict(
        content_version=2,
        moderated_version=1,
        incoming_version=2,
        verdict=Verdict.DOUBT,
        reason="borderline",
    )
    assert doubt.result == "applied"
    assert doubt.new_status == ModerationStatus.NEEDS_REVIEW
    assert doubt.new_reason == "borderline"


def test_evaluate_admin_decision_validates_version_and_reason_fallbacks() -> None:
    with pytest.raises(ConflictError, match="Review content was modified"):
        evaluate_admin_decision(
            content_version=3,
            expected_version=2,
            decision="approve",
            requested_reason=None,
            current_reason=None,
            entity_label="Review",
        )

    approved = evaluate_admin_decision(
        content_version=3,
        expected_version=3,
        decision="approve",
        requested_reason="ignored",
        current_reason="previous_reason",
        entity_label="Comment",
    )
    assert approved.verdict == Verdict.APPROVE
    assert approved.new_status == ModerationStatus.APPROVED
    assert approved.reason is None
    assert approved.moderated_version == 3

    rejected_explicit = evaluate_admin_decision(
        content_version=3,
        expected_version=3,
        decision="reject",
        requested_reason="hate_speech",
        current_reason="spam",
        entity_label="Review",
    )
    assert rejected_explicit.verdict == Verdict.REJECT
    assert rejected_explicit.new_status == ModerationStatus.REJECTED
    assert rejected_explicit.reason == "hate_speech"

    rejected_current = evaluate_admin_decision(
        content_version=3,
        expected_version=3,
        decision="reject",
        requested_reason=None,
        current_reason="spam",
        entity_label="Review",
    )
    assert rejected_current.reason == "spam"

    rejected_default = evaluate_admin_decision(
        content_version=3,
        expected_version=3,
        decision="reject",
        requested_reason=None,
        current_reason=None,
        entity_label="Comment",
    )
    assert rejected_default.reason == "policy_violation"


def test_evaluate_content_edit_transitions() -> None:
    cleared = evaluate_content_edit(
        current_status=ModerationStatus.REJECTED,
        current_content_version=2,
        has_text=False,
    )
    assert cleared.new_content_version == 3
    assert cleared.new_status == ModerationStatus.APPROVED
    assert cleared.new_moderated_version == 3
    assert cleared.should_enqueue is False

    edited_approved = evaluate_content_edit(
        current_status=ModerationStatus.APPROVED,
        current_content_version=1,
        has_text=True,
    )
    assert edited_approved.new_content_version == 2
    assert edited_approved.new_status == ModerationStatus.PENDING
    assert edited_approved.new_moderated_version is None
    assert edited_approved.should_enqueue is True

    edited_rejected = evaluate_content_edit(
        current_status=ModerationStatus.REJECTED,
        current_content_version=1,
        has_text=True,
    )
    assert edited_rejected.new_content_version == 2
    assert edited_rejected.new_status == ModerationStatus.REJECTED
    assert edited_rejected.should_enqueue is True


def test_can_appeal_owner_info_and_is_version_appealed() -> None:
    owner_id = uuid.uuid7()
    other_id = uuid.uuid7()

    assert (
        can_appeal_content(
            moderation_status=ModerationStatus.APPROVED,
            content_version=1,
            moderated_version=1,
            history=[],
        )
        is False
    )
    assert (
        can_appeal_content(
            moderation_status=ModerationStatus.REJECTED,
            content_version=2,
            moderated_version=1,
            history=[],
        )
        is False
    )
    assert (
        can_appeal_content(
            moderation_status=ModerationStatus.REJECTED,
            content_version=2,
            moderated_version=2,
            history=[StubModerationRecord(content_version=1, judge=Judge.USER_APPEAL)],
        )
        is True
    )
    assert (
        can_appeal_content(
            moderation_status=ModerationStatus.REJECTED,
            content_version=2,
            moderated_version=2,
            history=[StubModerationRecord(content_version=2, judge=Judge.USER_APPEAL)],
        )
        is False
    )
    assert (
        can_appeal_content(
            moderation_status=ModerationStatus.REJECTED,
            content_version=2,
            moderated_version=2,
            history=[StubModerationRecord(content_version=2, judge=Judge.ADMIN)],
        )
        is False
    )

    assert (
        build_owner_moderation_info(
            owner_id=owner_id,
            viewer_id=None,
            moderation_status=ModerationStatus.REJECTED,
            moderation_reason="spam",
            content_version=1,
            moderated_version=1,
            history=[],
        )
        is None
    )
    assert (
        build_owner_moderation_info(
            owner_id=owner_id,
            viewer_id=other_id,
            moderation_status=ModerationStatus.REJECTED,
            moderation_reason="spam",
            content_version=1,
            moderated_version=1,
            history=[],
        )
        is None
    )

    owner_info = build_owner_moderation_info(
        owner_id=owner_id,
        viewer_id=owner_id,
        moderation_status=ModerationStatus.REJECTED,
        moderation_reason="spam",
        content_version=1,
        moderated_version=1,
        history=[StubModerationRecord(content_version=1, judge=Judge.AI_MODEL)],
    )
    assert owner_info is not None
    assert owner_info.status == ModerationStatus.REJECTED
    assert owner_info.reason == "spam"
    assert owner_info.can_appeal is True

    assert (
        is_version_appealed(
            content_version=2,
            history=[StubModerationRecord(content_version=1, judge=Judge.USER_APPEAL)],
        )
        is False
    )
    assert (
        is_version_appealed(
            content_version=2,
            history=[StubModerationRecord(content_version=2, judge=Judge.USER_APPEAL)],
        )
        is True
    )
