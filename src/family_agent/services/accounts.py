"""Profile lifecycle. Administration is independent of family roles."""

from typing import Literal
from uuid import uuid4

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .delivery import enqueue
from .lists import Conflict


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    morning_digest_enabled: bool
    morning_digest_time: str | None = Field(
        default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$"
    )
    pin: str | None = Field(default=None, pattern=r"^[0-9]{4,12}$")


class PersonalEdit(Preferences):
    revision: int
    current_pin: str | None = None


class Account(Preferences):
    role: Literal["parent", "child", "member"]
    telegram_user_id: int | None = Field(default=None, gt=0, le=2**52 - 1)
    is_admin: bool = False


class AccountEdit(Account):
    revision: int


class AccessChange(BaseModel, extra="forbid"):
    active: bool
    revision: int


def register(db, profile, admin=False):
    user = profile["id"]
    db.execute(
        "INSERT INTO members(id,profile,is_admin) VALUES(%s,%s,%s)",
        (user, Jsonb(profile), admin),
    )
    db.execute(
        """INSERT INTO registrations(id,status) VALUES(%s,'pending')
               ON CONFLICT(id) DO UPDATE SET status='pending',updated_at=now()""",
        (user,),
    )
    enqueue(db, "agent", "prepare", user, {})


def public(row):
    fields = (
        "id",
        "name",
        "role",
        "morning_digest_time",
        "morning_digest_enabled",
        "telegram_user_id",
    )
    return {
        **{k: row["profile"].get(k) for k in fields},
        "avatar": row["avatar"],
        "active": row["active"],
        "revision": row["revision"],
        "is_admin": row["is_admin"],
    }


class Accounts:
    def get_session(self, version: int):
        row = self.db.execute(
            "SELECT * FROM members WHERE id=%s AND active AND session_version=%s",
            (self.user, version),
        ).fetchone()
        if not row:
            raise PermissionError("Требуется повторный вход")
        return {**public(row), "pending_digest": row["profile"].get("pending_digest")}

    def _admin(self):
        # Serialize changes of privilege so two admins cannot demote each other concurrently.
        self.db.execute("SELECT pg_advisory_xact_lock(31842)")
        if not self.db.execute(
            "SELECT 1 FROM members WHERE id=%s AND active AND is_admin", (self.user,)
        ).fetchone():
            raise PermissionError("Нужны права администратора")

    def list_accounts(self):
        self._admin()
        rows = self.db.execute("""SELECT m.*, r.status FROM members m JOIN registrations r USING(id)
            ORDER BY m.active DESC,lower(m.profile->>'name'),id""")
        return [dict(public(row), pending=row["status"] == "pending") for row in rows]

    def _target(self, member_id, revision):
        row = self.db.execute(
            """SELECT m.*,r.status FROM members m JOIN registrations r USING(id)
            WHERE m.id=%s FOR UPDATE OF m""",
            (member_id,),
        ).fetchone()
        if not row:
            raise KeyError("Пользователь не найден")
        if row["status"] == "pending" or row["revision"] != revision:
            raise Conflict("Профиль изменился. Откройте его заново.")
        return row

    def _fields(self, member_id, form):
        from .profiles import pin_hash

        fields = form.model_dump(exclude={"revision", "current_pin", "pin", "is_admin"})
        telegram = fields.get("telegram_user_id")
        if (
            telegram
            and self.db.execute(
                """SELECT 1 FROM members WHERE id<>%s
            AND profile->>'telegram_user_id'=%s""",
                (member_id, str(telegram)),
            ).fetchone()
        ):
            raise Conflict("Этот Telegram уже привязан к другому профилю")
        if form.pin:
            salt = uuid4().hex
            fields.update(salt=salt, pin=pin_hash(form.pin, salt))
        return fields

    def create_account(self, form: Account):
        self._admin()
        if not form.pin:
            raise ValueError("Укажите PIN")
        member_id = "u-" + uuid4().hex
        profile = {
            "id": member_id,
            "pending_digest": None,
            **self._fields(member_id, form),
        }
        register(self.db, profile, form.is_admin)
        return {"id": member_id, "pending": True}

    def _write(self, row, form, admin):
        fields = self._fields(row["id"], form)
        revoke = bool(
            form.pin
            or row["is_admin"] != admin
            or fields.get("telegram_user_id", row["profile"].get("telegram_user_id"))
            != row["profile"].get("telegram_user_id")
        )
        new = self.db.execute(
            """UPDATE members SET profile=profile || %s,is_admin=%s,
            revision=revision+1,session_version=session_version+%s WHERE id=%s RETURNING *""",
            (Jsonb(fields), admin, int(revoke), row["id"]),
        ).fetchone()
        return new

    def edit_self(self, form: PersonalEdit):
        from .profiles import verify_pin

        row = self._target(self.user, form.revision)
        if not row["active"]:
            raise PermissionError("Профиль отключён")
        if form.pin and not verify_pin(row["profile"], form.current_pin or ""):
            raise PermissionError("Неверный текущий PIN")
        new = self._write(row, form, row["is_admin"])
        return {"version": new["session_version"], "profile": public(new)}

    def edit_account(self, member_id: str, form: AccountEdit):
        self._admin()
        row = self._target(member_id, form.revision)
        if member_id == self.user and (not form.is_admin or form.pin):
            raise PermissionError(
                "Нельзя снять свои права. Для смены своего PIN откройте «Мой профиль»."
            )
        return public(self._write(row, form, form.is_admin))

    def change_access(self, member_id: str, form: AccessChange):
        self._admin()
        if member_id == self.user:
            raise PermissionError("Нельзя отключить свой профиль")
        self._target(member_id, form.revision)
        row = self.db.execute(
            """UPDATE members SET active=%s,session_version=session_version+1,
            revision=revision+1 WHERE id=%s RETURNING *""",
            (form.active, member_id),
        ).fetchone()
        return public(row)

    def delete_account(self, member_id: str, revision: int):
        self._admin()
        if member_id == self.user:
            raise PermissionError("Нельзя удалить свой профиль")
        row = self._target(member_id, revision)
        self.db.execute("DELETE FROM members WHERE id=%s", (member_id,))
        self.db.execute(
            "UPDATE registrations SET status='deleted',updated_at=now() WHERE id=%s",
            (member_id,),
        )
        if row["avatar"]:
            enqueue(
                self.db,
                "identity",
                "clean_avatar",
                member_id,
                {"object_id": row["avatar"]},
            )
        return {"ok": True}
