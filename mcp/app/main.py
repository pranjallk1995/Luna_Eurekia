"""Compose and run Luna Eurekia's MCP and HTTP server."""

from app.core.config import AppConfig
from app.data.database import Database
from app.data.drafts import DraftRepository
from app.data.repositories import EntryRepository
from app.integrations.embeddings import OllamaEmbedder
from app.integrations.local_images import LocalDrawings, LocalImageModel
from app.integrations.visia import VisiaImages
from app.integrations.web import PublicWeb
from app.services.application import EurekiaService, Indexer
from app.services.authoring import AuthoringService
from app.services.drawings import EntryDrawings
from app.services.workflow import EntryWorkflow
from app.transport.branding import ServerBranding
from app.transport.drawings import EurekiaDrawings
from app.transport.http_routes import EurekiaHTTPRoutes
from app.transport.luna_mcp import LunaMCP
from app.transport.mcp_tools import INSTRUCTIONS, EurekiaMCPTools


def build(config: AppConfig, database: Database, embedder: OllamaEmbedder) -> tuple[LunaMCP, Indexer]:
    service = EurekiaService(
        EntryRepository(database), embedder, VisiaImages(config.visia_api_url, config.visia_companion_token))
    authoring = AuthoringService(service, DraftRepository(database), EntryWorkflow(PublicWeb()))
    branding = ServerBranding(config.mcp_public_url)
    mcp = LunaMCP(
        "Luna Eurekia", app="eurekia", public_url=config.mcp_public_url, api_token=config.api_token,
        remove_user=database.tenants.remove, instructions=INSTRUCTIONS, host=config.host, port=config.port,
        stateless_http=True, json_response=True, icons=branding.mcp_icons(),
    )
    EurekiaMCPTools(mcp, service, authoring)
    EurekiaHTTPRoutes(mcp, service, authoring, branding)
    EurekiaDrawings(mcp, EntryDrawings(service, LocalDrawings(LocalImageModel(getattr(config, "imagegen_url", "")))))
    return mcp, Indexer(service, database.tenants.users)


def main() -> None:
    config = AppConfig.from_env()
    database = Database(config.database_url)
    database.open()
    mcp, indexer = build(config, database, OllamaEmbedder(config.ollama_url, config.embedding_model))
    indexer.start()
    try:
        mcp.run(transport="streamable-http")
    finally:
        database.close()


if __name__ == "__main__":
    main()
