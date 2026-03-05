from typing import Optional

from pydantic import BaseModel, Field


class ScreenRequest(BaseModel):
    name: str = Field(..., min_length=1, description="Name to screen (person or entity)")
    threshold: Optional[float] = Field(None, ge=0.0, le=1.0, description="Override default match threshold")
    limit: Optional[int] = Field(None, ge=1, le=50, description="Max results to return")


class MatchDetail(BaseModel):
    entity_id: str
    matched_name: str
    primary_name: str
    score: float
    entity_type: str
    programs: list[str] = []
    lists: list[str] = []


class ScreenResponse(BaseModel):
    query: str
    match_found: bool
    match_score: float
    uid: Optional[str] = None
    matched_name: Optional[str] = None
    entity_type: Optional[str] = None
    programs: list[str] = []
    lists: list[str] = []
    all_matches: list[MatchDetail] = []


class HealthResponse(BaseModel):
    status: str
    entities_loaded: int
    names_indexed: int
