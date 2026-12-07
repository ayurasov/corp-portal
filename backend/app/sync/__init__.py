"""Живая синхронизация со старым порталом (релиз 1.7.0).

Источник (bps-dc, SharePoint 2007) читается только на чтение: SOAP
``GetListItems``, ``GetList`` и ``GetListCollection``. Клиент живёт в
``app.sync.client``, разбор ответа — в ``app.sync.xml``, журнал запусков и
изменений — в ``app.sync.journal``.

Веб-приложение к источнику не обращается: синхронизацию выполняет отдельный
воркер (``scripts/sync_worker.py``), а ручной запуск из администрирования
ставит задание в очередь.
"""

from flask import Blueprint

sync_bp = Blueprint("sync", __name__, url_prefix="/api/sync")

from app.sync import routes  # noqa: E402,F401  (регистрация маршрутов)
