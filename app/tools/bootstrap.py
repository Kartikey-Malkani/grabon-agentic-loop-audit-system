from __future__ import annotations

from app.data.mock_db import MockMerchantDealStore
from app.tools.merchant_audit import (
    CompareDbTool,
    ExtractDealsTool,
    FetchHtmlTool,
    FlakyNetworkTool,
    GoogleCacheTool,
    JsRenderTool,
    ParseHtmlTool,
)
from app.tools.registry import ToolRegistry


def register_default_tools(
    registry: ToolRegistry, store: MockMerchantDealStore | None = None
) -> MockMerchantDealStore:
    store = store or MockMerchantDealStore()

    registry.register(FetchHtmlTool(store).spec, lambda: FetchHtmlTool(store))
    registry.register(ParseHtmlTool(store).spec, lambda: ParseHtmlTool(store))
    registry.register(ExtractDealsTool(store).spec, lambda: ExtractDealsTool(store))
    registry.register(CompareDbTool(store).spec, lambda: CompareDbTool(store))
    registry.register(GoogleCacheTool(store).spec, lambda: GoogleCacheTool(store))
    registry.register(JsRenderTool(store).spec, lambda: JsRenderTool(store))
    registry.register(FlakyNetworkTool(store).spec, lambda: FlakyNetworkTool(store))
    return store


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    register_default_tools(registry)
    return registry
