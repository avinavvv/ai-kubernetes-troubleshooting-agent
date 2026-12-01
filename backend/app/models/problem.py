from pydantic import BaseModel, Field


class Problem(BaseModel):
    """An error explained for a beginner: what happened and what to check. Never a stack trace."""

    code: str
    title: str
    message: str
    hints: list[str] = Field(default_factory=list)
