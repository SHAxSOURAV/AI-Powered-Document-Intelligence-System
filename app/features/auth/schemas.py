from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, EmailStr, Field, StringConstraints

EXAMPLE_EMAIL = "x1@yopmail.com"
EXAMPLE_PASSWORD = "Secure123"
EXAMPLE_FULL_NAME = "Sadim Hasan"


def normalize_email_input(value: Any) -> Any:
    if isinstance(value, str):
        return "".join(value.split()).lower()
    return value


NormalizedEmail = Annotated[EmailStr, BeforeValidator(normalize_email_input)]
StrippedName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]


class RegisterRequest(BaseModel):
    email: NormalizedEmail = Field(..., examples=[EXAMPLE_EMAIL])
    password: str = Field(..., min_length=8, max_length=128, examples=[EXAMPLE_PASSWORD])
    full_name: StrippedName | None = Field(
        default=None,
        examples=[EXAMPLE_FULL_NAME],
    )


class LoginRequest(BaseModel):
    email: NormalizedEmail = Field(..., examples=[EXAMPLE_EMAIL])
    password: str = Field(..., min_length=1, max_length=128, examples=[EXAMPLE_PASSWORD])


class UserResponse(BaseModel):
    id: str = Field(..., examples=["6767a1b2c3d4e5f60718293a"])
    email: EmailStr = Field(..., examples=[EXAMPLE_EMAIL])
    full_name: str | None = Field(default=None, examples=[EXAMPLE_FULL_NAME])
    is_active: bool = Field(..., examples=[True])
    created_at: datetime


class AccessTokenResponse(BaseModel):
    access_token: str = Field(..., examples=["<access_token>"])
    token_type: str = Field(default="bearer", examples=["bearer"])


class LogoutResponse(BaseModel):
    message: str = Field(default="Logged out successfully.", examples=["Logged out successfully."])


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128, examples=[EXAMPLE_PASSWORD])


class DeleteAccountResponse(BaseModel):
    message: str = Field(
        default="Account deleted successfully.",
        examples=["Account deleted successfully."],
    )


class TokenPayload(BaseModel):
    sub: str
    type: str
    iat: int
    exp: int
    jti: str | None = None
