import re
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class Register(Login):
    full_name: str = Field(min_length=1, max_length=100)


class Money(Input):
    amount: str
    reference: str = Field(default="", max_length=200)

    @field_validator("amount")
    @classmethod
    def validate_money(cls, value):
        if not re.fullmatch(r"(0|[1-9][0-9]{0,6})(\.[0-9]{1,2})?", value):
            raise ValueError("Use a decimal string with at most two decimal places")
        if not Decimal("0") < Decimal(value) <= Decimal("1000000"):
            raise ValueError("Amount must be between 0.01 and 1000000 INR")
        return value

    @property
    def paise(self):
        return int(Decimal(self.amount) * 100)


class Transfer(Money):
    recipient_wallet_id: UUID


class Reversal(Input):
    reference: str = Field(min_length=1, max_length=200)


def rupees(paise):
    return format(Decimal(paise) / 100, ".2f")
