"""Поиск и загрузка плагинов протоколов."""

from __future__ import annotations

import importlib.util
import logging
import sys
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from types import ModuleType
from typing import Any

from .plugin import ProtocolPlugin, validate_plugin

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "mbtools.plugins"


@dataclass
class LoadedPlugin:
    plugin: ProtocolPlugin
    source: str


@dataclass
class PluginLoadReport:
    loaded: list[LoadedPlugin] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)


def _instantiate(obj: Any) -> ProtocolPlugin:
    if isinstance(obj, type) and issubclass(obj, ProtocolPlugin):
        obj = obj()
    if not isinstance(obj, ProtocolPlugin):
        raise TypeError(
            f"Ожидался экземпляр ProtocolPlugin или его класс, получено {type(obj).__name__}"
        )
    validate_plugin(obj)
    return obj


def _load_module_from_path(path: Path) -> ModuleType:
    unique = abs(hash(str(path.resolve()))) % 10**8
    if path.is_dir():
        module_name = f"_mbtools_portable_{path.name}_{unique}"
        init_file = path / "__init__.py"
        if not init_file.is_file():
            init_file = path / "plugin.py"
        if not init_file.is_file():
            raise FileNotFoundError(
                f"В папке плагина нет __init__.py или plugin.py: {path}"
            )
        spec = importlib.util.spec_from_file_location(
            module_name, init_file, submodule_search_locations=[str(path)]
        )
    else:
        module_name = f"_mbtools_portable_{path.stem}_{unique}"
        spec = importlib.util.spec_from_file_location(module_name, path)

    if spec is None or spec.loader is None:
        raise ImportError(f"Не удалось создать спецификацию модуля: {path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def _plugin_from_module(module: ModuleType) -> ProtocolPlugin:
    obj = getattr(module, "PLUGIN", None)
    if obj is None:
        factory = getattr(module, "create_plugin", None)
        if callable(factory):
            obj = factory()
    if obj is None:
        raise AttributeError("В модуле плагина нет PLUGIN или create_plugin()")
    return _instantiate(obj)


class PluginRegistry:
    """Загружает плагины из entry points и каталога plugins."""

    def __init__(self, plugins_dir: Path | None = None) -> None:
        self.plugins_dir = plugins_dir

    def load_all(self) -> PluginLoadReport:
        report = PluginLoadReport()
        seen_ids: set[str] = set()
        self._load_entry_points(report, seen_ids)
        self._load_folder(report, seen_ids)
        report.loaded.sort(
            key=lambda item: (item.plugin.order, item.plugin.title.lower())
        )
        return report

    def _load_entry_points(
        self, report: PluginLoadReport, seen_ids: set[str]
    ) -> None:
        try:
            eps = entry_points()
            if hasattr(eps, "select"):
                selected = eps.select(group=ENTRY_POINT_GROUP)
            else:
                selected = eps.get(ENTRY_POINT_GROUP, ())
        except Exception as exc:  # noqa: BLE001
            self._fail(report, "entry points", exc)
            return

        for ep in selected:
            source = f"entry point «{ep.name}»"
            try:
                plugin = _instantiate(ep.load())
                self._accept(report, seen_ids, plugin, source)
            except Exception as exc:  # noqa: BLE001
                self._fail(report, source, exc)

    def _load_folder(self, report: PluginLoadReport, seen_ids: set[str]) -> None:
        folder = self.plugins_dir
        if folder is None or not folder.is_dir():
            return

        for path in sorted(folder.iterdir()):
            if path.name.startswith("_") or path.name == "__pycache__":
                continue
            if path.is_file():
                if path.suffix.lower() != ".py":
                    continue
            elif path.is_dir():
                if not (
                    (path / "__init__.py").is_file()
                    or (path / "plugin.py").is_file()
                ):
                    continue
            else:
                continue

            source = f"плагин «{path.name}»"
            try:
                module = _load_module_from_path(path)
                plugin = _plugin_from_module(module)
                self._accept(report, seen_ids, plugin, source)
            except Exception as exc:  # noqa: BLE001
                self._fail(report, source, exc)

    def _accept(
        self,
        report: PluginLoadReport,
        seen_ids: set[str],
        plugin: ProtocolPlugin,
        source: str,
    ) -> None:
        if plugin.id in seen_ids:
            raise ValueError(f"Плагин с id «{plugin.id}» уже загружен")
        seen_ids.add(plugin.id)
        report.loaded.append(LoadedPlugin(plugin=plugin, source=source))

    def _fail(
        self, report: PluginLoadReport, source: str, exc: Exception
    ) -> None:
        text = str(exc) or type(exc).__name__
        report.failed.append((source, text))
        logger.error("Не удалось загрузить %s: %s", source, text)
        logger.debug("Подробности ошибки плагина %s", source, exc_info=exc)
