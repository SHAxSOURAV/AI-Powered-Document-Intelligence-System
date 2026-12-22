from typing import Any

from fastapi import Request
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.server_api import ServerApi

from app.core.config import Settings

MongoClientType = AsyncMongoClient[dict[str, Any]]
MongoDatabaseType = AsyncDatabase[dict[str, Any]]


def create_mongo_client(settings: Settings) -> MongoClientType:
    return AsyncMongoClient(
        settings.mongodb_uri,
        server_api=ServerApi(version="1", strict=False, deprecation_errors=True),
    )


async def ping_database(database: MongoDatabaseType) -> None:
    response = await database.command("ping")
    if int(response.get("ok", 0)) != 1:
        raise RuntimeError("MongoDB ping returned non-ok status.")


async def close_mongo_client(client: MongoClientType) -> None:
    await client.close()


def get_database(request: Request) -> MongoDatabaseType:
    database: MongoDatabaseType = request.app.state.database
    return database
