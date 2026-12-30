import pytest

from orbit.speech import Sentences, speakable


def test_sentences_come_as_soon_as_they_are_complete():
    sentences = Sentences()
    assert sentences.add("O Dr. Silva lig") == []
    assert sentences.add("ou. Cus") == ["O Dr. Silva ligou."]
    assert sentences.add("ta 19.90 euros! ") == []
    assert sentences.add("Boa?\n1. Um\n") == ["Custa 19.90 euros!", "Boa?", "1. Um"]
    assert sentences.finish() == []
    assert sentences.add("Fim") == []
    assert sentences.finish() == ["Fim"]
    assert sentences.finish() == []


@pytest.mark.parametrize("written, spoken", [
    ("São 15:07.", "São 15 e 7."),
    ("Às 9h00 e às 18h", "Às 9 horas e às 18 horas"),
    ("Às 1:00", "Às uma hora"),
    ("Estão -3 °C, ou 1°", "Estão menos 3 graus, ou um grau"),
    ("Custa 19,90 €, 1 € ou 0,50 €", "Custa 19 euros e 90, um euro ou 50 cêntimos"),
    ("€20", "20 euros"),
    ("Dia 12/01/2027", "Dia 12 de janeiro de 2027"),
    ("Em 2026-12-31", "Em 31 de dezembro de 2026"),
    ("Há 10 000 ou 1.234.567 pessoas", "Há 10000 ou 1234567 pessoas"),
    ("Vento a 20 km/h", "Vento a 20 quilómetros por hora"),
    ("**Olá** 😀, vê [isto](https://a.pt/b)", "Olá , vê isto"),
    ("1. Primeiro\n2. Segundo", "Primeiro Segundo"),
    ("Guarda-chuva e 3.5", "Guarda-chuva e 3,5"),
])
def test_text_is_written_the_way_it_is_read(written, spoken):
    assert speakable(written) == spoken
