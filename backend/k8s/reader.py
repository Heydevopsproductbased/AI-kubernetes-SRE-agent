"""Read-only collection of pod evidence. Only get and list calls live here."""

from functools import lru_cache

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException

LOG_LINES = 30


@lru_cache(maxsize=1)
def core_api() -> client.CoreV1Api:
    """Use the in-cluster service account, or the local kubeconfig."""
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.CoreV1Api()


def collect_evidence(api, namespace: str, pod_name: str) -> dict:
    pod = api.read_namespaced_pod(name=pod_name, namespace=namespace)
    events = api.list_namespaced_event(
        namespace=namespace,
        field_selector=f"involvedObject.kind=Pod,involvedObject.name={pod_name}",
    )

    containers = []
    statuses = (pod.status.init_container_statuses or []) + (pod.status.container_statuses or [])
    for status in statuses:
        waiting = status.state.waiting if status.state else None
        terminated = status.state.terminated if status.state else None
        last = status.last_state.terminated if status.last_state else None
        finished = terminated or last
        containers.append(
            {
                "name": status.name,
                "ready": status.ready,
                "running": bool(status.state and status.state.running),
                "restart_count": status.restart_count,
                "waiting_reason": waiting.reason if waiting else None,
                "waiting_message": waiting.message if waiting else None,
                "terminated_reason": finished.reason if finished else None,
                "exit_code": finished.exit_code if finished else None,
                "logs": _logs(api, namespace, pod_name, status.name, status.restart_count),
            }
        )

    return {
        "phase": pod.status.phase,
        "containers": containers,
        "events": [
            {"type": e.type, "reason": e.reason, "message": e.message}
            for e in events.items
        ],
    }


def _logs(api, namespace, pod_name, container, restart_count) -> list:
    """Return the last log lines, preferring the crashed instance after a restart."""
    attempts = [True, False] if restart_count else [False]
    for previous in attempts:
        try:
            text = api.read_namespaced_pod_log(
                name=pod_name,
                namespace=namespace,
                container=container,
                previous=previous,
                tail_lines=LOG_LINES,
            )
        except ApiException:
            continue
        if text:
            return text.splitlines()
    return []
