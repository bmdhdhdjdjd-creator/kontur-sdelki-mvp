"""Server entry point; requires an explicitly provisioned PostgreSQL and key file."""
import os
from pathlib import Path
from .workspace import create_app

database_url = os.environ['KONTUR_DATABASE_URL']
if not database_url.startswith(('postgresql://', 'postgresql+psycopg://')):
    raise RuntimeError('Server deployment requires PostgreSQL')
storage = Path(os.environ['KONTUR_DOCUMENT_DIR'])
key = Path(os.environ['KONTUR_KEY_FILE']).read_bytes()
app = create_app(database_url, storage, key, secure=True)
