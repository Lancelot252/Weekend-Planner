from __future__ import annotations

from pydantic import BaseModel


class SchemaRepair:
    def validate(self, schema: type[BaseModel], payload: dict) -> BaseModel:
        return schema.model_validate(payload)

