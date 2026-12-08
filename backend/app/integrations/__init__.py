from flask import Blueprint

# Административная часть: ключи и реестр продуктов — сессия + полномочия + CSRF.
integrations_bp = Blueprint("integrations", __name__, url_prefix="/api/integrations")

# Открытый API v1: Bearer-ключ без сессии, поэтому CSRF не применяется (v1.7.1).
# Раньше маршруты /v1/* лежали в общем блюпринте и зависели от того, включена
# ли проверка CSRF глобально; теперь это отдельный блюпринт с явным освобождением.
integrations_v1_bp = Blueprint("integrations_v1", __name__, url_prefix="/api/integrations/v1")

from app.integrations import routes  # noqa: E402,F401
