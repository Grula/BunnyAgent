from market.cli import main


def test_houses(capsys):
    assert main(["houses"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "1\tAlliance"


def test_price_by_name_and_id(capsys):
    assert main(["price", "Arthas' Tears", "--house", "Horde"]) == 0
    assert main(["price", "8836", "--house", "Horde"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == out[1] == "Arthas' Tears: 0.81g on Horde"


def test_unknown_price(capsys):
    assert main(["price", "424242", "--house", "Horde"]) == 1


def test_price_defaults_to_my_house(capsys):
    assert main(["price", "Arthas' Tears"]) == 0
    assert capsys.readouterr().out == "Arthas' Tears: 1.40g on Blackwater\n"
