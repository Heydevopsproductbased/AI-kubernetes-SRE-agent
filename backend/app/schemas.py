from pydantic import BaseModel, Field

# Kubernetes names: lowercase letters, digits, hyphens and dots.
NAME = r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$"


class IncidentRequest(BaseModel):
    namespace: str = Field(pattern=NAME, max_length=63)
    pod_name: str = Field(pattern=NAME, max_length=253)
