from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import DuplicateKeyError

from app.core.database import MongoDatabaseType

USERS_COLLECTION = "users"
EMAIL_UNIQUE_INDEX = "uq_users_email"


class DuplicateEmailError(Exception):
    pass


class UserRepository:
    def __init__(self, database: MongoDatabaseType) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[USERS_COLLECTION]

    async def ensure_indexes(self) -> None:
        await self._collection.create_index("email", unique=True, name=EMAIL_UNIQUE_INDEX)

    async def find_by_email(self, email: str) -> dict[str, Any] | None:
        normalized = "".join(email.split()).lower()
        return await self._collection.find_one({"email": normalized})

    async def find_by_id(self, user_id: str) -> dict[str, Any] | None:
        if not ObjectId.is_valid(user_id):
            return None
        return await self._collection.find_one({"_id": ObjectId(user_id)})

    async def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(tz=UTC)
        document: dict[str, Any] = {
            "email": "".join(email.split()).lower(),
            "full_name": full_name.strip() if full_name else None,
            "password_hash": password_hash,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        try:
            result = await self._collection.insert_one(document)
        except DuplicateKeyError as exc:
            raise DuplicateEmailError("Email is already registered.") from exc
        document["_id"] = result.inserted_id
        return document

    async def delete_by_id(self, user_id: str) -> bool:
        if not ObjectId.is_valid(user_id):
            return False
        result = await self._collection.delete_one({"_id": ObjectId(user_id)})
        return result.deleted_count == 1
