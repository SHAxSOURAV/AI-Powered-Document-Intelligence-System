"""Private Cloudflare R2 (S3-compatible) storage client."""

from pathlib import Path
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


class ObjectStorage(Protocol):
    def upload_file(self, local_path: Path, key: str, content_type: str) -> None: ...
    def download_file(self, key: str, local_path: Path) -> None: ...
    def generate_presigned_get_url(self, key: str, expires_in: int = 600) -> str: ...
    def delete_object(self, key: str) -> None: ...


class R2ObjectStorage:
    """Private S3/R2 storage wrapper using Signature Version 4."""

    def __init__(
        self,
        *,
        bucket_name: str,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        region_name: str = "auto",
    ) -> None:
        self._bucket = bucket_name
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region_name,
            config=Config(
                signature_version="s3v4",
                retries={"total_max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=30,
                max_pool_connections=20,
            ),
        )

    def upload_file(self, local_path: Path, key: str, content_type: str) -> None:
        self._client.upload_file(
            str(local_path),
            self._bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )

    def download_file(self, key: str, local_path: Path) -> None:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self._client.download_file(self._bucket, key, str(local_path))

    def generate_presigned_get_url(self, key: str, expires_in: int = 600) -> str:
        url: str = self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=expires_in,
        )
        return url

    def delete_object(self, key: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except ClientError:
            raise
