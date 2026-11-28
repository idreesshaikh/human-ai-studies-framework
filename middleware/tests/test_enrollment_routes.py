import model_double
from fastapi.testclient import TestClient


def test_mint_needs_a_protocol_not_an_approval(client_no_protocol: TestClient):
    """The only thing enrollment requires is something to enroll *into*."""
    r = client_no_protocol.post(
        "/studies/pilot/enrollment/tokens", json={"count": 2, "grain": "participant"}
    )
    assert r.status_code == 404
    assert "protocol" in r.json()["detail"].lower()


def test_a_designed_study_can_be_set_up_immediately(client_designed: TestClient):
    """Design then setup, with nothing in between."""
    r = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 2, "grain": "participant"}
    )
    assert r.status_code == 200, r.text
    tokens = r.json()
    assert len(tokens) == 2

    raw = tokens[0]["connectionString"].rsplit("#", 1)[1]
    paired = client_designed.post("/pair/redeem", json={"token": raw})
    assert paired.status_code == 200, paired.text
    body = paired.json()
    assert body["captureConfig"]["settings"]
    assert body["consentStatement"].strip()


def test_mint_batch_assigns_counterbalanced_conditions(client_designed: TestClient):
    r = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 4, "grain": "participant"}
    )
    assert r.status_code == 200
    toks = r.json()
    assert len(toks) == 4
    conds = [t["condition"] for t in toks]
    assert conds.count("ai-assisted") == 2 and conds.count("unassisted") == 2
    assert all(t["connectionString"].count("#") == 1 for t in toks)
    assert [t["participantId"] for t in toks] == ["P01", "P02", "P03", "P04"]


def _install_parallel_protocol(
    client: TestClient, *, tasks: list | None = None
) -> dict:
    """Use a valid between-subject protocol in the existing synthetic study."""
    import yaml
    from middleware.db import ProtocolDraftRow, make_session_factory

    from middleware import template_registry

    protocol = template_registry.instantiate_template("two-group-rct-v1", {})[
        "protocol"
    ]
    protocol["study"]["id"] = "pilot"
    if tasks is not None:
        protocol["tasks"] = tasks
    factory = make_session_factory(client.db_path)
    with factory() as session:
        draft = session.get(ProtocolDraftRow, "pilot")
        assert draft is not None
        draft.yaml = yaml.safe_dump(protocol, sort_keys=False)
        session.commit()
    return protocol


def test_parallel_links_persist_randomized_arms_through_redemption(
    client_designed: TestClient, monkeypatch
):
    from middleware.routes import participants

    _install_parallel_protocol(client_designed)

    # Reverse the deterministic preview order to prove these arms are drawn at
    # mint time, then retained by the token through redemption.
    draws = iter(["treatment", "control"])

    def draw(conditions):
        selected = next(draws)
        assert selected in conditions
        return selected

    monkeypatch.setattr(participants.secrets, "choice", draw)
    minted = client_designed.post(
        "/studies/pilot/enrollment/tokens",
        json={"count": 2, "grain": "participant"},
    )
    assert minted.status_code == 200, minted.text
    links = minted.json()
    assert [link["condition"] for link in links] == ["treatment", "control"]

    # A later random draw must have no effect on links that already exist.
    monkeypatch.setattr(participants.secrets, "choice", lambda conditions: "control")
    for link in links:
        raw = link["connectionString"].split("#", 1)[1]
        redeemed = client_designed.post("/pair/redeem", json={"token": raw})
        assert redeemed.status_code == 200, redeemed.text
        body = redeemed.json()
        expected = link["condition"]
        assert body["condition"] == expected
        assert body["captureConfig"]["block"]["condition"] == expected
        assert body["captureConfig"]["sessionManifest"]["condition"] == expected

    roster = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert {row["participantId"]: row["condition"] for row in roster} == {
        "P01": "treatment",
        "P02": "control",
    }


def test_legacy_parallel_link_keeps_its_stored_condition_on_redemption(
    client_designed: TestClient,
):
    from datetime import UTC, datetime, timedelta

    from middleware.db import EnrollmentToken, make_session_factory

    _install_parallel_protocol(client_designed)
    # Model a historical row minted by the previous round-robin implementation:
    # condition was stored on the link, but there is no protocol snapshot.
    token = "legacy-parallel-link-token"
    factory = make_session_factory(client_designed.db_path)
    with factory() as session:
        session.add(
            EnrollmentToken(
                id="legacy-link",
                study_id="pilot",
                participant_id="P01",
                participant_index=0,
                condition="treatment",
                grain="participant",
                token=token,
                expires_at=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
                created_at=datetime.now(UTC).isoformat(),
            )
        )
        session.commit()

    redeemed = client_designed.post("/pair/redeem", json={"token": token})
    assert redeemed.status_code == 200, redeemed.text
    body = redeemed.json()
    assert body["condition"] == "treatment"
    assert body["captureConfig"]["block"]["condition"] == "treatment"
    assert body["captureConfig"]["sessionManifest"]["condition"] == "treatment"


def test_mint_refuses_a_parallel_protocol_with_an_unassignable_condition(
    client_designed: TestClient,
):
    _install_parallel_protocol(
        client_designed,
        tasks=[
            {
                "id": "control-task",
                "title": "Control task",
                "conditions": ["control"],
            }
        ],
    )
    response = client_designed.post(
        "/studies/pilot/enrollment/tokens",
        json={"count": 1, "grain": "participant"},
    )
    assert response.status_code == 409
    assert "every condition" in response.json()["detail"]
    assert client_designed.get("/studies/pilot/enrollment/tokens").json() == []


def test_list_then_revoke(client_designed: TestClient):
    client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "session"}
    )
    listed = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert listed[0]["status"] == "unredeemed"
    tid = listed[0]["id"]
    assert (
        client_designed.delete(f"/studies/pilot/enrollment/tokens/{tid}").status_code
        == 200
    )
    # The roster keeps the revoked link, without a usable connection string.
    (revoked,) = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert revoked["id"] == tid
    assert revoked["status"] == "revoked"
    assert revoked["connectionString"] is None
    # IDOR guard: a token that isn't in this study cannot be revoked via it.
    other = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "session"}
    ).json()[0]
    # 404 (not 403): a study's members must not learn another study's token exists.
    assert (
        client_designed.delete(
            f"/studies/other-study/enrollment/tokens/{other['id']}"
        ).status_code
        == 404
    )


def test_redeem_returns_identity_config_and_consent(client_designed: TestClient):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    r = client_designed.post("/pair/redeem", json={"token": raw})
    assert r.status_code == 200
    body = r.json()
    assert body["studyId"] == "pilot"
    assert body["participantId"] == "P01"
    assert body["condition"] == "ai-assisted"
    assert body["sessionCredential"]
    assert body["ingestEndpoint"].endswith("/ingest/events")
    assert body["captureConfig"]["settings"]["tern.participantId"] == "P01"
    assert body["contentPolicy"] == "metadata-only"
    assert model_double.PLAN["title"] in body["consentStatement"]


def test_session_grain_token_is_single_use(client_designed: TestClient):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "session"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    assert client_designed.post("/pair/redeem", json={"token": raw}).status_code == 200
    second = client_designed.post("/pair/redeem", json={"token": raw})
    assert second.status_code == 410


def test_revoked_token_cannot_redeem(client_designed: TestClient):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    client_designed.delete(f"/studies/pilot/enrollment/tokens/{tok['id']}")
    raw = tok["connectionString"].split("#", 1)[1]
    assert client_designed.post("/pair/redeem", json={"token": raw}).status_code == 410


def test_capture_config_matches_redeem_and_requires_credential(
    client_designed: TestClient,
):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    cred = client_designed.post("/pair/redeem", json={"token": raw}).json()[
        "sessionCredential"
    ]

    assert client_designed.get("/studies/pilot/capture-config").status_code == 401
    r = client_designed.get(
        "/studies/pilot/capture-config",
        headers={"authorization": f"Bearer {cred}"},
    )
    assert r.status_code == 200
    assert r.json()["settings"]["tern.participantId"] == "P01"


def test_list_carries_capture_config_pre_flight_visibility(
    client_designed: TestClient,
):
    client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    )
    row = client_designed.get("/studies/pilot/enrollment/tokens").json()[0]
    assert row["captureConfig"]["captureConfigVersion"]
    assert row["captureConfig"]["enabledInstruments"] == [
        {"name": "stuck", "enabled": True}
    ]
    assert row["connectionString"] and "#" in row["connectionString"]


def test_mint_with_overrides_layers_on_the_redeemed_config(
    client_designed: TestClient,
):
    """Mint-time toggle overrides persist and reach the redeemed capture config."""
    overrides = {
        "toggles": [
            {
                "instrument": "tern",
                "path": ["stuck", "enabled"],
                "value": False,
            },
            {"instrument": "tern", "path": ["session", "durationMinutes"], "value": 30},
            {"instrument": "tern", "path": ["participantId"], "value": "forged"},
        ]
    }
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens",
        json={"count": 1, "grain": "participant", "overrides": overrides},
    ).json()[0]

    listed = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert listed[0]["captureOverrides"] == overrides
    assert listed[0]["captureConfig"]["enabledInstruments"] == [
        {"name": "stuck", "enabled": False}
    ]

    raw = tok["connectionString"].rsplit("#", 1)[1]
    body = client_designed.post("/pair/redeem", json={"token": raw}).json()
    assert body["captureConfig"]["settings"]["tern.stuck.enabled"] is False
    config = body["captureConfig"]
    assert config["settings"]["tern.participantId"] == tok["participantId"]
    assert config["settings"]["tern.session.durationMinutes"] == 30
    assert config["sessionManifest"]["timing"]["durationMinutes"] == 30
    assert (
        config["sessionManifest"]["captureConfigVersion"]
        == config["captureConfigVersion"]
    )


def test_mint_without_overrides_behaves_like_today(client_designed: TestClient):
    """No overrides on the request means no override column state (regression guard)."""
    client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    )
    listed = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert listed[0]["captureOverrides"] is None
    assert listed[0]["captureConfig"]["enabledInstruments"] == [
        {"name": "stuck", "enabled": True}
    ]


def test_list_status_flips_to_streaming_once_events_arrive(
    client_designed: TestClient,
):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    cred = client_designed.post("/pair/redeem", json={"token": raw}).json()[
        "sessionCredential"
    ]
    listed = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert listed[0]["status"] == "paired"

    client_designed.post(
        "/ingest/events",
        json=_events("P01", "ai-assisted"),
        headers={"authorization": f"Bearer {cred}"},
    )
    listed = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert listed[0]["status"] == "streaming"
    stale = client_designed.get(
        "/studies/pilot/enrollment/tokens", params={"windowSeconds": 0}
    ).json()
    assert stale[0]["status"] == "paired"


def test_toggle_catalog_needs_a_protocol(client_no_protocol):
    r = client_no_protocol.get("/studies/pilot/enrollment/toggles/catalog")
    assert r.status_code == 404


def test_toggle_catalog_returns_filtered_entries(client_designed):
    """Only entries whose instrument is present in the protocol appear."""
    r = client_designed.get("/studies/pilot/enrollment/toggles/catalog")
    assert r.status_code == 200
    entries = r.json()
    names = [e["label"] for e in entries]
    assert "Stuck detection" in names
    assert "Fatigue probe cadence" in names
    assert "Agent conversation content policy" not in names
    assert all(e.get("grounding") for e in entries)


def test_toggle_catalog_current_value_matches_protocol(client_designed):
    """The currentValue field mirrors the protocol's instrument config."""
    r = client_designed.get("/studies/pilot/enrollment/toggles/catalog")
    stuck = [e for e in r.json() if e["path"] == ["stuck", "enabled"]]
    assert stuck
    assert stuck[0]["currentValue"] is True


def test_toggle_needs_a_protocol(client_no_protocol):
    body = {
        "instrument": "tern",
        "path": ["stuck", "enabled"],
        "value": False,
        "rationale": "test",
    }
    r = client_no_protocol.post("/studies/pilot/enrollment/toggles", json=body)
    assert r.status_code == 404


def test_toggle_works_on_a_designed_study(client_designed):
    """Toggling used to demand an ethics-approved snapshot to diff against."""
    catalog = client_designed.get("/studies/pilot/enrollment/toggles/catalog")
    assert catalog.status_code == 200, catalog.text
    assert catalog.json(), "a designed study has instruments to toggle"

    body = {
        "instrument": "tern",
        "path": ["stuck", "enabled"],
        "value": False,
        "rationale": "quieter pilot",
    }
    r = client_designed.post("/studies/pilot/enrollment/toggles", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["applied"] is True


def test_toggle_nested_enabled_applies(client_designed):
    """Toggling a nested 'enabled' field applies to the protocol."""
    body = {
        "instrument": "tern",
        "path": ["stuck", "enabled"],
        "value": False,
        "rationale": "quieter pilot",
    }
    r = client_designed.post("/studies/pilot/enrollment/toggles", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["applied"] is True


def test_toggle_threshold_change_applies(client_designed):
    """A threshold change applies the same way."""
    body = {
        "instrument": "tern",
        "path": ["stuck", "thresholdSeconds"],
        "value": 120,
        "rationale": "fine-tune",
    }
    r = client_designed.post("/studies/pilot/enrollment/toggles", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["applied"] is True


def test_toggle_catalog_reflects_changed_protocol(client_designed):
    """After a toggle, the catalog returns the new currentValue."""
    body = {
        "instrument": "tern",
        "path": ["stuck", "enabled"],
        "value": False,
        "rationale": "turn off stuck",
    }
    client_designed.post("/studies/pilot/enrollment/toggles", json=body)
    r = client_designed.get("/studies/pilot/enrollment/toggles/catalog")
    stuck = [e for e in r.json() if e["path"] == ["stuck", "enabled"]]
    assert stuck[0]["currentValue"] is False


def test_toggle_invalid_path_returns_400(client_designed):
    body = {
        "instrument": "tern",
        "path": ["nonexistent", "value"],
        "value": True,
        "rationale": "bad",
    }
    r = client_designed.post("/studies/pilot/enrollment/toggles", json=body)
    assert r.status_code == 422


def _events(pid, cond, session_id="s1"):
    return {
        "events": [
            {
                "sessionId": session_id,
                "seq": 0,
                "v": 3,
                "participantId": pid,
                "condition": cond,
                "type": "session_start",
            }
        ]
    }


def test_credentialed_ingest_server_stamps_join_keys(client_designed: TestClient):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    cred = client_designed.post("/pair/redeem", json={"token": raw}).json()[
        "sessionCredential"
    ]
    r = client_designed.post(
        "/ingest/events",
        json=_events("P08", "unassisted"),
        headers={"authorization": f"Bearer {cred}"},
    )
    assert r.status_code == 200
    row = client_designed.get("/sessions/s1/events").json()[0]
    assert row["participantId"] == "P01"
    assert row["condition"] == "ai-assisted"
    assert "credential-mismatch" in row["flags"]


def test_participants_are_blind_but_records_keep_the_arm(client_designed: TestClient):
    toks = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 2, "grain": "participant"}
    ).json()
    arms = {t["participantId"]: t["condition"] for t in toks}
    assert set(arms.values()) == {"ai-assisted", "unassisted"}

    consents = set()
    for i, tok in enumerate(toks):
        raw = tok["connectionString"].split("#", 1)[1]
        body = client_designed.post("/pair/redeem", json={"token": raw}).json()
        consent = body["consentStatement"]
        assert not any(arm in consent for arm in arms.values())
        consents.add(consent)
        r = client_designed.post(
            "/ingest/events",
            json=_events("", "", f"b{i}"),
            headers={"authorization": f"Bearer {body['sessionCredential']}"},
        )
        assert r.status_code == 200
        row = client_designed.get(f"/sessions/b{i}/events").json()[0]
        assert row["condition"] == arms[tok["participantId"]]
        assert "credential-mismatch" not in row["flags"]

    assert len(consents) == 1
    listed = client_designed.get("/studies/pilot/enrollment/tokens").json()
    assert {t["participantId"]: t["condition"] for t in listed} == arms


def test_ingest_without_credential_still_lands_flagged(client_designed: TestClient):
    # Bearer present but bogus -> never 401, row stored and flagged.
    r = client_designed.post(
        "/ingest/events",
        json=_events("P01", "ai-assisted"),
        headers={"authorization": "Bearer not-a-real-credential"},
    )
    assert r.status_code == 200
    row = client_designed.get("/sessions/s1/events").json()[0]
    assert "unauthenticated" in row["flags"]


def _db_dependency(client: TestClient):
    """
    Find the exact ``db`` closure FastAPI resolved for ``/ingest/events`` (Task A7):
    dependency_overrides is keyed on callable identity, and ``db`` is a closure inside
    ``create_app`` with no importable name, so the override target must be recovered
    from the route's dependant tree.
    """
    for route in client.app.routes:
        if getattr(route, "path", None) == "/ingest/events":
            for dep in route.dependant.dependencies:
                if getattr(dep.call, "__name__", None) == "db":
                    return dep.call
    raise AssertionError("could not find the `db` dependency on /ingest/events")


def test_ingest_survives_a_failing_credential_lookup(client_designed: TestClient):
    """
    Task A7 (Critical): resolve_credential's docstring promises 'never raises', but its
    DB read was unguarded.
    """
    from middleware.db import make_session_factory

    db_dep = _db_dependency(client_designed)
    real_factory = make_session_factory(client_designed.db_path)

    class _FailFirstScalar:
        def __init__(self, real):
            self._real = real
            self._calls = 0

        def scalar(self, *args, **kwargs):
            self._calls += 1
            if self._calls == 1:
                raise RuntimeError("simulated DB error (lock/IO) on credential read")
            return self._real.scalar(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._real, name)

    def failing_db():
        real = real_factory()
        try:
            yield _FailFirstScalar(real)
            real.commit()
        finally:
            real.close()

    client_designed.app.dependency_overrides[db_dep] = failing_db
    try:
        r = client_designed.post(
            "/ingest/events",
            json=_events("P01", "ai-assisted"),
            headers={"authorization": "Bearer anything"},
        )
        assert r.status_code == 200, r.text
        rows = client_designed.get("/sessions/s1/events").json()
        assert len(rows) == 1
        assert "unauthenticated" in rows[0]["flags"]
    finally:
        del client_designed.app.dependency_overrides[db_dep]


def test_credential_never_persists_into_stored_rows(client_designed: TestClient):
    tok = client_designed.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    cred = client_designed.post("/pair/redeem", json={"token": raw}).json()[
        "sessionCredential"
    ]
    client_designed.post(
        "/ingest/events",
        json=_events("P01", "ai-assisted"),
        headers={"authorization": f"Bearer {cred}"},
    )
    dump = client_designed.get("/sessions/s1/events").text
    assert cred not in dump


def test_a_run_tab_toggle_is_recorded_and_survives_the_next_compile(client_designed):
    """A capture change is an audited amendment: the ledger records it with its
    reason, and recompiling the Setup draft keeps it instead of reverting it."""
    body = {
        "instrument": "tern",
        "path": ["stuck", "enabled"],
        "value": False,
        "rationale": "quieter pilot",
    }
    response = client_designed.post("/studies/pilot/enrollment/toggles", json=body)
    assert response.status_code == 200, response.text
    conversation = client_designed.get("/studies/pilot/conversation").json()
    assert any("quieter pilot" in t["text"] for t in conversation["turns"])
    response = client_designed.post("/studies/pilot/conversation/compile", json={})
    assert response.status_code == 200, response.text
    compiled = response.json()
    assert compiled["protocol"]["instruments"]["tern"]["stuck"]["enabled"] is False


def _paired_config(client: TestClient) -> tuple[str, dict]:
    tok = client.post(
        "/studies/pilot/enrollment/tokens", json={"count": 1, "grain": "participant"}
    ).json()[0]
    raw = tok["connectionString"].split("#", 1)[1]
    cred = client.post("/pair/redeem", json={"token": raw}).json()["sessionCredential"]
    headers = {"authorization": f"Bearer {cred}"}
    config = client.get("/studies/pilot/capture-config", headers=headers).json()
    return cred, config["settings"]


def test_a_capture_change_never_alters_an_issued_link(client_designed):
    """What a participant consented to stays what their sessions capture; the
    change applies to links issued after it."""
    issued_cred, before = _paired_config(client_designed)
    r = client_designed.post(
        "/studies/pilot/enrollment/toggles",
        json={
            "instrument": "tern",
            "path": ["stuck", "thresholdSeconds"],
            "value": 120,
            "rationale": "fine-tune",
        },
    )
    assert r.status_code == 200, r.text
    assert (
        "links already issued keep"
        in client_designed.get("/studies/pilot/conversation").json()["turns"][-1][
            "text"
        ]
    )

    again = client_designed.get(
        "/studies/pilot/capture-config",
        headers={"authorization": f"Bearer {issued_cred}"},
    ).json()["settings"]
    assert again == before
    _, fresh = _paired_config(client_designed)
    assert {k: v for k, v in fresh.items() if k != "tern.participantId"} != {
        k: v for k, v in before.items() if k != "tern.participantId"
    }
