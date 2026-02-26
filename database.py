from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Callable, Iterable, List

from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/titles.db")

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class Title(Base):
    __tablename__ = "titles"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, unique=True, nullable=False, index=True)
    normalized_title = Column(String, nullable=False, index=True)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def load_titles(session) -> List[Title]:
    return session.query(Title).all()


def bootstrap_sample_data(
    session,
    csv_path: Path,
    normalize_fn: Callable[[str], tuple[str, list[str]]],
) -> int:
    existing = session.query(Title).count()
    if existing > 0:
        return 0

    if not csv_path.exists():
        return 0

    inserted = 0
    seen: set[str] = set()
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            raw_title = (row.get("title") or "").strip()
            if not raw_title or raw_title in seen:
                continue
            seen.add(raw_title)
            normalized, _ = normalize_fn(raw_title)
            if not normalized:
                continue
            title = Title(title=raw_title, normalized_title=normalized)
            session.add(title)
            inserted += 1
    session.commit()
    return inserted


def upsert_titles(
    session,
    titles: Iterable[str],
    normalize_fn: Callable[[str], tuple[str, list[str]]],
) -> int:
    inserted = 0
    for raw_title in titles:
        raw_title = raw_title.strip()
        if not raw_title:
            continue
        normalized, _ = normalize_fn(raw_title)
        if not normalized:
            continue
        exists = session.query(Title).filter(Title.title == raw_title).first()
        if exists:
            continue
        session.add(Title(title=raw_title, normalized_title=normalized))
        inserted += 1
    if inserted:
        session.commit()
    return inserted


def delete_title(session, title: str) -> bool:
    """Delete a title by exact match. Returns True if a row was removed."""
    row = session.query(Title).filter(Title.title == title).first()
    if not row:
        return False
    session.delete(row)
    session.commit()
    return True
