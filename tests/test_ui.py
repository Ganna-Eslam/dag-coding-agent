import time

import pytest

import ui


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(ui, "job", ui.Job())
    return ui.app.test_client()


def post(client, path, data=None, **headers):
    return client.post(path, json=data or {}, headers={"X-Agent-UI": "1", **headers})


def wait_for(client, run_id, *statuses):
    for _ in range(300):
        state = client.get(f"/api/runs/{run_id}").get_json()
        if state["status"] in statuses:
            return state
        time.sleep(0.1)
    raise AssertionError(state)


def test_demo_from_start_to_finish(client):
    run_id = post(client, "/api/start", {"demo": True}).get_json()["id"]
    state = wait_for(client, run_id, "approval")
    assert [t["id"] for t in state["plan"]["tasks"]] == ["T1", "T2", "T3"] and state["files"] == []
    assert post(client, "/api/start", {"demo": True}).status_code == 409  # one run at a time
    post(client, "/api/answer", {"answer": True})
    state = wait_for(client, run_id, "success", "failed", "paused")
    assert state["status"] == "success" and "app.py" in state["files"]
    assert "TodoStore" in client.get(f"/api/runs/{run_id}/file?path=app.py").get_json()["text"]
    assert client.get(f"/api/runs/{run_id}?after={state['total']}").get_json()["events"] == []
    assert client.get("/api/runs").get_json()["runs"][0]["status"] == "success"


def test_pause_at_the_plan_and_continue(client):
    run_id = post(client, "/api/start", {"demo": True}).get_json()["id"]
    wait_for(client, run_id, "approval")
    post(client, "/api/stop")
    wait_for(client, run_id, "paused")
    ui.job.thread.join(5)
    post(client, f"/api/runs/{run_id}/continue")
    assert wait_for(client, run_id, "approval")["plan"]
    post(client, "/api/answer", {"answer": False})
    assert wait_for(client, run_id, "failed")


def test_other_sites_cannot_use_the_server(client):
    assert client.post("/api/start", json={"demo": True}).status_code == 403  # no header: a form on another page
    assert client.get("/api/runs", headers={"Host": "evil.com"}).status_code == 403  # DNS rebinding
    assert client.get("/", headers={"Host": "127.0.0.1:7860"}).status_code == 200


def test_only_files_of_the_run_can_be_read(client, tmp_path):
    (tmp_path / "runs" / "r1" / "workspace").mkdir(parents=True)
    (tmp_path / "secret.txt").write_text("x")
    for path in ("../../../secret.txt", str(tmp_path / "secret.txt"), "../trace.jsonl"):
        assert client.get("/api/runs/r1/file", query_string={"path": path}).status_code == 404
    assert client.get("/api/runs/..").status_code == 404
    assert client.get("/ui/../ui.py").status_code == 404


def test_messages_for_missing_input(client):
    assert "what you want" in post(client, "/api/start", {"request": " "}).get_json()["error"]
    assert "does not exist" in post(client, "/api/start", {"request": "x", "project": "/no/such"}).get_json()["error"]
    assert post(client, "/api/answer", {"answer": True}).status_code == 409
