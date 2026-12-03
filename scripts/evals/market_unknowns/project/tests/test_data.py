from market.data import gold, load, my_house


def test_loads_the_houses_and_items():
    market = load()
    assert [h.name for h in market.houses] == ["Alliance", "Horde", "Blackwater", "Blackwater"]
    assert market.item_name(8836) == "Arthas' Tears"
    assert market.item_name(1) == "item 1"


def test_house_by_name_picks_the_freshest_data():
    market = load()
    assert market.house_by_name("blackwater").id == 3


def test_gold():
    assert gold(15000) == 1.5


def test_my_house_comes_from_the_profile():
    market = load()
    assert my_house(market, {"house": "Horde"}).id == 2
    assert my_house(market).name == "Blackwater"
