from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from kubernetes.client.exceptions import ApiException

from backend.agents.incident_agent import analyze_incident
from backend.api.routes import get_api
from backend.main import app


def container(**overrides):
    base = dict(name="app", ready=False, running=False, restart_count=0, waiting_reason=None,
                waiting_message=None, terminated_reason=None, exit_code=None, logs=[])
    return {**base, **overrides}


def evidence(*containers, phase="Running", events=()):
    return {"phase": phase, "containers": list(containers), "events": list(events)}


def issues(result):
    return [f["issue"] for f in result["findings"]]


@pytest.mark.parametrize("state, expected", [
    ({"waiting_reason": "CrashLoopBackOff", "exit_code": 1, "restart_count": 4}, "CrashLoopBackOff"),
    ({"waiting_reason": "CrashLoopBackOff", "terminated_reason": "OOMKilled", "exit_code": 137}, "OOMKilled"),
    ({"waiting_reason": "ImagePullBackOff"}, "ImagePullBackOff"),
    ({"waiting_reason": "ErrImagePull"}, "ImagePullBackOff"),
    ({"waiting_reason": "CreateContainerConfigError"}, "ContainerConfigError"),
])
def test_container_issues(state, expected):
    result = analyze_incident("demo", "pod", evidence(container(**state)))
    assert issues(result) == [expected]
    assert result["status"] == "issues_found"


def test_crash_loop_seen_between_restarts():
    state = {"terminated_reason": "Error", "exit_code": 1, "restart_count": 3}
    assert issues(analyze_incident("d", "p", evidence(container(**state)))) == ["CrashLoopBackOff"]
    running = container(running=True, **state)
    assert issues(analyze_incident("d", "p", evidence(running))) == []


def test_recovered_oom_is_not_reported():
    result = analyze_incident("demo", "pod", evidence(container(ready=True, terminated_reason="OOMKilled")))
    assert result["status"] == "healthy"


def test_probe_failure_needs_an_unready_container():
    events = [{"type": "Warning", "reason": "Unhealthy", "message": "Readiness probe failed"}]
    assert issues(analyze_incident("d", "p", evidence(container(), events=events))) == ["ProbeFailure"]
    assert issues(analyze_incident("d", "p", evidence(container(ready=True), events=events))) == []


def test_unschedulable():
    events = [{"type": "Warning", "reason": "FailedScheduling", "message": "Insufficient cpu"}]
    result = analyze_incident("d", "p", evidence(phase="Pending", events=events))
    assert issues(result) == ["Unschedulable"]


def test_unexplained_state_is_unknown_not_healthy():
    assert analyze_incident("d", "p", evidence(phase="Pending"))["status"] == "unknown"


class FakeApi:
    def __init__(self, error=None):
        self.error = error

    def read_namespaced_pod(self, name, namespace):
        if self.error:
            raise ApiException(status=self.error)
        status = NS(
            name="app", ready=False, restart_count=3,
            state=NS(waiting=NS(reason="CrashLoopBackOff", message="back-off"), terminated=None, running=None),
            last_state=NS(terminated=NS(reason="Error", exit_code=1)),
        )
        return NS(status=NS(phase="Running", init_container_statuses=None, container_statuses=[status]))

    def list_namespaced_event(self, namespace, field_selector):
        return NS(items=[])

    def read_namespaced_pod_log(self, **kwargs):
        return "starting\nfatal: DATABASE_URL is not set"


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_analyze_endpoint(client):
    app.dependency_overrides[get_api] = lambda: FakeApi()
    body = client.post("/analyze", json={"namespace": "demo", "pod_name": "web"}).json()
    assert issues(body) == ["CrashLoopBackOff"]
    assert "fatal: DATABASE_URL is not set" in body["findings"][0]["evidence"]


@pytest.mark.parametrize("upstream, expected", [(404, 404), (403, 403), (500, 502)])
def test_api_errors(client, upstream, expected):
    app.dependency_overrides[get_api] = lambda: FakeApi(error=upstream)
    response = client.post("/analyze", json={"namespace": "demo", "pod_name": "web"})
    assert response.status_code == expected


def test_rejects_invalid_names(client):
    app.dependency_overrides[get_api] = lambda: FakeApi()
    response = client.post("/analyze", json={"namespace": "a,b", "pod_name": "web"})
    assert response.status_code == 422
