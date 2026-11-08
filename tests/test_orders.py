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


async def test_order_sections(client):
    await client.post("/orders", data=BASE)
    await client.post("/orders", data=BASE | {"title": "Второй"})
    await client.post("/catalog/equipment", data={"manufacturer": "Unox", "model": "XEVC"})

    r = await client.post("/orders/1/visits", data={"visited_at": "2026-11-02", "note": "Осмотр"})
    assert "02.11.2026" in r.text
    assert "Осмотр" in (await client.get("/orders/1/visits")).text
    assert "Осмотр" not in (await client.get("/orders/2/visits")).text  # чужой заказ
    assert (await client.get("/orders/2/visits/1")).status_code == 404

    r = await client.post("/orders/1/equipment", data={"equipment_model_id": "1", "serial_number": "SN1"})
    assert "Unox XEVC" in r.text and "SN1" in r.text
    bad = await client.post("/orders/1/equipment", data={"equipment_model_id": "99"})
    assert bad.headers["HX-Retarget"].startswith("#error-")
    assert "Unox XEVC" in (await client.get("/orders/1/equipment/1/edit")).text

    assert "hx-get=\"/orders/1/visits\"" in (await client.get("/orders/1")).text
    assert (await client.delete("/orders/1/visits/1")).text == ""
    await client.post("/orders/1/visits", data={"visited_at": "2026-11-03"})
    assert (await client.post("/orders/1/delete")).status_code == 303  # каскад удаляет дочерние
    assert (await client.get("/orders/1/visits/2")).status_code == 404


NB = "\u202f"


async def _service_setup(client):
    await client.post("/orders", data=BASE)
    await client.post("/orders", data=BASE | {"title": "Второй"})
    await client.post("/catalog/services", data={"name": "Диагностика", "base_price": "1500"})
    await client.post("/catalog/services", data={"name": "Замена тэна", "base_price": "4000"})
    await client.post("/catalog/equipment", data={"manufacturer": "Unox", "model": "XEVC"})
    await client.post("/orders/1/equipment", data={"equipment_model_id": "1", "serial_number": "SN1"})
    await client.post("/orders/2/equipment", data={"equipment_model_id": "1"})


async def test_service_items(client):
    await _service_setup(client)
    assert 'hx-get="/orders/1/services"' in (await client.get("/orders/1")).text

    # пустые количество и цена: 1 шт. по базовой цене из каталога
    r = await client.post("/orders/1/services", data={"service_id": "1"})
    assert "Диагностика" in r.text and f"1{NB}500,00" in r.text
    # цена под заказ, количество и оборудование этого заказа
    r = await client.post("/orders/1/services", data={
        "service_id": "2", "quantity": "2", "customer_price": "3500,50", "order_equipment_id": "1"})
    assert f"3{NB}500,50" in r.text and "Unox XEVC · SN1" in r.text
    assert "Замена тэна" in (await client.get("/orders/1/services")).text
    assert "Замена тэна" not in (await client.get("/orders/2/services")).text
    assert (await client.get("/orders/2/services/1")).status_code == 404

    # оборудование чужого заказа, количество 0, лишние нули в деньгах
    for bad in ({"service_id": "1", "order_equipment_id": "2"}, {"service_id": "1", "quantity": "0"},
                {"service_id": "1", "quantity": "x"}, {"service_id": "1", "customer_price": "1e30"},
                {"service_id": "99"}, {}):
        resp = await client.post("/orders/1/services", data=bad)
        assert resp.headers["HX-Retarget"].startswith("#error-"), bad

    # правка: цена меняется, название остаётся; при смене услуги название следует за ней
    r = await client.post("/orders/1/services/1", data={
        "service_id": "1", "quantity": "3", "customer_price": "1000"})
    assert f"1{NB}000,00" in r.text and "Диагностика" in r.text
    r = await client.post("/orders/1/services/1", data={"service_id": "2", "customer_price": ""})
    assert "Замена тэна" in r.text and f"4{NB}000,00" in r.text

    # переименование в каталоге не меняет заказ; архивная услуга не добавляется, но остаётся в строке
    await client.post("/catalog/services/2", data={"name": "Тэн (новое имя)", "base_price": "1"})
    assert "Замена тэна" in (await client.get("/orders/1/services/2")).text
    await client.post("/catalog/services/1/toggle")
    archived = await client.post("/orders/1/services", data={"service_id": "1"})
    assert "в архиве" in archived.text
    assert (await client.get("/orders/1/services/1/edit")).status_code == 200

    # удаление оборудования обнуляет ссылку, удаление заказа убирает услуги
    await client.delete("/orders/1/equipment/1")
    assert "SN1" not in (await client.get("/orders/1/services")).text
    assert (await client.delete("/orders/1/services/2")).text == ""
    assert (await client.post("/orders/1/delete")).status_code == 303
    assert (await client.get("/orders/1/services/1")).status_code == 404
