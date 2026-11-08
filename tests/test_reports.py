from datetime import date, timedelta

NB = "\u202f"
TODAY = date.today()


def iso(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


async def test_settings(client):
    page = await client.get("/settings")
    assert 'value="50"' in page.text and 'value="14"' in page.text
    for bad in ({"default_share_percent": "101", "payment_due_days": "14"},
                {"default_share_percent": "50", "payment_due_days": "-1"},
                {"default_share_percent": "x", "payment_due_days": "14"}):
        assert (await client.post("/settings", data=bad)).status_code == 422
    r = await client.post("/settings", data={"default_share_percent": "60", "payment_due_days": "30"})
    assert r.status_code == 303
    assert 'value="60"' in (await client.get("/settings")).text
    await client.post("/orders", data={"title": "Новый", "started_at": iso(0)})
    assert 'name="my_share_percent" min="0" max="100" step="1" value="60"' in (await client.get("/orders/1")).text


async def test_overdue(client):
    base = {"started_at": iso(40), "my_share_percent": "50"}
    await client.post("/orders", data={"title": "Старый", "started_at": iso(40)})
    await client.post("/orders", data={"title": "Свежий", "started_at": iso(40)})
    await client.post("/orders", data={"title": "В работе", "started_at": iso(40)})
    await client.post("/orders/1", data=base | {"title": "Старый", "completed_at": iso(20)})
    await client.post("/orders/2", data=base | {"title": "Свежий", "completed_at": iso(3)})

    assert "Просрочен на 6 дн." in (await client.get("/orders")).text  # 20 - 14
    assert "оплата просрочена на 6 дн." in (await client.get("/orders/1")).text
    assert "просрочена" not in (await client.get("/orders/2")).text
    late = (await client.get("/orders?status=overdue")).text
    assert "Старый" in late and "Свежий" not in late and "В работе" not in late

    await client.post("/settings", data={"default_share_percent": "50", "payment_due_days": "30"})
    assert "Просрочен на" not in (await client.get("/orders")).text  # срок из настроек

    await client.post("/settings", data={"default_share_percent": "50", "payment_due_days": "14"})
    await client.post("/orders/1", data=base | {"title": "Старый", "completed_at": iso(20),
                                                "paid_at": iso(1)})
    assert "Просрочен на" not in (await client.get("/orders")).text  # оплаченный не просрочен


async def test_reports(client):
    empty = await client.get("/reports")
    assert empty.status_code == 200 and "Просроченных заказов нет" in empty.text

    await client.post("/clients", data={"name": "Кафе «Север»"})
    await client.post("/catalog/services", data={"name": "Диагностика", "base_price": "1500"})
    await client.post("/catalog/equipment", data={"manufacturer": "Unox", "model": "XEVC"})
    await client.post("/orders", data={"title": "Оплаченный", "started_at": iso(20), "client_id": "1"})
    await client.post("/orders/1/equipment", data={"equipment_model_id": "1"})
    await client.post("/orders/1/services", data={"service_id": "1", "quantity": "2"})
    await client.post("/orders/1/materials", data={
        "name": "Тэн", "quantity": "2", "customer_price": "1000", "purchase_price": "800"})
    await client.post("/orders/1/expenses", data={"category": "транспорт", "amount": "350"})
    await client.post("/orders/1", data={"title": "Оплаченный", "started_at": iso(20), "client_id": "1",
                                         "my_share_percent": "50", "completed_at": iso(7),
                                         "paid_at": iso(0)})  # прибыль 1350, оплата за 7 дней
    await client.post("/orders", data={"title": "Должник", "started_at": iso(60)})
    await client.post("/orders/2/services", data={"service_id": "1"})
    await client.post("/orders/2", data={"title": "Должник", "started_at": iso(60),
                                         "my_share_percent": "50", "completed_at": iso(30)})

    r = (await client.get("/reports")).text
    assert f"1{NB}350,00" in r  # прибыль по оплаченным и по текущему месяцу
    assert f"1{NB}500,00" in r  # ждёт оплаты
    assert "7.0 дн." in r
    assert "Кафе «Север»" in r and "транспорт" in r and "Закупка материалов" in r
    assert "Unox XEVC" in r and "1 зак., 1 ед." in r
    assert "Должник" in r and "16 дн." in r  # 30 - 14
