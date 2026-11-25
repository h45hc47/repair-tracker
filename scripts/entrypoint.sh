#!/bin/sh
set -e
# Стартуем от root только чтобы поправить права на /data, дальше работаем как uid 1000
if [ "$(id -u)" = "0" ]; then
  chown -R 1000:1000 /data
  exec setpriv --reuid=1000 --regid=1000 --clear-groups "$0" "$@"
fi
alembic upgrade head
# первый администратор из ADMIN_EMAIL/ADMIN_PASSWORD (ничего не делает, если пользователи уже есть)
python -m app.modules.auth.cli bootstrap || echo "bootstrap администратора не выполнен"
exec "$@"
