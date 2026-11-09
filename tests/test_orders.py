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
    assert f"3{NB}500,50" not in (await client.get("/orders/2/services")).text  # строка только в заказе 1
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


async def test_materials_and_expenses(client):
    await client.post("/orders", data=BASE)
    await client.post("/orders", data=BASE | {"title": "Второй"})
    page = (await client.get("/orders/1")).text
    assert 'hx-get="/orders/1/materials"' in page and 'hx-get="/orders/1/expenses"' in page

    r = await client.post("/orders/1/materials", data={
        "name": "Тэн 3 кВт", "quantity": "2", "customer_price": "1000", "purchase_price": "800,50"})
    assert "Тэн 3 кВт" in r.text and f"1{NB}000,00" in r.text and "800,50" in r.text
    for bad in ({"name": "Тэн", "quantity": "1", "customer_price": "1"},  # нет закупки
                {"name": "Тэн", "quantity": "0", "customer_price": "1", "purchase_price": "1"},
                {"name": "", "quantity": "1", "customer_price": "1", "purchase_price": "1"}):
        assert (await client.post("/orders/1/materials", data=bad)).headers["HX-Retarget"]
    r = await client.post("/orders/1/materials/1", data={
        "name": "Тэн 3 кВт", "quantity": "3", "customer_price": "1200", "purchase_price": "800"})
    assert f"1{NB}200,00" in r.text
    assert (await client.get("/orders/2/materials/1")).status_code == 404

    r = await client.post("/orders/1/expenses", data={
        "category": "Транспорт", "amount": "350", "spent_at": "2026-11-02"})
    assert "Транспорт" in r.text and "02.11.2026" in r.text
    r = await client.post("/orders/1/expenses", data={"category": "Парковка", "amount": "100"})
    assert "Парковка" in r.text  # дата необязательна
    assert (await client.post("/orders/1/expenses", data={"category": "Прочее", "amount": "-1"})).headers["HX-Retarget"]
    assert "<td>Парковка</td>" not in (await client.get("/orders/2/expenses")).text

    assert (await client.delete("/orders/1/expenses/1")).text == ""
    assert (await client.post("/orders/1/delete")).status_code == 303
    assert (await client.get("/orders/1/materials/1")).status_code == 404
    assert (await client.get("/orders/1/expenses/2")).status_code == 404


async def test_visit_times(client):
    await client.post("/orders", data=BASE)
    r = await client.post("/orders/1/visits", data={
        "visited_at": "2026-11-02", "arrived_at": "09:30", "left_at": "11:15"})
    assert "09:30" in r.text and "11:15" in r.text
    r = await client.post("/orders/1/visits", data={"visited_at": "2026-11-03", "arrived_at": "10:00"})
    assert "10:00" in r.text  # уход можно не указывать
    for bad in ({"left_at": "09:00", "arrived_at": "09:00"}, {"left_at": "08:00", "arrived_at": "09:00"},
                {"arrived_at": "25:99"}):
        resp = await client.post("/orders/1/visits", data={"visited_at": "2026-11-04"} | bad)
        assert resp.headers["HX-Retarget"].startswith("#error-"), bad
    edit = await client.get("/orders/1/visits/1/edit")
    assert 'type="time"' in edit.text and 'value="09:30"' in edit.text
    r = await client.post("/orders/1/visits/1", data={
        "visited_at": "2026-11-02", "arrived_at": "09:30", "left_at": "12:00"})
    assert "12:00" in r.text


async def test_order_totals(client):
    await client.post("/orders", data=BASE)  # доля 50% из настроек
    await client.post("/catalog/services", data={"name": "Диагностика", "base_price": "1500"})
    assert "0,00" in (await client.get("/orders/1/totals")).text

    r = await client.post("/orders/1/services", data={"service_id": "1", "quantity": "2"})
    assert r.headers["HX-Trigger"] == "totals-changed"
    assert f"3{NB}000,00" in r.text  # колонка «Сумма» строки
    r = await client.post("/orders/1/materials", data={
        "name": "Тэн", "quantity": "2", "customer_price": "1000", "purchase_price": "800"})
    assert r.headers["HX-Trigger"] == "totals-changed" and "400,00" in r.text  # маржа строки
    r = await client.post("/orders/1/expenses", data={"category": "Транспорт", "amount": "350"})
    assert r.headers["HX-Trigger"] == "totals-changed"

    # заказчик 3000+2000, моя доля: услуги 1500 + маржа 200, расходы 350, прибыль 1350
    totals = (await client.get("/orders/1/totals")).text
    for expected in (f"5{NB}000,00", f"1{NB}500,00", "200,00", "350,00", f"1{NB}350,00"):
        assert expected in totals, expected
    assert f"1{NB}350,00" in (await client.get("/orders/1")).text  # панель есть сразу в карточке
    assert f"1{NB}350,00" in (await client.get("/orders")).text  # и колонка прибыли в списке

    await client.post("/orders/1/expenses", data={"category": "Инструмент", "amount": "5000"})
    assert f"-3{NB}650,00" in (await client.get("/orders/1/totals")).text
    assert (await client.delete("/orders/1/expenses/2")).headers["HX-Trigger"] == "totals-changed"
    assert f"1{NB}350,00" in (await client.get("/orders/1/totals")).text

    # визиты и оборудование итоги не трогают
    r = await client.post("/orders/1/visits", data={"visited_at": "2026-11-02"})
    assert "HX-Trigger" not in r.headers
    assert (await client.get("/orders/99/totals")).status_code == 404


async def test_totals_isolated_between_orders(client):
    await client.post("/orders", data=BASE)
    await client.post("/orders", data=BASE | {"title": "Второй"})
    await client.post("/orders/1/expenses", data={"category": "Прочее", "amount": "100"})
    assert "-100,00" in (await client.get("/orders/1/totals")).text
    assert "-100,00" not in (await client.get("/orders/2/totals")).text
