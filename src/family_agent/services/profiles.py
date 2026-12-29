import base64
import hashlib
import hmac
import io
import os
from functools import lru_cache
from uuid import uuid4

from family_agent.chat.identity import Family, Member

from .accounts import Accounts
from .client import rpc


def pin_hash(pin, salt):
    return hashlib.scrypt(
        pin.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()


@lru_cache
def bucket():
    import boto3
    from botocore.exceptions import ClientError

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        region_name="us-east-1",
        aws_access_key_id=os.environ["S3_USER"],
        aws_secret_access_key=os.environ["S3_PASSWORD"],
    )
    try:
        s3.head_bucket(Bucket="avatars")
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        s3.create_bucket(Bucket="avatars")
    return s3


def verify_pin(profile, pin):
    return hmac.compare_digest(profile["pin"], pin_hash(pin, profile["salt"]))


class Profiles(Accounts):
    def __init__(self, conn, user, family):
        self.db = conn
        self.user = user

    def registration_result(self, success: bool):
        if self.db.execute(
            "UPDATE registrations SET status=%s,updated_at=now() WHERE id=%s AND status='pending'",
            ("active" if success else "cancelled", self.user),
        ).rowcount:
            if success:
                self.db.execute(
                    "UPDATE members SET active=true WHERE id=%s", (self.user,)
                )
            else:
                self.db.execute(
                    "DELETE FROM members WHERE id=%s AND NOT active", (self.user,)
                )
        return {"ok": True}

    def members(self):
        rows = self.db.execute(
            "SELECT profile - 'pin' - 'salt' AS data,avatar FROM members WHERE active ORDER BY id"
        )
        return [dict(row["data"], avatar=row["avatar"]) for row in rows]

    def login(self, pin: str):
        row = self.db.execute(
            "SELECT profile,session_version FROM members WHERE id=%s AND active",
            (self.user,),
        ).fetchone()
        if not row or not verify_pin(row["profile"], pin):
            raise PermissionError("Неверный PIN")
        return {"version": row["session_version"]}

    def telegram_session(self, telegram_id: int):
        row = self.db.execute(
            "SELECT session_version FROM members WHERE id=%s AND active AND profile->>'telegram_user_id'=%s",
            (self.user, str(telegram_id)),
        ).fetchone()
        if not row:
            raise PermissionError("Нет доступа")
        return {"version": row["session_version"]}

    def preferences(
        self,
        morning_digest_time: str | None,
        morning_digest_enabled: bool,
        pending_digest: str | None,
    ):
        from psycopg.types.json import Jsonb

        data = {
            "morning_digest_time": morning_digest_time,
            "morning_digest_enabled": morning_digest_enabled,
            "pending_digest": pending_digest,
        }
        self.db.execute(
            "UPDATE members SET profile=profile || %s,revision=revision+1 WHERE id=%s AND active",
            (Jsonb(data), self.user),
        )
        return {"ok": True}

    def avatar(self, member_id: str):
        row = self.db.execute(
            "SELECT avatar FROM members WHERE id=%s AND active", (member_id,)
        ).fetchone()
        if not row or not row["avatar"]:
            raise KeyError("Аватар отсутствует")
        data = bucket().get_object(Bucket="avatars", Key=row["avatar"])["Body"].read()
        return {"data": base64.b64encode(data).decode()}

    def replace_avatar(self, data: str):
        from PIL import Image, ImageOps, UnidentifiedImageError

        raw = base64.b64decode(data, validate=True)
        if len(raw) > 5 * 1024**2:
            raise ValueError("Размер файла до 5 МБ")
        try:
            with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as img:
                if img.width * img.height > 16000000:
                    raise ValueError("Слишком большое изображение")
                image = ImageOps.fit(
                    ImageOps.exif_transpose(img).convert("RGB"), (256, 256)
                )
                buf = io.BytesIO()
                image.save(buf, "JPEG", quality=88)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as e:
            raise ValueError("Выберите PNG, JPEG или WebP") from e
        old = self.db.execute(
            "SELECT avatar FROM members WHERE id=%s AND active FOR UPDATE", (self.user,)
        ).fetchone()
        if not old:
            raise PermissionError("Нет доступа")
        key = uuid4().hex + ".jpg"
        bucket().put_object(
            Bucket="avatars", Key=key, Body=buf.getvalue(), ContentType="image/jpeg"
        )
        self.db.execute("UPDATE members SET avatar=%s WHERE id=%s", (key, self.user))
        if old["avatar"]:
            from .delivery import enqueue

            enqueue(
                self.db,
                "identity",
                "clean_avatar",
                self.user,
                {"object_id": old["avatar"]},
            )
        return {"avatar": key}

    def clean_avatar(self, object_id: str):
        if not self.db.execute(
            "SELECT 1 FROM members WHERE avatar=%s", (object_id,)
        ).fetchone():
            bucket().delete_object(Bucket="avatars", Key=object_id)
        return {"ok": True}


class RemoteIdentity:
    def __init__(self):
        self.reload()

    def reload(self):
        self.family = Family([Member(**m, pin="") for m in rpc("identity", "members")])

    def authenticate_web(self, member_id, pin):
        rpc("identity", "login", member_id, pin=pin)
        return self.family.by_id(member_id)

    def save_member(self, member):
        rpc(
            "identity",
            "preferences",
            member.id,
            morning_digest_time=member.morning_digest_time,
            morning_digest_enabled=member.morning_digest_enabled,
            pending_digest=member.pending_digest,
        )
