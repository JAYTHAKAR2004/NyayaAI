
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.security import normalize_email


class UserUpdate(BaseModel):
    full_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=100
    )

    email: EmailStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _strip_and_lower_email_before(cls, value: object) -> object:
        return normalize_email(value) if isinstance(value, str) else value

    @field_validator("email", mode="after")
    @classmethod
    def _normalize_email_after(cls, value: EmailStr | None) -> str | None:
        if value is None:
            return None
        return normalize_email(str(value))

    @model_validator(mode="after")
    def validate_at_least_one_field(self):
        if self.full_name is None and self.email is None:
            raise ValueError(
                "At least one field must be provided"
            )

        return self

class ChangePassword(BaseModel):
    current_password: str = Field(
        min_length=1,
        max_length=128
    )

    new_password: str = Field(
        min_length=8,
        max_length=128
    )

    @model_validator(mode="after")
    def validate_new_password(self):
        if self.current_password == self.new_password:
            raise ValueError(
                "New password must be different from current password"
            )

        return self