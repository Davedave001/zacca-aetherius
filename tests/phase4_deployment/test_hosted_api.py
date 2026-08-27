"""Build Phase 4 — hosted-mode API.

NOT gated behind a validated pilot (see app.py's own docstring for why: local-agent
mode and the dashboard are gated, this thin exposure of Phases 0-3 is what a hosted
pilot needs to exist in the first place). Every endpoint must return flags/graphs/risk
maps plus an audit-trail id — never a score or a decision (CLEANROOM.md §3).
"""

from __future__ import annotations

import builtins

import pytest
from fastapi.testclient import TestClient

from zacca_dcs.deployment.api.app import (
    CascadeRiskRequest,
    ContradictionRequest,
    _cascade_risk_response,
    create_app,
)

client = TestClient(create_app())


def test_healthz() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_fraud_ring_endpoint_detects_a_shared_device_ring_and_returns_an_audit_trail_id() -> None:
    body = {
        "applications": [
            {
                "application_id": "A1",
                "applicant_pseudo_id": "P1",
                "apply_date": "2026-01-01",
                "device_id": "dev1",
                "sim_hash": "sim1",
                "requested_amount": 1000.0,
            },
            {
                "application_id": "A2",
                "applicant_pseudo_id": "P2",
                "apply_date": "2026-01-01",
                "device_id": "dev2",
                "sim_hash": "sim2",
                "requested_amount": 1000.0,
            },
        ],
        "signals": [
            {"application_id": "A1", "signal_type": "device", "value_hash": "SHARED"},
            {"application_id": "A2", "signal_type": "device", "value_hash": "SHARED"},
        ],
    }
    response = client.post("/v1/wedges/fraud-ring/detect", json=body)
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["rings"]) == 1
    assert set(payload["rings"][0]["member_application_ids"]) == {"A1", "A2"}
    assert len(payload["audit_trail_id"]) == 64  # sha256 hex digest
    # Never a score/verdict field anywhere in the response.
    assert "score" not in payload and "decision" not in payload


def test_cascade_risk_endpoint_simulates_a_default_and_grades_readiness() -> None:
    body = {
        "members": [
            {"member_id": "M1", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 1000},
            {"member_id": "M2", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 100},
            {"member_id": "M3", "join_date": "2026-01-01", "sub_group": "route-8", "savings_balance": 5000},
        ],
        "loans": [
            {"loan_id": "L1", "borrower_id": "M1", "amount": 800, "outstanding": 800, "status": "current"},
            {"loan_id": "L2", "borrower_id": "M2", "amount": 500, "outstanding": 500, "status": "current"},
        ],
        "links": [
            {"loan_id": "L1", "guarantor_id": "M2", "guaranteed_amount": 800},
            {"loan_id": "L2", "guarantor_id": "M3", "guaranteed_amount": 500},
        ],
        "origin_member_id": "M1",
    }
    response = client.post("/v1/wedges/cascade-risk/analyze", json=body)
    assert response.status_code == 200
    payload = response.json()
    assert payload["cascade"]["defaulted_members"] == ["M2"]
    assert payload["cascade"]["kes_exposed"] == 1300.0
    assert {e["member_id"] for e in payload["over_exposed"]} == {"M2"}
    assert payload["capital_readiness"]["resilience_score"] == "D"
    assert len(payload["audit_trail_id"]) == 64


def test_cascade_risk_endpoint_without_origin_member_skips_simulation() -> None:
    request = CascadeRiskRequest(members=[], loans=[], links=[])
    result = _cascade_risk_response(request)
    assert result["cascade"] is None


def test_contradiction_endpoint_flags_income_overstatement() -> None:
    body = {
        "stated": {"application_id": "A1", "stated_income_monthly": 180000, "stated_employer": ""},
        "observed": {
            "application_id": "A1",
            "mpesa_inflow_monthly": 60000,
            "payroll_reference_present": True,
            "counterparty_consistency": 0.9,
        },
    }
    response = client.post("/v1/wedges/contradiction/detect", json=body)
    assert response.status_code == 200
    payload = response.json()
    [flag] = payload["flags"]
    assert flag["reason_code"] == "INCOME_GT_INFLOW"
    assert len(payload["audit_trail_id"]) == 64


def test_contradiction_endpoint_consistent_case_returns_no_flags() -> None:
    request = ContradictionRequest(
        stated={"application_id": "A1", "stated_income_monthly": 50000, "stated_employer": "Acme"},
        observed={
            "application_id": "A1",
            "mpesa_inflow_monthly": 60000,
            "payroll_reference_present": True,
            "counterparty_consistency": 0.85,
        },
    )
    response = client.post("/v1/wedges/contradiction/detect", json=request.model_dump(mode="json"))
    assert response.json()["flags"] == []


def test_contradiction_endpoint_applies_seasonal_business_context() -> None:
    body = {
        "stated": {"application_id": "A1", "stated_income_monthly": 60000, "stated_employer": ""},
        "observed": {
            "application_id": "A1",
            "mpesa_inflow_monthly": 36000,
            "payroll_reference_present": True,
            "counterparty_consistency": 0.9,
            "evaluation_month": 4,
        },
        "business_context": {
            "application_id": "A1",
            "business_type": "food_vendor",
            "location": "Kajiado",
            "low_season_months": [4, 11],
            "low_season_factor": 0.6,
        },
    }
    response = client.post("/v1/wedges/contradiction/detect", json=body)
    assert response.status_code == 200
    assert response.json()["flags"] == []  # the seasonal dip is expected, not a contradiction


def test_portfolio_risk_endpoint_simulates_and_macro_adjusts() -> None:
    body = {
        "assumptions": {
            "n_loans": 500,
            "avg_loan_size": 100000,
            "mean_pd": 0.10,
            "loss_given_default": 0.5,
        },
        "macro_indicators": {
            "as_of": "2026-06",
            "inflation_rate_pct": 11.0,
            "cbk_policy_rate_pct": 14.0,
        },
        "n_simulations": 500,
        "seed": 1,
    }
    response = client.post("/v1/portfolio-risk/simulate", json=body)
    assert response.status_code == 200
    payload = response.json()
    profile = payload["risk_profile"]
    # 0.10 * (1 + 0.20 + 0.15) = 0.135, both macro bands stacked.
    assert profile["macro_adjusted_mean_pd"] == pytest.approx(0.135)
    assert profile["expected_loss"] > 0
    assert profile["value_at_risk_99"] >= profile["value_at_risk_95"]
    assert len(payload["audit_trail_id"]) == 64
    # No borrower/application/score field anywhere in a portfolio-risk response.
    forbidden = {"borrower_id", "application_id", "credit_score", "dcs", "credit_limit"}
    assert forbidden.isdisjoint(profile.keys())


def test_portfolio_risk_endpoint_without_macro_indicators_uses_raw_mean_pd() -> None:
    body = {
        "assumptions": {"n_loans": 200, "avg_loan_size": 50000, "mean_pd": 0.08},
        "n_simulations": 200,
        "seed": 2,
    }
    response = client.post("/v1/portfolio-risk/simulate", json=body)
    assert response.json()["risk_profile"]["macro_adjusted_mean_pd"] == pytest.approx(0.08)


def test_fraud_ring_request_rejects_a_malformed_body() -> None:
    response = client.post("/v1/wedges/fraud-ring/detect", json={"applications": "not-a-list", "signals": []})
    assert response.status_code == 422


def test_create_app_raises_a_clear_error_without_fastapi(monkeypatch) -> None:
    real_import = builtins.__import__

    def _blocked_import(name, *args, **kwargs):
        if name == "fastapi":
            raise ImportError("simulated: fastapi not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)
    with pytest.raises(ImportError, match="fastapi is required"):
        create_app()
