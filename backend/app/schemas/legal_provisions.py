
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

class LegalProvisionCreate(BaseModel):
    law_name: str = Field(min_length=2, max_length=200)
    provision_number: str = Field(min_length=1, max_length=50)
    title: str = Field(min_length=2, max_length=300)
    provision_type: str = Field(min_length=2, max_length=50)
    legal_text: str = Field(min_length=10)
    source_url: HttpUrl | None = None
    effective_from: date | None = None
    effective_until: date | None = None

class LegalProvisionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    legal_text: str | None = Field(default=None, min_length=10)
    source_url: HttpUrl | None = None
    effective_from: date | None = None
    effective_until: date | None = None

class LegalProvisionResponse(BaseModel):
    id: UUID
    law_name: str
    provision_number: str
    title: str
    provision_type: str
    legal_text: str
    source_url: str | None
    effective_from: date | None
    effective_until: date | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)