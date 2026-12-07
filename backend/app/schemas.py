from typing import Literal
from pydantic import BaseModel, Field, field_validator


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default='Student', min_length=1, max_length=100)

    @field_validator('email')
    @classmethod
    def email_format(cls, value):
        value = value.strip().lower()
        if '@' not in value or '.' not in value.split('@')[-1]:
            raise ValueError('Enter a valid email address')
        return value


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=100)
    response_mode: Literal['simple', 'exam', 'tutor'] = 'simple'


class QuizRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=20)
    count: int = Field(default=5, ge=1, le=10)


class GeneratedQuestion(BaseModel):
    question: str = Field(min_length=1)
    options: list[str] = Field(min_length=4, max_length=4)
    answer: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=1)
    source_id: int = Field(ge=1)


class GeneratedQuiz(BaseModel):
    questions: list[GeneratedQuestion] = Field(min_length=1, max_length=10)


class Submission(BaseModel):
    answers: list[int] = Field(max_length=10)
