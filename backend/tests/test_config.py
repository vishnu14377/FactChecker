"""Configuration loading: backend/.env must be applied before database.py reads DATABASE_URL."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_database_url_from_dotenv_file_is_used(tmp_path):
    for name in ("server.py", "database.py"):
        shutil.copy(BACKEND_DIR / name, tmp_path / name)
    db_path = tmp_path / "from-dotenv.db"
    (tmp_path / ".env").write_text(f"DATABASE_URL=sqlite:///{db_path}\nCORS_ORIGINS=https://app.example.com\n")
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"DATABASE_URL", "CORS_ORIGINS", "GEMINI_API_KEY", "SERPAPI_API_KEY", "BRAVE_API_KEY"}
    }

    result = subprocess.run(
        [sys.executable, "-c", "import server, database; print(database.DATABASE_URL); print(server.CORS_ORIGINS)"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    assert result.stdout.splitlines() == [f"sqlite:///{db_path}", "['https://app.example.com']"]
