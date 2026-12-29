"""Terminal interface."""

from datetime import datetime

from ollama import Client, ResponseError

from orbit import config, db, suggest, tools
from orbit.agent import Interface, ask, explain_error


class Terminal(Interface):
    def confirm(self, question):
        """Ask before deleting. Anything other than a clear yes means no."""
        print(question)
        try:
            answer = input("Escreve 'sim' para confirmar: ")
        except (KeyboardInterrupt, EOFError):
            print()
            return False
        return answer.strip().lower() == "sim"

    def show_action(self, card):
        print(f"[{card['label']}] {card['text']}")
        for link in card.get("links", []):
            print(f"  {link['title']}: {link['url']}")

    def show_text(self, piece):
        print(piece, end="", flush=True)


def show_alerts(conn, shown):
    """Print each due task once. They stay pending on the web page."""
    for task in db.due_alerts(conn, datetime.now(), config.REMINDER_TIME):
        if task["id"] not in shown:
            shown.add(task["id"])
            print(f"Lembrete: {task['title']}\n")


def offer_to_replace(client, conn, before, interface):
    """When a memory was just saved, ask about an older one that is no longer true."""
    for new in db.list_memories(conn):
        if new in before:
            continue
        old = suggest.outdated(client, new["content"], before, lambda: False)
        if old and interface.confirm(f"Troco '{old['content']}' por '{new['content']}'?"):
            tools.run(conn, "delete_memories", {"memory_ids": [old["id"]]}, lambda question: True)
            print("Troquei.\n")


def main():
    client = Client(host=config.OLLAMA_HOST)
    conn = db.connect(config.DB_PATH)
    print("Orbit pronto. Escreve 'sair' para terminar.\n")

    shown = set()
    while True:
        show_alerts(conn, shown)
        try:
            text = input("Tu: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nAté já!")
            break

        if text.lower() == "sair":
            print("Até já!")
            break
        if not text:
            continue

        try:
            print("Orbit: ", end="", flush=True)
            before = db.list_memories(conn)
            ask(client, conn, text, Terminal())
            print("\n")
            offer_to_replace(client, conn, before, Terminal())
        except (ConnectionError, ResponseError) as error:
            print(f"{explain_error(error)}\n")
        except KeyboardInterrupt:
            print("\nParei. O que já estava feito mantém-se.\n")

    conn.close()


if __name__ == "__main__":
    main()
