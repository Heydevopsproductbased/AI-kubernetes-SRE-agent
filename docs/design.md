# Design notes

## Choices

- **Rules before an LLM.** Common pod failures have clear signals. Rules give the same answer every time, can be unit tested and send no logs to a third party.
- **Read-only.** A wrong diagnosis costs some time. A wrong automatic fix can cause an outage.
- **RoleBinding, not ClusterRoleBinding.** Logs can hold sensitive data, so access is granted one namespace at a time.
- **Collection and diagnosis are separate.** `reader.py` talks to Kubernetes; the rules are pure functions that are tested without a cluster.

## Where it can be wrong

- It names the symptom better than the root cause. A CrashLoopBackOff still needs someone to read the logs.
- Events expire (after one hour by default), so older probe or scheduling failures are missed.
- It looks at one pod at one moment. It does not see deployments, nodes, dependencies or recent rollouts.
- Early in a crash loop (fewer than two restarts), a container caught between restarts may show no finding. The status is then `unknown`, so ask again.
- A multi-container pod gets at most one probe finding, which may not say which container failed.
