from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.core.database import close_mongo_client, create_mongo_client
from app.features.auth.repository import USERS_COLLECTION, DuplicateEmailError, UserRepository
from app.features.auth.security import hash_password


async def test_duplicate_email_enforced_by_real_mongodb_index() -> None:
    settings = get_settings()
    client = create_mongo_client(settings)
    db = client[settings.db_name]
    repo = UserRepository(db)
    test_email = f"it-dup-{uuid4().hex}@example.com"
    try:
        await repo.ensure_indexes()
        index_info = await db[USERS_COLLECTION].index_information()
        assert index_info["uq_users_email"]["key"] == [("email", 1)]
        assert index_info["uq_users_email"]["unique"] is True

        pw_hash = hash_password("IntegrationTest1!")
        created = await repo.create_user(email=test_email, password_hash=pw_hash)
        assert created["email"] == test_email

        with pytest.raises(DuplicateEmailError):
            await repo.create_user(email=test_email.upper(), password_hash=pw_hash)
    finally:
        await db[USERS_COLLECTION].delete_one({"email": test_email})
        await close_mongo_client(client)
