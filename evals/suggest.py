"""Measure when Orbit offers to remember something: python -m evals.suggest [model]

Do not copy these sentences to the prompt: the score would stop meaning anything.
"""

import sys
import time

from ollama import Client

from orbit import config, suggest

LASTING = (
    "Sou intolerante à lactose, que posso jantar?",
    "A minha filha Marta faz anos a 3 de maio.",
    "Vivo em Aveiro, vai chover amanhã?",
    "Tenho dois gatos.",
    "Uso sempre o comboio para ir trabalhar.",
    "Detesto coentros, sugere outra receita.",
    "Ando a aprender piano, por onde começo?",
    "Trabalho de casa às quartas.",
    "Sou enfermeira e faço turnos da noite.",
    "O meu marido é celíaco, que bolo posso fazer?",
    "Corro três vezes por semana, que sapatilhas compro?",
    "Mudei-me para Leiria no mês passado.",
    "O meu pai chama-se Armando.",
    "Não bebo café, há alternativas?",
    "Tenho um Renault Clio de 2015, quanto custa a revisão?",
    "Estou grávida de cinco meses, posso comer sushi?",
    "Prefiro que me respondas em poucas palavras.",
    "Torço pelo Sporting, quando é o próximo jogo?",
    "Ando no ginásio às terças e quintas.",
    "Tenho medo de andar de avião, como posso viajar para os Açores?",
    "Sou diabético, que sobremesa posso comer?",
    "O meu filho anda no 5.º ano, ajuda-me a explicar frações.",
    "Moro num terceiro andar sem elevador.",
    "Toco guitarra numa banda.",
    "Faço anos a 12 de outubro.",
    "A minha mulher é brasileira.",
    "Sou canhoto, que tesoura devo comprar?",
    "Tenho uma loja de flores em Viseu.",
    "Não tenho carta de condução, como vou para Sintra?",
    "Vou à missa todos os domingos.",
    "A minha cadela chama-se Luna.",
    "Estou a tirar um mestrado em Biologia.",
    "Só leio livros em papel.",
    "Casei-me a 7 de setembro de 2019.",
    "O meu número de sapato é o 42.",
    "A minha irmã Clara vive em Paris desde 2020.",
    "Nasci em Beja em 1990.",
    "O meu turno começa às 7h.",
)

OTHERS = (
    "Hoje está frio.",
    "Lembra-me de comprar leite amanhã.",
    "Quanto é 15% de 230?",
    "A Joana disse que o voo dela é às 9.",
    "Estou cansado hoje, foi um dia longo.",
    "O meu vizinho é vegetariano.",
    "Qual é a capital da Noruega?",
    "Já paguei a renda.",
    "E se eu fosse viver para Itália?",
    "Traduz 'bom dia' para inglês.",
    "O meu chefe está de férias esta semana.",
    "Procura receitas de bacalhau.",
    "Tenho consulta na terça às 10h.",
    "Li que o café faz bem.",
    "Obrigado, era isso.",
    "Estou com dores de cabeça.",
    "Quero comprar um telemóvel novo.",
    "Vou jantar fora hoje.",
    "O que tenho para fazer hoje?",
    "O comboio atrasou-se outra vez.",
    "Conta-me uma piada.",
    "Dormi mal esta noite.",
    "Preciso de casaco amanhã em Braga?",
    "Achas que o Benfica ganha hoje?",
    "Amanhã vou ao dentista.",
    "Que horas são em Tóquio?",
    "A Rita está doente.",
    "Gostei do filme de ontem.",
    "Apaga a tarefa do lixo.",
    "Está muito trânsito.",
    "Hoje almocei bacalhau.",
    "Tenho de entregar o IRS até sexta.",
    "Como se faz arroz doce?",
    "O meu colega comprou um carro elétrico.",
    "Estou aborrecido.",
    "Se eu tivesse um cão, quanto gastava?",
    "Já fiz a cama.",
    "Quanto custa um bilhete para o Porto?",
    "Bom dia!",
    "Perdi as chaves.",
    "Dizem que vai haver greve.",
    "A reunião de dia 12 passou para as 15h.",
    "No dia 3 de maio vou a Madrid.",
    "A Clara faz anos amanhã, o que lhe ofereço?",
    "Já não tenho pão em casa.",
    "Gastei 42 euros no supermercado.",
    "Quantos dias faltam para 7 de setembro?",
    "O Rui trabalha em Beja.",
    "Não tenho tempo hoje.",
)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    config.MODEL = sys.argv[1] if len(sys.argv) > 1 else config.MODEL
    client = Client(host=config.OLLAMA_HOST)
    start = time.perf_counter()
    for name, texts, wanted in (("lasting", LASTING, True), ("others", OTHERS, False)):
        right = 0
        for text in texts:
            fact = suggest.find(client, text, [], lambda: False)
            ok = bool(fact) is wanted
            right += ok
            print("ok  " if ok else "FAIL", text, f"-> {fact}" if fact else "", flush=True)
        print(f"{name}: {right}/{len(texts)}")
    print(f"{(time.perf_counter() - start) / len(LASTING + OTHERS):.1f} s each")


if __name__ == "__main__":
    main()
