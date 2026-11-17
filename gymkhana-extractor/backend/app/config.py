from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_vision_model: str = "gpt-4o"
    openai_image_detail: str = "high"
    vision_max_edge: int = 1600
    pdf_path: str = "input/membership-register.pdf"
    render_dpi: int = 110
    api_host: str = "127.0.0.1"
    api_port: int = 8791
    default_membership_months: int = 12
    est_input_usd_per_1m: float = 2.50
    est_output_usd_per_1m: float = 10.00
    est_image_tokens_high: int = 1500
    est_image_tokens_low: int = 850
    est_output_tokens_per_page: int = 600
    # v2 cell-level prototype
    api_spend_limit_usd: float = 2.0
    ink_ratio_empty: float = 0.035
    allow_legacy_whole_page: bool = False
    crop_dir_name: str = "crops"

    @property
    def root(self) -> Path:
        return ROOT

    @property
    def pdf_file(self) -> Path:
        path = Path(self.pdf_path)
        return path if path.is_absolute() else ROOT / path

    @property
    def data_dir(self) -> Path:
        return ROOT / "data"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "membership.db"

    @property
    def original_dir(self) -> Path:
        return ROOT / "output" / "pages" / "original"

    @property
    def preprocessed_dir(self) -> Path:
        return ROOT / "output" / "pages" / "preprocessed"

    @property
    def export_dir(self) -> Path:
        return ROOT / "output" / "exports"

    @property
    def log_dir(self) -> Path:
        return ROOT / "output" / "logs"

    @property
    def crop_dir(self) -> Path:
        return ROOT / "output" / self.crop_dir_name

    @property
    def layout_dir(self) -> Path:
        return ROOT / "output" / "layouts"


settings = Settings()
