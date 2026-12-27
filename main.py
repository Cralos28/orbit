"""Terminal interface."""

from ollama import Client, ResponseError

from orbit import config, db
from orbit.agent import ask, explain_error


def confirm(question):
    """Ask before deleting. Anything other than a clear yes means no."""
    print(question)
    try:
        answer = input("Escreve 'sim' para confirmar: ")
    except (KeyboardInterrupt, EOFError):
        print()
        return False
    return answer.strip().lower() == "sim"


def main():
    client = Client(host=config.OLLAMA_HOST)
    conn = db.connect(config.DB_PATH)
    print("Orbit pronto. Escreve 'sair' para terminar.\n")

    while True:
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
            print(f"Orbit: {ask(client, conn, text, confirm)}\n")
        except (ConnectionError, ResponseError) as error:
            print(f"{explain_error(error)}\n")

    conn.close()


if __name__ == "__main__":
    main()
