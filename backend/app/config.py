"""Settings from environment variables (or a .env file)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Compellio Registry (never exposed publicly: only this backend calls it).
    registry_url: str = "http://localhost:6060"
    registry_timeout_seconds: float = 180.0

    # Chain JSON-RPC: one URL for the backend, one the browser can reach.
    chain_rpc_url: str = "http://localhost:8545"
    chain_rpc_public_url: str = "http://localhost:8545"
    chain_id: int = 31337

    # Public URL of this app, used in QR codes.
    public_base_url: str = "http://localhost:8000"

    # Where keys, the local index and trust-anchors.json live.
    data_dir: Path = Path("./data")

    # Trust anchor (authority id) per domain.
    trust_anchor_labs: str = "dak"
    trust_anchor_academia: str = "kaa"
    # "scopecheck": employers register themselves, checked against the register's public data.
    # "arbk" (or another id): a business registry that takes part and registers them itself.
    trust_anchor_employment: str = "scopecheck"

    # Optional: the wallet that must own every TAR contract (the Registry's wallet).
    registry_owner_address: str = ""

    # How long after the credential date a credential may be registered on-chain.
    labs_registration_window_days: int = 30
    academia_registration_window_days: int = 120
    employment_registration_window_days: int = 30

    @property
    def keys_dir(self) -> Path:
        return self.data_dir / "keys"

    @property
    def state_file(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def trust_anchors_file(self) -> Path:
        return self.data_dir / "trust-anchors.json"

    @property
    def register_path(self) -> Path:
        """ARBK's Open Data, imported by scripts/import_arbk.py (optional)."""
        return self.data_dir / "arbk.sqlite"


@lru_cache
def get_settings() -> Settings:
    return Settings()
