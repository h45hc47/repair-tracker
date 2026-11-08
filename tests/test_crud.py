import pytest

from app.core.money import format_money, parse_money

NB = "\u202f"


def test_money():
    assert parse_money("1 500,50") == 150050
    assert parse_money("10") == 1000
    assert format_money(150050) == f"1{NB}500,50"
    for bad in ("abc", "-5", "nan"):
        with pytest.raises(ValueError):
            parse_money(bad)


async def test_service_crud_flow(client):
    r = await client.post("/catalog/services", data={"name": "Диагностика", "base_price": "1500,50"})
    assert r.status_code == 200 and f"1{NB}500,50" in r.text
    assert "Диагностика" in (await client.get("/catalog/services")).text

    dup = await client.post("/catalog/services", data={"name": "Диагностика", "base_price": "1"})
    assert dup.headers["HX-Retarget"].startswith("#error-")
    bad = await client.post("/catalog/services", data={"name": "X", "base_price": "abc"})
    assert bad.headers["HX-Retarget"].startswith("#error-")

    assert 'class="archived"' in (await client.post("/catalog/services/1/toggle")).text
    upd = await client.post("/catalog/services/1", data={"name": "Диагностика+", "base_price": "2000"})
    assert "Диагностика+" in upd.text


async def test_client_delete(client):
    await client.post("/clients", data={"name": "Кафе «Север»"})
    assert (await client.delete("/clients/1")).text == ""
    assert (await client.get("/clients/1")).status_code == 404
