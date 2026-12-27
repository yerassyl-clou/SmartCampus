"""Bounded grade draft contract. No calculations or provider dependencies."""
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID
import re

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, field_validator, model_validator


def parse_decimal(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("number required")
    text = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,4})?", text):
        raise ValueError("bounded nonnegative decimal required")
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ValueError("invalid decimal") from None


Points = Annotated[Decimal, BeforeValidator(parse_decimal), Field(ge=0, le=10000)]
PositivePoints = Annotated[Decimal, BeforeValidator(parse_decimal), Field(gt=0, le=10000)]
Percent = Annotated[Decimal, BeforeValidator(parse_decimal), Field(ge=0, le=100)]
PositivePercent = Annotated[Decimal, BeforeValidator(parse_decimal), Field(gt=0, le=100)]
Gpa = Annotated[Decimal, BeforeValidator(parse_decimal), Field(ge=0, le=10)]
def parse_identifier(value):
    if value in ("__proto__", "prototype", "constructor"):
        raise ValueError("reserved identifier")
    return value


Identifier = Annotated[str, BeforeValidator(parse_identifier),
                       StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80,
                                         pattern=r"^[^\x00-\x1f\x7f]+$")]
Letter = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12,
                                          pattern=r"^[^\x00-\x1f\x7f]+$")]
RevisionDigest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Bonus(Contract):
    max: PositivePoints
    earned: Points | None = None
    cap: Literal["at-max", "extra"] = "at-max"

    @model_validator(mode="after")
    def check_bonus(self):
        if self.earned is not None and self.earned > self.max:
            raise ValueError("bonus out of bounds")
        return self


class GradeItem(Contract):
    id: Identifier
    label: Label
    max: PositivePoints
    score: Points | None = None
    weight: PositivePercent | None = None

    @model_validator(mode="after")
    def check_score(self):
        if self.score is not None and self.score > self.max:
            raise ValueError("score out of bounds")
        return self


class GradeGroup(Contract):
    id: Identifier
    label: Label
    weight: PositivePercent
    mode: Literal["total", "items"]
    max: PositivePoints | None = None
    score: Points | None = None
    items: list[GradeItem] = Field(default_factory=list, max_length=80)
    bonus: Bonus | None = None

    @model_validator(mode="after")
    def check_group(self):
        if self.mode == "total":
            if self.max is None or self.items:
                raise ValueError("total mode needs maximum and no item scores")
            if self.score is not None and self.score > self.max:
                raise ValueError("score out of bounds")
            return self
        if not self.items or self.score is not None or len({x.id for x in self.items}) != len(self.items):
            raise ValueError("item mode requires unique items and no aggregate score")
        weights = [x.weight for x in self.items]
        if all(w is None for w in weights):
            maximum = sum(x.max for x in self.items)
        elif any(w is None for w in weights) or sum(w for w in weights if w is not None) != 100:
            raise ValueError("incomplete item percent weights")
        else:
            maximum = Decimal(100)
        if maximum > 10000 or (self.max is not None and self.max != maximum):
            raise ValueError("item maximum mismatch")
        return self


class Rounding(Contract):
    digits: int = Field(strict=True, ge=0, le=4)
    mode: Literal["half-up", "floor", "ceil"]
    basis: Literal["raw", "rounded"] = "raw"


class GradeScaleEntry(Contract):
    min: Percent
    letter: Letter
    gpa: Gpa


class SourceRef(Contract):
    documentId: UUID
    revision: RevisionDigest

    @field_validator("documentId", mode="before")
    @classmethod
    def canonical_uuid(cls, value):
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError("canonical UUID required")
        return value


class GradeDraft(Contract):
    version: Literal[1]
    mode: Literal["quick", "detailed"]
    groups: list[GradeGroup] = Field(min_length=1, max_length=40)
    finalGroupId: Identifier | None = None
    bonus: Bonus | None = None
    rounding: Rounding
    scale: list[GradeScaleEntry] = Field(default_factory=list, max_length=32)
    schemaSource: SourceRef | None = None

    @field_validator("version", mode="before")
    @classmethod
    def strict_version(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError("invalid version")
        return value

    @model_validator(mode="after")
    def check_draft(self):
        if len({g.id for g in self.groups}) != len(self.groups):
            raise ValueError("duplicate group")
        if sum(g.weight for g in self.groups) != 100:
            raise ValueError("group weights must sum to 100")
        if self.finalGroupId is not None and self.finalGroupId not in {g.id for g in self.groups}:
            raise ValueError("unknown final group")
        if sum(len(g.items) for g in self.groups) > 200:
            raise ValueError("too many scores")
        if self.bonus and self.bonus.max > 100:
            raise ValueError("global bonus exceeds percent scale")
        if len({s.min for s in self.scale}) != len(self.scale):
            raise ValueError("duplicate scale threshold")
        if len({s.letter.upper() for s in self.scale}) != len(self.scale):
            raise ValueError("duplicate scale letter")
        if self.scale and not any(s.min == 0 for s in self.scale):
            raise ValueError("scale needs zero threshold")
        return self


class SaveGradeDraft(Contract):
    expectedRevision: int = Field(strict=True, ge=0, le=2**53 - 2)
    draft: GradeDraft | None
