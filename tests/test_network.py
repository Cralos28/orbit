from orbit import db, network


def labels(built):
    return [[built["points"][n]["label"] for n in link] for link in built["links"]]


def test_points_are_what_is_saved(conn):
    db.save_memory(conn, "Gosta de chá")
    db.save_exchange(conn, "Olá  Orbit", "Olá!")
    assert network.build(conn, "2026-12-28")["points"] == [
        {"kind": "memories", "id": 1, "label": "Gosta de chá", "words": 3},
        {"kind": "conversations", "id": 1, "label": "Olá Orbit", "words": 3},
    ]


def test_links_join_shared_words_and_talks_in_a_row(conn):
    db.save_memory(conn, "Marcou uma consulta")
    db.save_memory(conn, "Tem consultas em Braga")
    db.save_memory(conn, "Gosta de pregos")
    db.save_exchange(conn, "Olá", "Olá!")
    db.save_exchange(conn, "Está sol", "Pois está.")
    assert labels(network.build(conn, "2026-12-28")) == [
        ["Marcou uma consulta", "Tem consultas em Braga"],
        ["Olá", "Está sol"],
    ]


def test_hidden_conversations_stay_without_their_text(conn):
    db.save_exchange(conn, "Uma conversa antiga", "Certo.")
    db.hide_exchanges(conn, [db.save_exchange(conn, "Sou alérgico", "Certo.")])
    built = network.build(conn, "2026-12-28")
    assert built["points"][1] == {"kind": "conversations", "id": 3, "label": network.HIDDEN, "words": 3}
    assert "alérgico" not in str(built)
    assert built["links"] == [(0, 1)]  # They followed each other.

    db.save_memory(conn, "Tem uma conversa")
    assert (0, 2) not in network.build(conn, "2026-12-28")["links"]


def test_size_is_limited(conn):
    for n in range(network.MAX_POINTS + 5):
        db.save_exchange(conn, f"consulta {n} " + "x" * 100, "Certo.")
    built = network.build(conn, "2026-12-28")
    assert len(built["points"]) == network.MAX_POINTS
    assert built["points"][-1]["id"] == 2 * (network.MAX_POINTS + 5) - 1
    assert all(len(point["label"]) <= network.MAX_LABEL for point in built["points"])
    assert len(built["links"]) < network.MAX_POINTS * (network.MAX_LINKS / 2 + 1)
