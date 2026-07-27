"""Project request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.project import ProjectStatus


class ProjectCreateRequest(BaseModel):
    """Project creation payload.

    `extra="forbid"` rejects any unexpected field — including
    `owner_id` — as a 422 validation error. The owner always comes
    from the authenticated actor, never from the request body.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    status: ProjectStatus = Field(default=ProjectStatus.DRAFT)

    @model_validator(mode="after")
    def _validate(self) -> "ProjectCreateRequest":
        trimmed = self.name.strip()
        if not (2 <= len(trimmed) <= 255):
            raise ValueError("name must be between 2 and 255 characters after trimming.")
        self.name = trimmed

        if self.status == ProjectStatus.ARCHIVED:
            raise ValueError("A project cannot be created with status 'archived'.")

        return self


class ProjectUpdateRequest(BaseModel):
    """Partial project update payload.

    Every field is optional so the caller can update just one of
    them, but at least one must be present — an empty body is
    rejected. `model_fields_set` (checked in `_validate` below, and
    read again by the route via `payload.model_fields_set`) is what
    lets the service distinguish "field omitted, leave unchanged" from
    "field explicitly provided" — which matters most for
    `description`: omitting it leaves the existing value alone, while
    explicitly sending `"description": null` clears it. `name`,
    unlike `description`, is NOT nullable at the database level, so an
    explicit null for `name` is rejected rather than silently ignored.

    `extra="forbid"` rejects `owner_id` and `knowledge_base_version`
    outright — neither field exists on this schema, and neither can
    ever be changed through this endpoint.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    status: ProjectStatus | None = Field(default=None)

    @model_validator(mode="after")
    def _validate(self) -> "ProjectUpdateRequest":
        provided = self.model_fields_set

        if not provided:
            raise ValueError("At least one field (name, description, status) must be provided.")

        if "name" in provided:
            if self.name is None:
                raise ValueError("name cannot be null.")
            trimmed = self.name.strip()
            if not (2 <= len(trimmed) <= 255):
                raise ValueError("name must be between 2 and 255 characters after trimming.")
            self.name = trimmed

        if "status" in provided and self.status == ProjectStatus.ARCHIVED:
            raise ValueError(
                "PATCH cannot set status to archived; "
                "use DELETE /api/v1/projects/{project_id} instead."
            )

        return self


class ProjectPublic(BaseModel):
    """Full project representation returned by every endpoint."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    status: ProjectStatus
    owner_id: uuid.UUID
    knowledge_base_version: int
    created_at: datetime
    updated_at: datetime
