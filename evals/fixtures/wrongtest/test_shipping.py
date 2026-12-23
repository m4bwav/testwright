from shipping import shipping


def test_small_order_pays():
    assert shipping(4999) == 495


def test_order_of_fifty():
    assert shipping(5000) == 495


def test_express_on_a_free_order():
    assert shipping(5000, express=True) == 600
