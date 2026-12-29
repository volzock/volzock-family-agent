from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

from family_agent.core.approvals import HitlBody


class EventBody(BaseModel):
    title: str | None = None
    date: str | None = None
    time: str | None = None
    scope: str | None = None
    reminder: str | None = None
    participants: list[str] | None = None


def install(app: FastAPI, runtime, current_member):
    @app.get("/api/calendar-requests")
    def calendar_requests(request: Request):
        member_id = current_member(request)
        return runtime.calendar_acl.pending_for(member_id)

    @app.post("/api/calendar-requests/{requester_id}")
    def calendar_decide(requester_id: str, body: HitlBody, request: Request):
        member_id = current_member(request)
        if body.approved:
            runtime.calendar_acl.grant(member_id, viewer_id=requester_id)
        else:
            runtime.calendar_acl.deny(member_id, requester_id)
        return {"ok": True}

    @app.get("/api/calendar")
    def list_calendar(request: Request, month: str | None = None, owner: str | None = None):
        member_id = current_member(request)
        owner_id = owner if owner and owner != member_id else None
        try:
            return runtime.calendar.list_events(member_id, owner_id=owner_id, month=month)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    @app.post("/api/calendar")
    def add_calendar_event(body: EventBody, request: Request):
        member_id = current_member(request)
        if not body.title or not body.date:
            raise HTTPException(400, "Нужны название и дата")
        return runtime.calendar.add_event(
            member_id,
            title=body.title,
            date=body.date,
            time=body.time or "",
            participants=body.participants or [],
            reminder=body.reminder or "",
            scope=body.scope or "family",
        )

    @app.patch("/api/calendar/{event_id}")
    def patch_calendar_event(event_id: str, body: EventBody, request: Request):
        member_id = current_member(request)
        try:
            return runtime.calendar.update_event(
                member_id,
                event_id=event_id,
                title=body.title,
                date=body.date,
                time=body.time,
                reminder=body.reminder,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.delete("/api/calendar/{event_id}")
    def delete_calendar_event(event_id: str, request: Request):
        member_id = current_member(request)
        try:
            runtime.calendar.delete_event(member_id, event_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"ok": True}

    @app.get("/api/calendar-access")
    def calendar_access(request: Request):
        member_id = current_member(request)
        viewable = []
        for member in runtime.identity.family.members:
            if member.id == member_id:
                continue
            viewable.append(
                {
                    "id": member.id,
                    "name": member.name,
                    "allowed": runtime.calendar_acl.can_view(member.id, member_id),
                    "pending": any(
                        item.get("owner") == member.id
                        for item in runtime.calendar_acl.outgoing_for(member_id)
                    ),
                }
            )
        return {
            "viewable": viewable,
            "grants": runtime.calendar_acl.grants_of(member_id),
        }

    @app.post("/api/calendar-access/{owner_id}")
    def request_calendar_access(owner_id: str, request: Request):
        member_id = current_member(request)
        if owner_id == member_id:
            raise HTTPException(400, "Это ваш календарь")
        try:
            runtime.identity.family.by_id(owner_id)
        except KeyError as exc:
            raise HTTPException(404, "Человек не найден") from exc
        item = runtime.calendar_acl.request(owner_id, member_id)
        if runtime.distributed:
            return item
        requester = runtime.identity.family.by_id(member_id)
        runtime._notify(
            owner_id,
            "calendar_request",
            {
                "id": item["id"],
                "text": f"{requester.name} просит посмотреть твой календарь. Разрешить только просмотр?",
                "requester": member_id,
            },
        )
        return item

    @app.post("/api/calendar-access/{viewer_id}/revoke")
    def revoke_calendar_access(viewer_id: str, request: Request):
        member_id = current_member(request)
        runtime.calendar_acl.revoke(member_id, viewer_id=viewer_id)
        return {"ok": True}
