from pydantic import BaseModel
class Vacancy(BaseModel):
    external_id: str
    source: str
    title: str
    city: str | None = None
    level: str | None = None
    work_formats: list[str] = []
    url: str
    requirements: str | None = None
