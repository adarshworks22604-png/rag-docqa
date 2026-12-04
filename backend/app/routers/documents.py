import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..models import Document, User
from ..schemas import DocumentOut
from ..services.ingestion import ingest_document
from ..services.parsing import SUPPORTED_EXTENSIONS

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Save the file, create a 'queued' row, and ingest in the background. Returns immediately."""
    filename = Path(file.filename or "").name
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Unsupported file type. Use one of: {allowed}.")

    user_dir = Path(settings.storage_dir) / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    stored_path = user_dir / f"{uuid.uuid4().hex}{ext}"  # never trust the client's filename on disk

    max_bytes = settings.max_upload_mb * 1024 * 1024
    written, too_big = 0, False
    with stored_path.open("wb") as out:
        while block := file.file.read(1024 * 1024):
            written += len(block)
            if written > max_bytes:
                too_big = True
                break
            out.write(block)
    if too_big or written == 0:
        stored_path.unlink(missing_ok=True)
        if too_big:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Files can be up to {settings.max_upload_mb} MB.")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The uploaded file is empty.")

    doc = Document(user_id=user.id, filename=filename, stored_path=str(stored_path), status="queued")
    db.add(doc)
    db.commit()
    background_tasks.add_task(ingest_document, doc.id)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())
    return list(db.scalars(stmt))


def _get_owned(db: Session, user: User, document_id: int) -> Document:
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return doc


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _get_owned(db, user, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = _get_owned(db, user, document_id)
    Path(doc.stored_path).unlink(missing_ok=True)
    db.delete(doc)  # chunks are removed by ON DELETE CASCADE
    db.commit()
