"""Terminal interface."""

from ollama import Client, ResponseError

from orbit import config, db
from orbit.agent import ask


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
        except ConnectionError:
            print("Não consigo ligar ao Ollama. Confirma que está aberto.\n")
        except ResponseError as error:
            print(f"Erro do Ollama: {error.error}\n")

    conn.close()


if __name__ == "__main__":
    main()
