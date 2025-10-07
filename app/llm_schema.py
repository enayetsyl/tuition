from typing import List, Literal
from pydantic import BaseModel, Field, field_validator, model_validator

class Option(BaseModel):
    label: Literal["A", "B", "C", "D"]
    text: str
    isCorrect: bool

class Question(BaseModel):
    numberOnPage: int = Field(ge=1, le=10)
    prompt: str
    difficulty: Literal["easy", "medium", "hard"]
    options: List[Option]
    explanation: str

    @field_validator("options")
    @classmethod
    def validate_options(cls, v: List[Option]):
        if len(v) != 4:
            raise ValueError("Options must have exactly 4 items")
        labels = [o.label for o in v]
        if labels != ["A", "B", "C", "D"]:
            raise ValueError("Options labels must be A, B, C, D in order")
        if sum(1 for o in v if o.isCorrect) != 1:
            raise ValueError("Exactly one option must be correct")
        return v

class PageQuizPayload(BaseModel):
    pageId: str
    questions: List[Question]

    @model_validator(mode="after")
    def validate_questions(self):
        nums = [q.numberOnPage for q in self.questions]
        if len(self.questions) != 10:
            raise ValueError("Must contain exactly 10 questions")
        if sorted(nums) != list(range(1, 11)):
            raise ValueError("numberOnPage must be 1..10 exactly once")
        return self
