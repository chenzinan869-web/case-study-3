from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "innovatech-hr-backend"
    environment: str = "production"

    # Microsoft Entra ID OIDC / JWT validation
    azure_tenant_id: str
    azure_client_id: str

    # PostgreSQL 16 (asyncpg)
    database_url: str

    # Outbound Webhook to NETLAB Control Node (Ansible runner)
    webhook_target_url: str = "http://10.240.0.1:9000/hooks/innovatech-lifecycle"
    webhook_hmac_secret: str = "change-me-in-k8s-secret"
    webhook_timeout_seconds: float = 5.0

    @property
    def jwks_uri(self) -> str:
        return f"https://login.microsoftonline.com/{self.azure_tenant_id}/discovery/v2.0/keys"

    @property
    def valid_issuers(self) -> list[str]:
        return [
            f"https://login.microsoftonline.com/{self.azure_tenant_id}/v2.0",
            f"https://sts.windows.net/{self.azure_tenant_id}/",
        ]

    @property
    def valid_audiences(self) -> list[str]:
        return [
            self.azure_client_id,
            f"api://{self.azure_client_id}",
        ]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()