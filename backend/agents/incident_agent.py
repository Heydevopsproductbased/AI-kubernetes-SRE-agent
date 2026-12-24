"""Rule-based diagnosis. Pure functions: evidence in, findings out."""

IMAGE_REASONS = {"ImagePullBackOff", "ErrImagePull", "InvalidImageName"}
CONFIG_REASONS = {"CreateContainerConfigError", "CreateContainerError"}


def _finding(issue, container, cause, action, evidence):
    return {
        "issue": issue,
        "container": container,
        "probable_cause": cause,
        "recommended_action": action,
        "evidence": [line for line in evidence if line],
    }


def _diagnose_container(c: dict):
    name = c["name"]
    waiting = c["waiting_reason"]
    restarts = f"restart count: {c['restart_count']}"
    exit_code = f"last exit code: {c['exit_code']}" if c["exit_code"] is not None else None

    # A fixed container keeps its old termination state, so require it to be unhealthy now.
    if c["terminated_reason"] == "OOMKilled" and not c["ready"]:
        return _finding(
            "OOMKilled", name,
            "The container was killed for running out of memory.",
            "Compare memory usage with the limit. Check for a leak before raising the limit.",
            [exit_code, restarts],
        )
    if waiting in IMAGE_REASONS:
        return _finding(
            "ImagePullBackOff", name,
            "Kubernetes cannot pull the container image.",
            "Check the image name and tag, registry access and imagePullSecrets.",
            [waiting, c["waiting_message"]],
        )
    if waiting in CONFIG_REASONS:
        return _finding(
            "ContainerConfigError", name,
            "The container cannot be created from its configuration.",
            "Check that referenced ConfigMaps, Secrets and keys exist.",
            [waiting, c["waiting_message"]],
        )
    # Between restarts the container can show as terminated instead of CrashLoopBackOff.
    crashed_again = (
        not c["running"] and c["restart_count"] >= 2 and c["exit_code"] not in (None, 0)
    )
    if waiting == "CrashLoopBackOff" or crashed_again:
        return _finding(
            "CrashLoopBackOff", name,
            "The container starts and then exits repeatedly.",
            "Read the logs from the crashed instance, then check recent config and image changes.",
            [exit_code, restarts] + c["logs"][-5:],
        )
    return None


def diagnose(evidence: dict) -> list:
    findings = [f for f in map(_diagnose_container, evidence["containers"]) if f]
    unready = any(not c["ready"] for c in evidence["containers"])

    for event in evidence["events"]:
        message = event["message"] or ""
        if event["reason"] == "FailedScheduling" and evidence["phase"] == "Pending":
            findings.append(_finding(
                "Unschedulable", None,
                "The scheduler cannot place the pod on any node.",
                "Check resource requests, taints, affinity rules and volume claims.",
                [message],
            ))
            break
        if event["reason"] == "Unhealthy" and unready:
            findings.append(_finding(
                "ProbeFailure", None,
                "A liveness, readiness or startup probe is failing.",
                "Check the probe path, port and timing against how the app starts.",
                [message],
            ))
            break
    return findings


def analyze_incident(namespace: str, pod_name: str, evidence: dict) -> dict:
    findings = diagnose(evidence)
    if findings:
        status = "issues_found"
    elif evidence["phase"] == "Succeeded" or (
        evidence["phase"] == "Running" and all(c["ready"] for c in evidence["containers"])
    ):
        status = "healthy"
    else:
        status = "unknown"

    return {
        "namespace": namespace,
        "pod_name": pod_name,
        "phase": evidence["phase"],
        "status": status,
        "findings": findings,
    }
