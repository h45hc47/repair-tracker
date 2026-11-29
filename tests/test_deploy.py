"""Защита от случайной порчи конфигурации прокси: от этих строк зависит безопасность входа."""
from pathlib import Path

NGINX = Path(__file__).resolve().parent.parent / "deploy" / "nginx"


def test_proxy_config_keeps_the_security_critical_lines():
    conf = (NGINX / "repair-tracker.conf").read_text()
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in conf  # не добавлять к присланному клиентом
    assert "proxy_set_header X-Forwarded-For $proxy_add" not in conf
    assert "proxy_set_header Host $http_host;" in conf  # Origin сверяется с Host вместе с портом
    assert "proxy_pass http://127.0.0.1:8000;" in conf
    assert 'map "$request_method:$uri" $rt_login_key' in conf and "limit_req zone=rt_login" in conf
    assert "Strict-Transport-Security" in conf and "return 301 https://$host$request_uri;" in conf
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in conf


def test_bootstrap_config_does_not_serve_the_app_over_http():
    conf = (NGINX / "repair-tracker.bootstrap.conf").read_text()
    assert "proxy_pass" not in conf and "acme-challenge" in conf


def test_compose_publishes_the_port_on_loopback_only_and_trusts_the_proxy():
    compose = (NGINX.parent.parent / "docker-compose.yml").read_text()
    assert '"127.0.0.1:8000:8000"' in compose and "FORWARDED_ALLOW_IPS" in compose
