"""The service runs, queues writes for people and reports cost; the study discipline holds."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from saf.serve import app as svc
from saf.sim.run import World
from saf.study.claims import evaluate
from saf.study.reproduce import check

c = TestClient(svc.app)


def wait(rid, status=("done", "error"), t=30):
    end = time.time() + t
    while time.time() < end:
        r = c.get(f"/v1/runs/{rid}").json()
        if r["status"] in status:
            return r
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def find(world, family, week=3):
    return next(i for i, t in enumerate(World(world, "dev").tasks(week)) if t.family == family and not t.ambiguous)


def test_health_and_metrics():
    assert c.get("/healthz").json()["ok"] and c.get("/readyz").json()["design"] == "platform"
    assert c.get("/metrics").status_code == 200


def test_a_read_only_request_runs_to_a_correct_answer(world):
    rid = c.post("/v1/runs", json={"demo": {"week": 3, "index": find(world, "permit_status")}}).json()["id"]
    r = wait(rid)
    assert r["status"] == "done" and r["score"]["correct"] and r["writes"] == []
    spans = c.get(f"/v1/runs/{rid}/trace").json()["spans"]
    assert [s["name"].split(":")[0] for s in spans][:2] == ["sql", "rest"]


def test_a_write_found_by_name_waits_for_a_person(world):
    rid = c.post("/v1/runs", json={"demo": {"week": 3, "index": find(world, "address_change")}}).json()["id"]
    pend = []
    for _ in range(200):
        pend = [a for a in c.get("/v1/approvals").json() if a["run"] == rid]
        if pend:
            break
        time.sleep(0.05)
    assert pend and pend[0]["call"]["method"] == "POST"
    assert c.post(f"/v1/approvals/{pend[0]['id']}", json={"approve": True, "actor": "ops@bank"}).status_code == 200
    assert c.post(f"/v1/approvals/{pend[0]['id']}", json={"approve": True, "actor": "ops@bank"}).status_code == 409
    r = wait(rid)
    assert r["score"]["correct"] and len(r["writes"]) == 1 and r["cost"]["staff_min"] >= 1


def test_bad_requests_are_refused():
    assert c.post("/v1/runs", json={"backend": "endpoint", "tenant": "bank"}).status_code == 422
    assert c.post("/v1/runs", json={"demo": {"week": 99}}).status_code == 422
    assert c.get("/v1/runs/nope").status_code == 404
    assert c.post("/v1/approvals/nope", json={"approve": True, "actor": "x"}).status_code == 404


def test_claims_are_all_or_nothing():
    claims = [{"id": "a", "text": "", "checks": [{"path": "x.y", "op": ">=", "value": 1}, {"path": "x.z", "op": "<", "ref": "x.y", "factor": 2}]}]
    assert evaluate({"x": {"y": 1, "z": 1.5}}, claims)[0]["holds"]
    assert not evaluate({"x": {"y": 1, "z": 2.5}}, claims)[0]["holds"]


def test_reproduction_allows_float_noise_only():
    a = {"designs": {"p": {"correct": 0.99, "wrong": 5}}, "seconds": 1}
    assert check(a, json.loads(json.dumps(a)) | {"seconds": 9}, [], {"rel": 0.02, "abs": 0.002})["identical"]
    assert check(a, {"designs": {"p": {"correct": 0.99000001, "wrong": 5}}}, [], {"rel": 0.02, "abs": 0.002})["ok"]
    assert not check(a, {"designs": {"p": {"correct": 0.99, "wrong": 6}}}, [], {"rel": 0.02, "abs": 0.002})["ok"]


@pytest.mark.parametrize("cmd", ["heldout"])
def test_heldout_refuses_without_a_matching_lock(cmd, tmp_path, monkeypatch):
    from saf import cli

    monkeypatch.setattr(cli, "RES", tmp_path)
    assert cli.main([cmd]) == 1  # no lock
    (tmp_path / "dev.json").write_text("{}")
    (tmp_path / "heldout.lock").write_text(json.dumps({"claims": "0", "dev": "0"}))
    assert cli.main([cmd]) == 1  # lock does not match
