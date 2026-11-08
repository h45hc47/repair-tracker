from app.modules.finance.calc import MaterialLine, ServiceLine, calc_order


def test_calc_order_basic():
    t = calc_order(
        services=[ServiceLine(10_000), ServiceLine(2_500, 2)],
        materials=[MaterialLine(customer_price=3_000, purchase_price=2_000, quantity=2)],
        expenses=[500, 300],
        share_percent=50,
    )
    assert t.customer_total == 21_000
    assert t.my_services == 7_500
    assert t.my_materials == 1_000
    assert t.expenses == 800
    assert t.net_profit == 7_700


def test_calc_order_empty():
    assert calc_order([], [], [], 50).net_profit == 0
