"""Settings read from the environment (and an optional .env file)."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    environment_key: str = os.getenv("FLAGSMITH_ENVIRONMENT_KEY", "")
    api_url: str = os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com/api/v1/")
    experiment_flag: str = os.getenv("EXPERIMENT_FLAG", "search_layout")
    guardrail_flag: str = os.getenv("GUARDRAIL_FLAG", "shipsafe_halt")
    conversion_event: str = os.getenv("CONVERSION_EVENT", "result_click")
    control_variant: str = os.getenv("CONTROL_VARIANT", "list")


settings = Settings()
