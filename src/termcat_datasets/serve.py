"""HTTP API that finds TERMCAT terms in text blocks (`termcat serve`)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .discrepancy import Detector
from .matcher import KINDS, MISSING, Index

MAX_CHARS = 200_000


class Block(BaseModel):
    id: str = Field(..., min_length=1, max_length=128)
    text: str
    source_text: str | None = None  # the English text it was translated from, for ``missing``


class CheckBody(BaseModel):
    language: str = Field(..., min_length=2, max_length=32)
    fields: list[str] = Field(default_factory=list, max_length=50)
    kinds: list[Literal["nonpreferred", "foreign", "info", "missing"]] = Field(
        default_factory=lambda: [*KINDS, MISSING])
    blocks: list[Block] = Field(default_factory=list, max_length=5000)


class MatchOut(BaseModel):
    block_id: str
    start: int
    end: int
    original: str
    kind: str
    replacements: list[str]
    concept_id: str
    field: str
    repertoire: str
    status: str
    term_lang: str
    definition: str | None
    source_url: str
    license: str


class CheckResponse(BaseModel):
    matches: list[MatchOut]


class FieldOut(BaseModel):
    field: str
    concepts: int


def create_app(index: Index) -> FastAPI:
    app = FastAPI(title="TERMCAT terminology check", docs_url=None, redoc_url=None)
    detector = Detector(index)

    @app.get("/health")
    def health():
        return {"status": "ok", "concepts": len(index.concepts)}

    @app.get("/fields", response_model=list[FieldOut])
    def fields():
        return index.fields()

    @app.post("/check", response_model=CheckResponse)
    def check(body: CheckBody):
        """Matches in Catalan text (``ca``, ``ca-ES``, ``ca-ES-valencia``); other languages get none."""
        if sum(len(b.text) + len(b.source_text or "") for b in body.blocks) > MAX_CHARS:
            raise HTTPException(status_code=413, detail="Text is too long to check at once.")
        if body.language.split("-")[0].lower() != "ca":
            return CheckResponse(matches=[])
        known = index.field_counts.keys()
        if unknown := [f for f in body.fields if f not in known]:
            raise HTTPException(status_code=400, detail=f"Unknown field(s): {', '.join(unknown)}")
        in_text = [k for k in body.kinds if k != MISSING]
        matches = []
        for b in body.blocks:
            if in_text or not body.kinds:
                matches += index.check(b.id, b.text, body.fields, in_text)
            if b.source_text and MISSING in body.kinds:
                matches += detector.missing(b.id, b.source_text, b.text, body.fields)
        return CheckResponse(matches=[asdict(m) for m in matches])

    return app
