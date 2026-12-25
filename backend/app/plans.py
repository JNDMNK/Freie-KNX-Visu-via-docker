"""Floor plans: checking images, and what a symbol on a plan is.

The browser of the admin turns SVG and PDF into a picture before the upload. So the server never
parses or hands out such files; it accepts pictures only and writes them anew.
"""

import hashlib
import io
import warnings
from collections.abc import Collection
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .models import FloorPlan

MAX_SIDE = 4096
MAX_PIXELS = 100_000_000

type Fraction = Annotated[float, Field(ge=0, le=1)]
type Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")]


class BadImage(Exception):
    pass


@dataclass(frozen=True)
class Picture:
    content: bytes
    type: str
    hash: str
    width: int
    height: int


def read_picture(content: bytes) -> Picture:
    """Writes the picture anew, so nothing else that was in the file survives."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content), formats=("PNG", "JPEG")) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise BadImage
                is_photo = image.format == "JPEG"
                image.draft("RGB", (MAX_SIDE, MAX_SIDE))  # decodes big photos in a smaller size
                picture: Image.Image = ImageOps.exif_transpose(image)
                transparent = picture.has_transparency_data
                picture = picture.convert("RGBA" if transparent else "RGB")
    except BadImage:
        raise
    except Exception as error:  # Pillow raises many kinds for broken files
        raise BadImage from error
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    if is_photo:
        picture.save(out, "JPEG", quality=88)
    else:
        picture.save(out, "PNG")
    result = out.getvalue()
    return Picture(
        result,
        "image/jpeg" if is_photo else "image/png",
        hashlib.sha256(result).hexdigest()[:32],
        picture.width,
        picture.height,
    )


class Symbol(BaseModel):
    """Shows one device, or leads to another plan or room. Places are relative to the plan."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, StringConstraints(pattern=r"^[\w-]{1,40}$")]
    device_id: int | None = None
    plan_id: int | None = None
    space_id: int | None = None
    x: Fraction  # the middle, from the left
    y: Fraction  # the middle, from the top
    size: float = Field(default=0.05, ge=0.01, le=0.5)  # of the width of the plan
    rotation: int = Field(default=0, ge=0, lt=360)
    icon: str | None = Field(default=None, max_length=32)  # None: fits the kind of device
    label: Literal["none", "name", "status", "both"] = "status"
    text: str = Field(default="", max_length=100)  # instead of the name
    color_on: Color | None = None
    color_off: Color | None = None

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if sum(item is not None for item in (self.device_id, self.plan_id, self.space_id)) != 1:
            raise ValueError("a symbol has exactly one target")
        return self


class Layout(BaseModel):
    symbols: list[Symbol] = Field(default=[], max_length=1000)


def symbols_of(layout: dict[str, Any] | None) -> list[Symbol]:
    return Layout.model_validate(layout or {}).symbols


def drop_symbols(db: DbSession, target: str, target_id: int) -> None:
    """Removes the symbols of something that is being deleted: SQLite may give its id away again."""

    def without(layout: dict[str, Any]) -> dict[str, Any]:
        return {"symbols": [item for item in layout["symbols"] if item[target] != target_id]}

    for plan in db.scalars(select(FloorPlan)):
        plan.draft = without(plan.draft)
        plan.published = plan.published and without(plan.published)


@dataclass(frozen=True)
class Visible:
    devices: Collection[int]
    plans: Collection[int]
    spaces: Collection[int]

    def shows(self, symbol: Symbol) -> bool:
        return (
            symbol.device_id in self.devices
            or symbol.plan_id in self.plans
            or symbol.space_id in self.spaces
        )


def set_picture(plan: FloorPlan, picture: Picture) -> None:
    plan.image, plan.image_type, plan.image_hash = picture.content, picture.type, picture.hash
    plan.width, plan.height = picture.width, picture.height
