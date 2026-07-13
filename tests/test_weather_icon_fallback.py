"""Regression tests for weather-warning icon delivery and local fallback."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
from pathlib import Path
import sys
import types
import unittest


_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
_TEST_PACKAGE_NAME = "disaster_warning_icon_under_test"


def _install_test_package(name: str, path: Path) -> None:
    package = types.ModuleType(name)
    package.__path__ = [str(path)]
    sys.modules[name] = package


for package_name, relative_path in (
    (_TEST_PACKAGE_NAME, Path()),
    (f"{_TEST_PACKAGE_NAME}.core", Path("core")),
    (f"{_TEST_PACKAGE_NAME}.core.domain", Path("core/domain")),
    (f"{_TEST_PACKAGE_NAME}.core.message", Path("core/message")),
    (f"{_TEST_PACKAGE_NAME}.core.message.push", Path("core/message/push")),
    (f"{_TEST_PACKAGE_NAME}.core.services", Path("core/services")),
    (f"{_TEST_PACKAGE_NAME}.core.services.identity", Path("core/services/identity")),
    (f"{_TEST_PACKAGE_NAME}.core.sources", Path("core/sources")),
):
    _install_test_package(package_name, _REPOSITORY_ROOT / relative_path)


class _NoOpLogger:
    def debug(self, *args: object, **kwargs: object) -> None:
        pass

    def info(self, *args: object, **kwargs: object) -> None:
        pass

    def warning(self, *args: object, **kwargs: object) -> None:
        pass

    def error(self, *args: object, **kwargs: object) -> None:
        pass


class _ImageComponent:
    def __init__(self, kind: str, value: str) -> None:
        self.kind = kind
        self.value = value


class _Image:
    @staticmethod
    def fromBase64(value: str) -> _ImageComponent:
        return _ImageComponent("base64", value)

    @staticmethod
    def fromURL(value: str) -> _ImageComponent:
        return _ImageComponent("url", value)


class MessageChain:
    def __init__(self, chain: list[object]) -> None:
        self.chain = chain


_ASTRBOT_MODULE = types.ModuleType("astrbot")
_ASTRBOT_API_MODULE = types.ModuleType("astrbot.api")
_ASTRBOT_COMPONENTS_MODULE = types.ModuleType("astrbot.api.message_components")
_ASTRBOT_EVENT_MODULE = types.ModuleType("astrbot.api.event")
_ASTRBOT_API_MODULE.logger = _NoOpLogger()
_ASTRBOT_COMPONENTS_MODULE.Image = _Image
_ASTRBOT_EVENT_MODULE.MessageChain = MessageChain
_ASTRBOT_API_MODULE.message_components = _ASTRBOT_COMPONENTS_MODULE
_ASTRBOT_API_MODULE.event = _ASTRBOT_EVENT_MODULE
_ASTRBOT_MODULE.api = _ASTRBOT_API_MODULE
sys.modules["astrbot"] = _ASTRBOT_MODULE
sys.modules["astrbot.api"] = _ASTRBOT_API_MODULE
sys.modules["astrbot.api.message_components"] = _ASTRBOT_COMPONENTS_MODULE
sys.modules["astrbot.api.event"] = _ASTRBOT_EVENT_MODULE


class EarthquakeEvent:
    pass


class TsunamiEvent:
    pass


class WeatherEvent:
    def __init__(self, metadata: dict[str, object]) -> None:
        self.metadata = metadata
        self.alert_type = ""


_DOMAIN_MODULE_NAME = f"{_TEST_PACKAGE_NAME}.core.domain.event_models"
_DOMAIN_MODULE = types.ModuleType(_DOMAIN_MODULE_NAME)
_DOMAIN_MODULE.EarthquakeEvent = EarthquakeEvent
_DOMAIN_MODULE.EventEnvelope = object
_DOMAIN_MODULE.TsunamiEvent = TsunamiEvent
_DOMAIN_MODULE.WeatherEvent = WeatherEvent
sys.modules[_DOMAIN_MODULE_NAME] = _DOMAIN_MODULE


_IDENTITY_MODULE_NAME = f"{_TEST_PACKAGE_NAME}.core.services.identity.event_identity"
_IDENTITY_MODULE = types.ModuleType(_IDENTITY_MODULE_NAME)
_IDENTITY_MODULE.resolve_report_num = lambda event: None
sys.modules[_IDENTITY_MODULE_NAME] = _IDENTITY_MODULE


_SOURCE_CATALOG_MODULE_NAME = f"{_TEST_PACKAGE_NAME}.core.sources.source_catalog"
_SOURCE_CATALOG_MODULE = types.ModuleType(_SOURCE_CATALOG_MODULE_NAME)
_SOURCE_CATALOG_MODULE.get_source_ids_by_type = lambda source_type: []
sys.modules[_SOURCE_CATALOG_MODULE_NAME] = _SOURCE_CATALOG_MODULE


class SourceType:
    EARTHQUAKE_WARNING = object()


_SOURCE_ENTRY_MODULE_NAME = f"{_TEST_PACKAGE_NAME}.core.sources.source_entry"
_SOURCE_ENTRY_MODULE = types.ModuleType(_SOURCE_ENTRY_MODULE_NAME)
_SOURCE_ENTRY_MODULE.SourceType = SourceType
sys.modules[_SOURCE_ENTRY_MODULE_NAME] = _SOURCE_ENTRY_MODULE


_MESSAGE_BUILD_PATH = (
    _REPOSITORY_ROOT / "core" / "message" / "push" / "message_build_service.py"
)
_MESSAGE_BUILD_MODULE_NAME = (
    f"{_TEST_PACKAGE_NAME}.core.message.push.message_build_service"
)
_MESSAGE_BUILD_SPEC = importlib.util.spec_from_file_location(
    _MESSAGE_BUILD_MODULE_NAME,
    _MESSAGE_BUILD_PATH,
)
if _MESSAGE_BUILD_SPEC is None or _MESSAGE_BUILD_SPEC.loader is None:
    raise RuntimeError("unable to load message build service module")
_MESSAGE_BUILD_MODULE = importlib.util.module_from_spec(_MESSAGE_BUILD_SPEC)
sys.modules[_MESSAGE_BUILD_MODULE_NAME] = _MESSAGE_BUILD_MODULE
_MESSAGE_BUILD_SPEC.loader.exec_module(_MESSAGE_BUILD_MODULE)

MessageBuildService = _MESSAGE_BUILD_MODULE.MessageBuildService


class _Manager:
    def __init__(self, fetch_result: dict[str, object] | None) -> None:
        self.config: dict[str, object] = {}
        self.fetch_result = fetch_result
        self.requested_urls: list[str] = []

    async def fetch_remote_media(
        self,
        url: str,
        *,
        expected_kind: str,
    ) -> dict[str, object] | None:
        if expected_kind != "image":
            raise AssertionError(f"unexpected media kind: {expected_kind}")
        self.requested_urls.append(url)
        return self.fetch_result


def _weather_event(weather_code: str) -> object:
    return types.SimpleNamespace(
        event=WeatherEvent({"type": weather_code}),
        metadata={},
    )


class WeatherIconFallbackTests(unittest.TestCase):
    def test_weather_icon_uses_proxy_and_embeds_remote_png(self) -> None:
        manager = _Manager({"data": b"proxy-png"})
        service = MessageBuildService(manager)
        chain = MessageChain([])

        asyncio.run(
            service._append_weather_icon_if_needed(
                chain,
                _weather_event("11B07_yellow"),
                {"weather_config": {"enable_weather_icon": True}},
            )
        )

        self.assertEqual(
            manager.requested_urls,
            ["https://api.fanstudio.tech/we/img/alarm_icon.php?type=11B07_yellow"],
        )
        self.assertEqual(len(chain.chain), 1)
        self.assertEqual(chain.chain[0].kind, "base64")
        self.assertEqual(base64.b64decode(chain.chain[0].value), b"proxy-png")

    def test_weather_icon_falls_back_to_local_yellow_png(self) -> None:
        manager = _Manager(None)
        service = MessageBuildService(manager)
        chain = MessageChain([])

        asyncio.run(
            service._append_weather_icon_if_needed(
                chain,
                _weather_event("11B07_yellow"),
                {"weather_config": {"enable_weather_icon": True}},
            )
        )

        self.assertEqual(len(chain.chain), 1)
        self.assertEqual(chain.chain[0].kind, "base64")
        expected = (
            _REPOSITORY_ROOT / "resources" / "weatheralarm_logo" / "fallback_yellow.png"
        ).read_bytes()
        self.assertEqual(base64.b64decode(chain.chain[0].value), expected)


if __name__ == "__main__":
    unittest.main()
