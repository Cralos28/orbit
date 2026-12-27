import os

from dotenv import load_dotenv
from ollama import Client, ResponseError

load_dotenv()

MODEL = os.getenv("MODEL", "qwen3.5:9b")
client = Client(host=os.getenv("OLLAMA_HOST", "http://localhost:11434"))

SYSTEM = "És o Orbit, um assistente pessoal. Responde em português europeu, de forma breve."
historico = [{"role": "system", "content": SYSTEM}]

print("Orbit pronto. Escreve 'sair' para terminar.\n")

while True:
    try:
        texto = input("Tu: ").strip()
    except (KeyboardInterrupt, EOFError):
        print("\nAté já!")
        break

    if texto.lower() == "sair":
        print("Até já!")
        break
    if not texto:
        continue

    historico.append({"role": "user", "content": texto})

    try:
        resposta = client.chat(model=MODEL, messages=historico, think=False)
    except ConnectionError:
        print("Não consigo ligar ao Ollama. Confirma que está aberto.\n")
        historico.pop()
        continue
    except ResponseError as erro:
        print(f"Erro do Ollama: {erro.error}\n")
        historico.pop()
        continue

    conteudo = resposta.message.content
    print(f"Orbit: {conteudo}\n")
    historico.append({"role": "assistant", "content": conteudo})