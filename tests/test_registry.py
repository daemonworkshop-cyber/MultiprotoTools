from __future__ import annotations

from pathlib import Path

from mbtools.core.registry import PluginRegistry


def test_demo_plugin_loaded_from_entry_point() -> None:
    report = PluginRegistry().load_all()
    ids = [item.plugin.id for item in report.loaded]
    assert "demo" in ids


def test_plugin_loaded_from_plugins_folder(tmp_path: Path) -> None:
    (tmp_path / "hello.py").write_text(
        "from PySide6.QtWidgets import QWidget\n"
        "from mbtools.core.plugin import ProtocolPlugin, PluginTab\n"
        "class HelloPlugin(ProtocolPlugin):\n"
        "    api_version = 1\n"
        "    id = 'hello'\n"
        "    title = 'Привет'\n"
        "    order = 10\n"
        "    def create_tabs(self, ctx):\n"
        "        return [PluginTab(title='Привет', widget=QWidget())]\n"
        "PLUGIN = HelloPlugin()\n",
        encoding="utf-8",
    )

    report = PluginRegistry(plugins_dir=tmp_path).load_all()

    assert any(item.plugin.id == "hello" for item in report.loaded)


def test_broken_plugin_does_not_break_others(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text(
        "raise RuntimeError('сломанный плагин')\n", encoding="utf-8"
    )
    (tmp_path / "wrong_api.py").write_text(
        "from mbtools.core.plugin import ProtocolPlugin\n"
        "class OldPlugin(ProtocolPlugin):\n"
        "    api_version = 999\n"
        "    id = 'old'\n"
        "    title = 'Старый'\n"
        "    def create_tabs(self, ctx):\n"
        "        return []\n"
        "PLUGIN = OldPlugin()\n",
        encoding="utf-8",
    )
    (tmp_path / "good.py").write_text(
        "from PySide6.QtWidgets import QWidget\n"
        "from mbtools.core.plugin import ProtocolPlugin, PluginTab\n"
        "class GoodPlugin(ProtocolPlugin):\n"
        "    id = 'good'\n"
        "    title = 'Хороший'\n"
        "    def create_tabs(self, ctx):\n"
        "        return [PluginTab(title='Ок', widget=QWidget())]\n"
        "def create_plugin():\n"
        "    return GoodPlugin()\n",
        encoding="utf-8",
    )

    report = PluginRegistry(plugins_dir=tmp_path).load_all()

    loaded_ids = [item.plugin.id for item in report.loaded]
    assert "good" in loaded_ids
    assert "old" not in loaded_ids
    assert len(report.failed) == 2
    failed_sources = " ".join(source for source, _ in report.failed)
    assert "broken.py" in failed_sources
    assert "wrong_api.py" in failed_sources


def test_duplicate_plugin_id_rejected(tmp_path: Path) -> None:
    code = (
        "from PySide6.QtWidgets import QWidget\n"
        "from mbtools.core.plugin import ProtocolPlugin, PluginTab\n"
        "class DupPlugin(ProtocolPlugin):\n"
        "    id = 'dup'\n"
        "    title = 'Дубликат'\n"
        "    def create_tabs(self, ctx):\n"
        "        return [PluginTab(title='Дубль', widget=QWidget())]\n"
        "PLUGIN = DupPlugin()\n"
    )
    (tmp_path / "one.py").write_text(code, encoding="utf-8")
    (tmp_path / "two.py").write_text(code, encoding="utf-8")

    report = PluginRegistry(plugins_dir=tmp_path).load_all()

    loaded_ids = [item.plugin.id for item in report.loaded]
    assert loaded_ids.count("dup") == 1
    assert len(report.failed) == 1
