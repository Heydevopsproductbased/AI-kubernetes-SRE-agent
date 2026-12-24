from fastapi import APIRouter, Depends, HTTPException
from kubernetes.client.exceptions import ApiException
from kubernetes.config import ConfigException
from urllib3.exceptions import HTTPError

from backend.agents.incident_agent import analyze_incident
from backend.app.schemas import IncidentRequest
from backend.k8s.reader import collect_evidence, core_api

router = APIRouter()


def get_api():
    try:
        return core_api()
    except ConfigException:
        raise HTTPException(503, "No Kubernetes configuration found")


@router.get("/")
def root():
    return {"message": "AI-kubernetes-SRE-agent is running"}


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.post("/analyze")
def analyze(payload: IncidentRequest, api=Depends(get_api)):
    try:
        evidence = collect_evidence(api, payload.namespace, payload.pod_name)
    except ApiException as error:
        if error.status == 404:
            raise HTTPException(404, "Pod not found")
        if error.status == 403:
            raise HTTPException(403, "The agent is not allowed to read this namespace")
        raise HTTPException(502, "Kubernetes API error")
    except HTTPError:
        raise HTTPException(502, "Cannot reach the Kubernetes API")
    return analyze_incident(payload.namespace, payload.pod_name, evidence)
