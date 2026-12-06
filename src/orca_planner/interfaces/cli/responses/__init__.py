"""orca-planner v0.3 CLI wire contract. Keep published fields stable within the version."""

from pydantic import BaseModel, ConfigDict


class Response(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)
