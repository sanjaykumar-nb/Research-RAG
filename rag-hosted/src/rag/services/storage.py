"""S3-compatible object storage service for document upload and management.

Works against any S3-compatible provider (Backblaze B2, Cloudflare R2,
MinIO, AWS S3) via a plain endpoint URL - see config.py for why B2 and R2
can't share an "account id" shaped config field.
"""
import os
import uuid
import hashlib
from datetime import datetime, timedelta
from typing import Optional

import boto3
from botocore.exceptions import ClientError
from botocore.config import Config

from ..config import settings
from ..security import generate_encryption_key as _generate_encryption_key
from ..security import encrypt_with_key as _encrypt_with_key
from ..security import decrypt_with_key as _decrypt_with_key


class ObjectStorageService:
    """Handles document storage operations against an S3-compatible bucket."""

    def __init__(self):
        self.client = boto3.client(
            's3',
            endpoint_url=settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY,
            config=Config(signature_version='s3v4'),
            region_name=settings.S3_REGION,
        )
        self.bucket = settings.S3_BUCKET
        self.public_url = settings.S3_PUBLIC_URL

        # Presigned URLs are handed to the browser, which may not be able to
        # resolve the same host the backend uses internally - e.g. local
        # Docker Compose, where the API reaches MinIO at "minio:9000" but a
        # browser on the host needs "localhost:9000". S3_PUBLIC_URL lets
        # that browser-facing host be configured separately; it's a no-op
        # in production, where the S3-compatible endpoint is already public.
        self._presign_client = boto3.client(
            's3',
            endpoint_url=settings.S3_PUBLIC_URL or settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY,
            config=Config(signature_version='s3v4'),
            region_name=settings.S3_REGION,
        )

    def _get_object_key(self, project_id: str, filename: str) -> str:
        """Generate a unique object key, namespaced under the owning project.

        Every object lives under projects/{project_id}/... - this prefix is
        what /documents/confirm checks a caller-supplied key against, so a
        user can't register another project's object as their own document.
        """
        unique_id = uuid.uuid4().hex[:8]
        ext = os.path.splitext(filename)[1].lower()
        timestamp = datetime.utcnow().strftime("%Y%m%d")
        return f"projects/{project_id}/{timestamp}/{unique_id}{ext}"

    def generate_presigned_upload_url(
        self,
        project_id: str,
        filename: str,
        content_type: str,
        expires_in: int = 3600
    ) -> dict:
        """Generate presigned URL for direct client upload."""
        object_key = self._get_object_key(project_id, filename)

        try:
            presigned_url = self._presign_client.generate_presigned_url(
                'put_object',
                Params={
                    'Bucket': self.bucket,
                    'Key': object_key,
                    'ContentType': content_type
                },
                ExpiresIn=expires_in
            )

            return {
                'upload_url': presigned_url,
                'object_key': object_key,
                'expires_in': expires_in,
                'expires_at': (datetime.utcnow() + timedelta(seconds=expires_in)).isoformat()
            }
        except ClientError as e:
            raise Exception(f"Failed to generate presigned URL: {e}")

    def generate_presigned_download_url(
        self,
        object_key: str,
        expires_in: int = 3600
    ) -> str:
        """Generate presigned URL for document download."""
        try:
            return self._presign_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': self.bucket, 'Key': object_key},
                ExpiresIn=expires_in
            )
        except ClientError as e:
            raise Exception(f"Failed to generate download URL: {e}")

    def delete_object(self, object_key: str) -> bool:
        """Delete object from storage."""
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
            return True
        except ClientError:
            return False

    def object_exists(self, object_key: str) -> bool:
        """Check if object exists."""
        try:
            self.client.head_object(Bucket=self.bucket, Key=object_key)
            return True
        except ClientError:
            return False

    def get_object_metadata(self, object_key: str) -> Optional[dict]:
        """Get object metadata."""
        try:
            response = self.client.head_object(Bucket=self.bucket, Key=object_key)
            return {
                'content_length': response.get('ContentLength'),
                'content_type': response.get('ContentType'),
                'last_modified': response.get('LastModified'),
                'etag': response.get('ETag', '').strip('"')
            }
        except ClientError:
            return None

    def download_object(self, object_key: str) -> Optional[bytes]:
        """Download object content."""
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=object_key)
            return response['Body'].read()
        except ClientError:
            return None

    def upload_object(
        self,
        object_key: str,
        content: bytes,
        content_type: str,
        metadata: Optional[dict] = None
    ) -> bool:
        """Upload object to storage.

        No provider-level ServerSideEncryption parameter here - B2's
        S3-compatible layer doesn't support SSE-S3 the way R2 does, and the
        app already encrypts document bytes at the application layer with a
        per-document key (see generate_encryption_key/encrypt_with_key)
        before they ever reach this method, which works identically on any
        provider.
        """
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=object_key,
                Body=content,
                ContentType=content_type,
                Metadata=metadata or {},
            )
            return True
        except ClientError:
            return False

    def get_public_url(self, object_key: str) -> str:
        """Get public URL for object (if bucket is public)."""
        if self.public_url:
            return f"{self.public_url.rstrip('/')}/{object_key}"
        return f"{settings.S3_ENDPOINT_URL.rstrip('/')}/{self.bucket}/{object_key}"

    def compute_content_hash(self, content: bytes) -> str:
        """Compute SHA256 hash of content for deduplication."""
        return hashlib.sha256(content).hexdigest()

    # ── Per-document encryption ──────────────────────────────────────────
    # Thin delegation to security.py's Fernet helpers, exposed here as
    # methods so callers only need one import for "upload a document".

    def generate_encryption_key(self) -> str:
        """Generate a new per-document encryption key."""
        return _generate_encryption_key()

    def encrypt_with_key(self, data: bytes, key: str) -> bytes:
        """Encrypt document bytes with a per-document key."""
        return _encrypt_with_key(data, key)

    def decrypt_with_key(self, data: bytes, key: str) -> bytes:
        """Decrypt document bytes with a per-document key."""
        return _decrypt_with_key(data, key)


# Global instance
r2_storage = ObjectStorageService()
