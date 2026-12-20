from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SEMSIYE_")

    service: str = "semsiye-academy"
    version: str = "0.1.0"
    advisor_prompt: str = "v1"
    database_path: Path = Path("data/local/semsiye.sqlite3")

    @property
    def database_file(self) -> Path:
        return PROJECT_ROOT / self.database_path


settings = Settings()
