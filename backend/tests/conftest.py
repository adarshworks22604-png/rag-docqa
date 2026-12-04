import os
import sys
from pathlib import Path

# Tests use the fast fake embedder so nothing has to be downloaded.
os.environ.setdefault("EMBEDDING_BACKEND", "hash")
os.environ.setdefault("STORAGE_DIR", str(Path(__file__).parent / "_storage"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
