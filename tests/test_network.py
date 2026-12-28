from orbit import db, network


def labels(built):
    return [[built["points"][n]["label"] for n in link] for link in built["links"]]


def test_points_are_what_is_saved(conn):
    db.create_task(conn, "Pagar a luz")
    db.save_memory(conn, "Gosta de chá")
    db.save_exchange(conn, "Olá  Orbit", "Olá!")
    assert network.build(conn, "2026-12-28")["points"] == [
        {"kind": "tasks", "id": 1, "label": "Pagar a luz"},
        {"kind": "memories", "id": 1, "label": "Gosta de chá"},
        {"kind": "conversations", "id": 1, "label": "Olá Orbit"},
    ]


def test_links_join_shared_words_and_talks_in_a_row(conn):
    db.create_task(conn, "Marcar consulta")
    db.save_memory(conn, "Tem consultas em Braga")
    db.create_task(conn, "Comprar pregos")
    db.save_exchange(conn, "Olá", "Olá!")
    db.save_exchange(conn, "Está sol", "Pois está.")
    assert labels(network.build(conn, "2026-12-28")) == [
        ["Marcar consulta", "Tem consultas em Braga"],
        ["Olá", "Está sol"],
    ]


def test_forgotten_conversations_leave_the_network(conn):
    db.save_exchange(conn, "Sou alérgico", "Certo.")
    db.cut_history(conn)
    assert network.build(conn, "2026-12-28") == {"points": [], "links": []}


def test_size_is_limited(conn):
    for n in range(network.MAX_POINTS + 5):
        db.save_exchange(conn, f"consulta {n} " + "x" * 100, "Certo.")
    built = network.build(conn, "2026-12-28")
    assert len(built["points"]) == network.MAX_POINTS
    assert built["points"][-1]["id"] == 2 * (network.MAX_POINTS + 5) - 1
    assert all(len(point["label"]) <= network.MAX_LABEL for point in built["points"])
    assert len(built["links"]) < network.MAX_POINTS * (network.MAX_LINKS / 2 + 1)
