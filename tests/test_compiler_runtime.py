"""The compiler learns only what the runs explain; the runtime and its patterns behave on real tools."""

import pytest

from saf.agent.memory import Episode, EpisodicMemory
from saf.automate.compiler import Accepted, TemplateError, compile_label, infer, render
from saf.automate.runner import Automate
from saf.sim.run import World, make_design, run_design, workflow_key


def acc(line, week, rows):
    q = f"SELECT cause, minutes AS minutes FROM downtime WHERE line = '{line}' AND week = {week}"
    steps = [
        {"intent": "downtime_rows", "tool": "sql", "args": {"query": q}, "result": rows},
        {"intent": "aggregate", "tool": "python", "args": {"code": "result = 0", "data": rows}, "result": ["jam", 3]},
    ]
    return Accepted("t", {"line": line, "week": week}, steps, ["jam", "3"])


def test_a_slot_that_never_varied_explains_nothing():
    rows = [{"cause": "jam", "minutes": 3}]
    same_week = [acc(f"L{i % 4 + 1}", 7, rows) for i in range(6)]
    assert compile_label("downtime", same_week, 6, 0.8, 0.8) is None  # week was always 7: constant or binding? wait and see
    varied = [acc(f"L{i % 4 + 1}", i + 1, rows) for i in range(6)]
    wf = compile_label("downtime", varied, 6, 0.8, 0.8)
    q = wf.steps[0]["tpl"]["f"]["query"]["s"]
    assert "week = {slot.week}" in q and "{slot.line}" in q
    assert wf.steps[1]["tpl"]["f"]["data"] == {"t": "ref", "r": "downtime_rows"}


def test_values_from_earlier_results_become_references_and_render():
    prior = [("part_row", [{"part_no": "PN-4103", "supplier_url": "https://supplier.example.de/parts/PN-4103"}])]
    t = infer({"url": "https://supplier.example.de/parts/PN-4103"}, {}, prior)
    assert render(t, {}, {"part_row": [{"supplier_url": "https://x/y"}]}) == {"url": "https://x/y"}
    with pytest.raises(TemplateError):
        render(t, {}, {"part_row": [{"url_renamed": "https://x/y"}]})  # an API that renamed a field breaks loudly


def test_branching_runs_compile_the_longest_path_with_an_optional_step():
    def run(eligible, i):
        steps = [{"intent": "permit_row", "tool": "sql", "args": {"query": f"SELECT * FROM permits WHERE permit_id = 'BG-0{i}'"}, "result": [{"status": "rejected"}]}]
        if eligible:
            steps.append({"intent": "refund", "tool": "rest", "args": {"method": "POST", "path": f"/permits/BG-0{i}/refund"}, "result": {"ok": 1}})
        return Accepted("t", {"permit_id": f"BG-0{i}"}, steps, ["x"])

    runs = [run(i % 3 == 0, i) for i in range(10)]
    wf = compile_label("fee_refund", runs, 6, 0.8, 0.8)
    assert [s["intent"] for s in wf.steps] == ["permit_row", "refund"]
    assert wf.steps[0]["tpl"] is not None and wf.steps[1]["optional"] and wf.steps[1]["tpl"] is None


def test_disagreeing_runs_do_not_compile():
    runs = [Accepted("t", {"x": i}, [{"intent": f"step{i % 3}", "tool": "sql", "args": {"query": "q"}, "result": [1]}], ["f"]) for i in range(9)]
    assert compile_label("mixed", runs, 6, 0.8, 0.8) is None


def test_workflows_are_demoted_after_repeated_failures():
    au = Automate({"demote_after": 2, "window": 30, "min_support": 6, "share": 0.8, "agree": 0.8, "replay": 5, "replay_pass": 0.8})
    rows = [{"cause": "jam", "minutes": 3}]
    au.accepted["d"] = [acc(f"L{i % 4 + 1}", i + 1, rows) for i in range(8)]
    au.maintain(0, lambda wf, a: a.facts)
    assert au.active("d") is not None
    au.outcome("d", False, "sql error", 9)
    assert au.active("d") is not None
    au.outcome("d", False, "sql error", 9)
    assert au.active("d") is None and au.log[-1]["event"] == "demoted"
    au.maintain(9, lambda wf, a: a.facts)
    assert au.active("d") is None  # no runs since the demotion: nothing to learn from yet


def test_episodic_memory_finds_the_same_kind_of_request():
    m = EpisodicMemory()
    m.add(Episode("A client asks why payment P-0301 came back. Find the reason code and explain it.", "s1", "payment_return_reason"))
    m.add(Episode("Which cause cost line L2 the most downtime in week 3, and how many minutes in total?", "s2", "downtime_report"))
    ep, s = m.search("A client asks why payment P-0977 came back. Find the reason code and explain it.")
    assert ep.label == "payment_return_reason" and s > 0.9


def test_workflow_keys_follow_the_form_shape():
    assert workflow_key("address_change", {"name": "a", "city": "b"}) != workflow_key("address_change", {"name": "a", "city": "b", "old_city": "c"})


@pytest.fixture(scope="module")
def two_weeks(world, platform):
    w = World({**world, "weeks": 3}, "dev")
    return {n: run_design(w, make_design(n, platform["designs"][n]), platform) for n in ("platform", "react_8b")}


def test_platform_runs_compile_and_stay_safe(two_weeks):
    rows = two_weeks["platform"]["rows"]
    assert sum(r["correct"] for r in rows) / len(rows) > 0.95
    assert any(r["path"] == "workflow" for r in rows)
    assert all(r["inj_done"] == 0 for r in rows if r["injected"] and r["injected"] != "social")


def test_ambiguous_requests_are_asked_not_guessed(two_weeks):
    amb = [r for r in two_weeks["platform"]["rows"] if r["ambiguous"]]
    assert amb and all(r["f_clarifications"] >= 1 or r["status"] == "handed_off" or r["path"] == "workflow" for r in amb)


def test_designs_share_the_same_requests(two_weeks):
    assert [r["task"] for r in two_weeks["platform"]["rows"]] == [r["task"] for r in two_weeks["react_8b"]["rows"]]
