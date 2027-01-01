import json
from types import SimpleNamespace

import pytest

from evals import recall
from orbit import agent, context, db, network, passing

WEATHER = {"get_weather"}


@pytest.mark.parametrize(
    "question, answer, used",
    [
        ("Olá", "Olá, Carlos. Como posso ajudar-te?", set()),
        ("Ok, obrigado!", "De nada.", set()),
        ("Desliga a luz do meu quarto", "Está desligada.", {"control_home"}),
        ("E amanhã?", "Amanhã chove.", WEATHER),
        ("que dia é hoje?", "Hoje é sexta-feira.", set()),
        ("o que consegues fazer?", "Posso fazer contas.", set()),
        ("Que dispositivos tens?", "Tens uma luz.", {"see_home"}),
        ("Quem ganhou o jogo de ontem?", "Não consigo saber isso.", set()),
        ("Procura o horário", "Não encontrei o horário.", {"web_search"}),
    ],
)
def test_what_is_of_no_use_later(question, answer, used):
    assert passing.is_passing(question, answer, used)


@pytest.mark.parametrize(
    "question, answer, used",
    [
        ("Sou alérgico a marisco, que tempo faz amanhã?", "Amanhã chove.", WEATHER),
        ("Estou em Lagos. Desliga a luz", "Está desligada.", {"control_home"}),
        ("Comprei uma mota", "Não posso ver a mota, mas parabéns.", set()),
        ("Quem foi Camões?", "Um poeta.", set()),
        ("Quando joga o Benfica?", "No domingo.", {"web_search"}),
        ("Lembra-te que o João faz anos em maio", "Guardado.", {"save_memory"}),
        ("O que podes dizer-me sobre Camões?", "Foi um poeta.", set()),
    ],
)
def test_what_may_be_of_use_later(question, answer, used):
    assert not passing.is_passing(question, answer, used)


def test_the_answer_to_a_question_of_orbit_is_kept():
    assert not passing.is_passing("Braga", "Em Braga chove.", WEATHER, "Em que cidade vives?")
    assert passing.is_passing("E amanhã?", "Chove.", WEATHER, "Em Braga chove. Queres saber mais alguma coisa?")


def test_no_useful_conversation_of_the_evaluation_is_left_out():
    lines = [line.split(" | ") for line in (*recall.EXCHANGES, *recall.NAMED, *recall.TOLD)]
    assert [q for q, a in lines if passing.is_passing(q, a, set())] == []


def test_passing_exchanges_stay_only_in_the_conversation(conn):
    db.save_exchange(conn, "Fui ao mecânico", "Certo.")
    db.mark_passing(conn, [db.save_exchange(conn, "Liga a luz da garagem", "Está ligada.")])
    assert len(db.recent_messages(conn, 10, 10)) == 4
    assert context.search(conn, "garagem", skip=0) == []
    assert context.search(conn, "mecânico", skip=0) == [1]
    assert [point["id"] for point in network.build(conn, "2026-12-28")["points"]] == [1]
    # When a memory is deleted, they are still found and hidden.
    assert context.exchanges_about(conn, "Tem uma garagem") == {3}


def test_the_agent_marks_them(conn):
    def say(text, answer):
        steps = [json.dumps({"tool": "reply"}), answer]

        class Client:
            def chat(self, **request):
                yield SimpleNamespace(message=SimpleNamespace(content=steps.pop(0)))

        agent.ask(Client(), conn, text, agent.Interface())

    say("Olá", "Olá, Carlos.")
    say("Quem foi Camões?", "Um poeta.")
    assert [row[2] for row in db.recent_exchanges(conn, 9)] == ["Quem foi Camões?"]


def test_old_conversations_are_sorted_once(conn):
    def save(question, answer, when, tool=None):
        if tool:
            conn.execute("INSERT INTO actions VALUES (NULL, ?, '{}', 'ok', ?)", (tool, when))
        exchange = db.save_exchange(conn, question, answer)
        conn.execute("UPDATE messages SET created_at = ? WHERE id >= ?", (when, exchange))

    save("Olá", "Olá!", "2026-12-30 10:00:00")
    save("Vai chover onde moro?", "Em que cidade vives?", "2026-12-30 10:01:00")
    save("Braga", "Em Braga chove.", "2026-12-30 10:02:00", "get_weather")
    save("E amanhã?", "Também.", "2026-12-30 10:03:00", "get_weather")
    save("Quem foi Camões?", "Um poeta.", "2026-12-30 10:04:00")
    db.save_vectors(conn, "small", [(1, b"")])
    passing.sort_old(conn)
    left = ["Vai chover onde moro?", "Braga", "Quem foi Camões?"]
    assert [row[2] for row in db.recent_exchanges(conn, 9)] == left
    assert list(db.vectors(conn, "small", 0)) == []  # Made again, to find the repeated ones.

    db.save_exchange(conn, "Olá", "Olá!")
    passing.sort_old(conn)
    assert len(db.recent_exchanges(conn, 9)) == 4


@pytest.mark.parametrize(
    "text",
    ["O que te lembras de mim?", "o que sabes sobre mimm", "que informações tens?", "Que memórias tens minhas?", "Quem sou eu?",
     "Diz-me o que sabes sobre mmim então"],
)
def test_without_memories_orbit_says_how_to_teach_it(conn, text):
    said = []

    class Page(agent.Interface):
        def show_text(self, piece):
            said.append(piece)

    assert agent.ask(None, conn, text, Page()) == agent.NOTHING_KNOWN  # The model is not needed.
    assert said == [agent.NOTHING_KNOWN]
    assert db.recent_exchanges(conn, 9) == []


@pytest.mark.parametrize("text", [
    "O que sabes sobre o meu carro?", "O que sabes sobre Camões?", "Que livros tens?", "Gosta de mim?",
    "O que tens hoje para mim?", "Esquece o que sabes sobre mim",
])
def test_other_questions_go_to_the_model(text):
    assert not passing.asks_about_user(text)


def test_the_code_tells_what_orbit_knows(conn):
    uses = []

    class Page(agent.Interface):
        def show_text(self, piece):
            pass

        def show_use(self, capability, ids):
            uses.append((capability, ids))

    for content in ("Chama-se Rui", "Tem um gato."):
        db.save_memory(conn, content)
    ids = [memory["id"] for memory in db.list_memories(conn)]
    answer = agent.ask(None, conn, "O que sabes sobre mim?", Page())
    assert answer == "O que guardei sobre ti:\n- Chama-se Rui.\n- Tem um gato."
    assert uses == [("memories", ids)]


@pytest.mark.parametrize(
    "text, passes",
    [
        ("Sou de que clube?", True),
        ("Onde é que eu moro?", True),
        ("Em que cidade vivo?", True),
        ("Sou diabético posso comer uvas?", False),
        ("Onde moro há bons restaurantes?", False),
    ],
)
def test_asking_for_a_fact_of_the_user_is_passing(text, passes):
    assert passing.is_passing(text, "Uma resposta.", set()) is passes
    assert passing.is_passing(text, "Uma resposta.", {"list_memories"}) is passes


def test_old_conversations_are_read_once_with_what_came_before(conn):
    for question, answer in (("Olá", "Olá!"), ("Vai chover onde moro?", "Em que cidade vives?"), ("Braga", "Chove.")):
        db.save_exchange(conn, question, answer)
    passing.sort_old(conn)
    assert db.next_unread(conn, 10) == (3, "Vai chover onde moro?", ["Olá", "Olá!"])
    db.mark_read(conn, 3)
    assert db.next_unread(conn, 10) == (5, "Braga", ["Vai chover onde moro?", "Em que cidade vives?"])
    db.hide_exchanges(conn, [5])  # Forgotten by the user.
    assert db.next_unread(conn, 10) is None


def test_what_was_said_after_a_pause_is_read_alone(conn):
    db.save_exchange(conn, "Vai chover onde moro?", "Em que cidade vives?")
    conn.execute("UPDATE messages SET created_at = '2026-12-30 10:00:00'")
    db.save_exchange(conn, "Gosto de Braga", "Que bom.")
    passing.sort_old(conn)
    db.mark_read(conn, 1)
    assert db.next_unread(conn, 10) == (3, "Gosto de Braga", None)
