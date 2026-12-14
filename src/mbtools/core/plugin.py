"""Контракт плагина протокола и контекст приложения."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget

from .errors import PluginError

if TYPE_CHECKING:
    from .tasks import TaskRunner

API_VERSION = 1


@dataclass(frozen=True)
class PluginTab:
    """Вкладка, которую плагин добавляет в главное окно."""

    title: str
    widget: QWidget


@dataclass(frozen=True)
class AppContext:
    """Сервисы ядра, доступные плагину."""

    app_version: str
    base_dir: Path
    data_dir: Path
    plugins_dir: Path
    logger: logging.Logger
    tasks: "TaskRunner"


class ProtocolPlugin(ABC):
    """Базовый класс плагина протокола."""

    api_version: int = API_VERSION
    id: str = ""
    title: str = ""
    order: int = 100

    @abstractmethod
    def create_tabs(self, ctx: AppContext) -> list[PluginTab]:
        """Создать вкладки плагина для главного окна."""


def validate_plugin(plugin: ProtocolPlugin) -> None:
    """Проверить, что плагин соответствует текущему API."""
    if not isinstance(plugin, ProtocolPlugin):
        raise PluginError(
            f"Ожидался экземпляр ProtocolPlugin, получено {type(plugin).__name__}"
        )
    if plugin.api_version != API_VERSION:
        raise PluginError(
            f"Плагин «{plugin.id or plugin.title or 'без имени'}» требует API "
            f"v{plugin.api_version}, поддерживается v{API_VERSION}"
        )
    if not isinstance(plugin.id, str) or not plugin.id.strip():
        raise PluginError("У плагина не задан id")
    if not isinstance(plugin.title, str) or not plugin.title.strip():
        raise PluginError(f"У плагина «{plugin.id}» не задан title")
    if not isinstance(plugin.order, int):
        raise PluginError(f"У плагина «{plugin.id}» некорректный order")
