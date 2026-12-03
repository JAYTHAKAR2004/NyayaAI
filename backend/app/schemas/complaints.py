from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict

class ComplaintCreate(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=20)
    category: str = Field(min_length=2, max_length=100)
    location: str | None = None
    incident_date: datetime | None = None

class ComplaintUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=200)
    description: str | None = Field(default=None, min_length=20)
    category: str | None = Field(default=None, min_length=2, max_length=100)
    location: str | None = None
    incident_date: datetime | None = None

class ComplaintStatusUpdate(BaseModel):
    status: str = Field(
        pattern="^(draft|submitted|under_review|resolved)$"
    )

class ComplaintResponse(BaseModel):
    id: UUID
    title: str
    description: str
    category: str
    location: str | None
    incident_date: datetime | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)