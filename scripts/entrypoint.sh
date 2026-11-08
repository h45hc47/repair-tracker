#!/bin/sh
set -e
# Стартуем от root только чтобы поправить права на /data, дальше работаем как uid 1000
if [ "$(id -u)" = "0" ]; then
  chown -R 1000:1000 /data
  exec setpriv --reuid=1000 --regid=1000 --clear-groups "$0" "$@"
fi
alembic upgrade head
exec "$@"
