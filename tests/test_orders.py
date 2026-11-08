BASE = {"title": "Пароконвектомат не греет", "started_at": "2026-11-01"}


async def test_order_lifecycle(client):
    r = await client.post("/orders", data=BASE)
    assert r.status_code == 303 and r.headers["location"] == "/orders/1"

    page = await client.get("/orders/1")
    assert "Пароконвектомат" in page.text and "В работе" in page.text

    full = BASE | {"my_share_percent": "50", "completed_at": "2026-11-03", "paid_at": "2026-11-10"}
    bad = await client.post("/orders/1", data=full | {"started_at": "2026-11-05"})
    assert bad.status_code == 422 and "раньше даты начала" in bad.text

    assert (await client.post("/orders/1", data=full)).status_code == 303
    assert "Оплачен" in (await client.get("/orders/1")).text
    assert "Пароконвектомат" in (await client.get("/orders?status=paid")).text
    assert "Пароконвектомат" not in (await client.get("/orders?status=in_progress")).text

    assert (await client.post("/orders/1/delete")).status_code == 303
    assert "Пароконвектомат" not in (await client.get("/orders")).text


async def test_create_validation_and_client(client):
    bad = await client.post("/orders", data={"title": "", "started_at": "2026-11-01"})
    assert bad.status_code == 422
    await client.post("/clients", data={"name": "Кафе «Север»"})
    await client.post("/orders", data=BASE | {"client_id": "1"})
    assert "Кафе «Север»" in (await client.get("/orders")).text
    assert (await client.get("/orders/99")).status_code == 404
