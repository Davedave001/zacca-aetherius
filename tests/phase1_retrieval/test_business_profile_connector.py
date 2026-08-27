"""Build Phase 1 extension — MSME business-profile connector.

Confidence must track the field study's own record-keeping reliability finding, not any
outcome judgement about the borrower.
"""

from __future__ import annotations

from zacca_dcs.governance.consent import ConsentRecord
from zacca_dcs.retrieval.connectors.business_profile import BusinessProfileConnector


def _consent() -> ConsentRecord:
    return ConsentRecord(
        subject_pseudo_id="b1", lawful_basis="consent", scope=["business_profile"], granted=True
    )


def test_pos_records_are_higher_confidence_than_notebook() -> None:
    connector = BusinessProfileConnector(
        profiles={
            "b1": {"business_type": "retail_kiosk", "location": "Ngong", "record_keeping_method": "pos"},
            "b2": {"business_type": "mama_mboga", "location": "Ngong", "record_keeping_method": "notebook"},
        }
    )
    pos_result = connector.retrieve(consent=_consent(), application_id="b1")
    notebook_result = connector.retrieve(consent=_consent(), application_id="b2")
    assert pos_result.confidence > notebook_result.confidence
    assert pos_result.confidence == 0.9
    assert notebook_result.confidence == 0.5


def test_no_records_at_all_is_lowest_confidence() -> None:
    connector = BusinessProfileConnector(
        profiles={"b1": {"business_type": "hardware", "location": "Korompoi", "record_keeping_method": "none"}}
    )
    result = connector.retrieve(consent=_consent(), application_id="b1")
    assert result.confidence == 0.2


def test_unknown_borrower_is_zero_confidence_not_an_error() -> None:
    connector = BusinessProfileConnector(profiles={})
    result = connector.retrieve(consent=_consent(), application_id="unknown")
    assert result.confidence == 0.0
    assert result.metadata["found"] is False


def test_profile_fields_pass_through_for_downstream_seasonal_adjustment() -> None:
    connector = BusinessProfileConnector(
        profiles={
            "b1": {
                "business_type": "food_vendor",
                "location": "Kitengela",
                "record_keeping_method": "app",
                "low_season_months": [4, 11],
                "low_season_factor": 0.6,
            }
        }
    )
    result = connector.retrieve(consent=_consent(), application_id="b1")
    assert result.payload["low_season_months"] == [4, 11]
    assert result.payload["low_season_factor"] == 0.6
