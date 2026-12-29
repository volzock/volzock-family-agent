from pydantic import BaseModel


class HitlBody(BaseModel):
    approved: bool
