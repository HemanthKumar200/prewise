from dataclasses import dataclass
from pathlib import Path
import os
from dotenv import load_dotenv
load_dotenv()
ROOT = Path(__file__).resolve().parent.parent

@dataclass(frozen=True)
class Settings:
    provider: str = "offline"
    variant: str = "v2"
    db_path: str = "data/leadpilot.db"
    max_messages: int = 3
    timeout: float = 20
    consultation_url: str = ""
    token: str = ""
    database_url: str = ""
    production: bool = False

    def validate_server(self):
        if not self.production:
            return
        if len(self.token) < 32 or not self.token.isascii() or not self.token.isprintable() or " " in self.token:
            raise ValueError("Production requires a random ASCII APP_TOKEN of at least 32 characters")
        if not self.database_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("Production requires a PostgreSQL DATABASE_URL")
        if self.provider != "groq" or not all(os.getenv(k, "").strip() for k in ("GROQ_API_KEY", "GROQ_MODEL")):
            raise ValueError("Production requires LLM_PROVIDER=groq, GROQ_API_KEY and GROQ_MODEL")
        if self.variant not in ("v1", "v2"):
            raise ValueError("Invalid PROMPT_VERSION")

    @classmethod
    def env(cls):
        mode = os.getenv("APP_ENV", "local").strip().lower()
        if mode not in ("local", "production"):
            raise ValueError("APP_ENV must be local or production")
        return cls(database_url=os.getenv("DATABASE_URL",""),
            production=mode=="production",
            provider=os.getenv("LLM_PROVIDER","offline").lower(),
            variant=os.getenv("PROMPT_VERSION","v2"),
            db_path=os.getenv("DB_PATH","data/leadpilot.db"),
            max_messages=max(1,int(os.getenv("MAX_AUTOMATED_MESSAGES","3"))),
            timeout=float(os.getenv("LLM_TIMEOUT_SECONDS","20")),
            consultation_url=os.getenv("CONSULTATION_URL",""),
            token=os.getenv("APP_TOKEN",""))
