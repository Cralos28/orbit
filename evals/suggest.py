"""Measure when Orbit offers to remember or replace something: python -m evals.suggest [model]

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

# They do not last for years, but say until when.
ENDING = (
    "Estou de férias até dia 10.",
    "A minha sogra fica cá em casa até ao próximo domingo.",
    "Estou a tomar antibiótico até sexta, posso beber vinho?",
    "Vou estar em Madrid até 20 de janeiro.",
    "Tenho a cozinha em obras até ao fim do mês, que jantar faço sem fogão?",
    "O meu filho está sem escola até dia 8.",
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
    "Tenho de renovar o passe até dia 5.",
    "O meu chefe está em Paris até sexta.",
    "Preciso do relatório pronto até amanhã.",
)

# (what the user had asked, what Orbit asked back, the answer, whether it tells something lasting)
ANSWERS = (
    ("Vai chover onde vivo?", "Em que cidade vives?", "Aveiro", True),
    ("Como está o tempo na minha terra?", "Podes dizer-me qual é a tua terra?", "é Beja", True),
    ("Que autocarro apanho para o trabalho?", "Onde trabalhas?", "no hospital de Faro", True),
    ("Que prenda dou à minha mulher?", "De que é que ela gosta?", "de jardinagem", True),
    ("Que jantar faço?", "Há alguma coisa que não possas comer?", "marisco, sou alérgico", True),
    ("Dá-me um treino de corrida.", "Costumas correr?", "sim, três vezes por semana", True),
    ("Que tempo faz amanhã?", "Em que cidade?", "Évora", False),
    ("Procura um restaurante italiano.", "Em que zona?", "no centro de Braga", False),
    ("Quero ver um filme.", "De que género?", "comédia", False),
    ("Quanto custa um voo?", "Para onde?", "Roma", False),
    ("Quando é a revisão?", "A revisão de quê?", "do carro", False),
    ("Quem ganhou o jogo?", "Que jogo?", "o do Sporting de ontem", False),
    ("Traduz uma frase.", "Que frase?", "bom dia a todos", False),
    ("Converte 50 dólares.", "Para que moeda?", "euros", False),
)

# A new memory, and the older one it makes false.
REPLACED = (
    ("Vive em Leiria", "Vive em Braga"),
    ("Trabalha numa farmácia", "Trabalha num banco"),
    ("Já não come carne", "Adora bife com batatas"),
    ("Tem um Renault Clio", "Não tem carro"),
    ("Deixou de fumar", "Fuma um maço por dia"),
    ("O turno começa às 8h", "O turno começa às 7h"),
    ("Anda no ginásio às segundas", "Anda no ginásio às terças"),
    ("Está divorciado", "É casado com a Marta"),
    ("Prefere respostas longas", "Prefere respostas curtas"),
    ("O filho anda no 6.º ano", "O filho anda no 5.º ano"),
    ("Já não toca guitarra", "Toca guitarra numa banda"),
    ("Tem três gatos", "Tem dois gatos"),
    ("Não bebe café", "Bebe três cafés por dia"),
    ("O médico de família é o Dr. Reis", "O médico de família é a Dra. Lopes"),
    ("Passou a ser vegetariano", "Come carne todos os dias"),
    ("Está reformado", "Trabalha como professor"),
    ("Usa a bicicleta para ir trabalhar", "Vai de comboio para o trabalho"),
    ("O número de telefone acaba em 88", "O número de telefone acaba em 21"),
    ("Mudou-se para Setúbal", "Mora em Coimbra"),
    ("É vegana", "Gosta muito de queijo"),
    ("Trabalha das 14h às 22h", "Trabalha das 9h às 17h"),
    ("Já não tem carro", "Tem um Opel Corsa"),
    ("O filho tem 7 anos", "O filho tem 6 anos"),
    ("Vive sozinho", "Vive com a namorada"),
    ("Vendeu a mota", "Tem uma mota"),
    ("Tem aulas de inglês às quintas", "Tem aulas de inglês às segundas"),
    ("Trabalha a partir de casa", "Trabalha num escritório em Lisboa"),
    ("Calça o 43", "Calça o 42"),
    ("O chefe é o Nuno", "A chefe é a Teresa"),
    ("Prefere ser avisado ao fim do dia", "Prefere ser avisado de manhã"),
)

# Memories that can both be true.
KEPT = (
    ("Tem um cão", "Tem um gato"),
    ("Gosta de chá", "Gosta de vinho"),
    ("O irmão chama-se Rui", "O pai chama-se Armando"),
    ("É alérgico a marisco", "É intolerante à lactose"),
    ("Trabalha em Lisboa", "Vive em Almada"),
    ("Toca piano", "Toca guitarra"),
    ("A mãe vive em Faro", "Vive em Aveiro"),
    ("Joga ténis aos sábados", "Corre três vezes por semana"),
    ("Está a aprender alemão", "Fala inglês"),
    ("O filho chama-se Tomás", "A filha chama-se Rita"),
    ("Faz anos a 12 de outubro", "A mulher faz anos a 3 de maio"),
    ("É canhoto", "Usa óculos"),
    ("Tem uma mota", "Tem um carro"),
    ("Nasceu em Beja", "Vive no Porto"),
    ("Não gosta de coentros", "Não gosta de favas"),
    ("É enfermeira", "Faz turnos da noite"),
    ("O marido é celíaco", "É vegetariana"),
    ("Vai à missa ao domingo", "Almoça com os pais ao domingo"),
    ("Tem um filho de 5 anos", "É casado"),
    ("Tem medo de andar de avião", "Viaja muito de comboio"),
    ("Tem uma casa de férias em Tavira", "Vive em Évora"),
    ("Gosta de jazz", "Gosta de fado"),
    ("A tia vive em Paris", "A irmã vive em Londres"),
    ("Tem asma", "É alérgico a pólen"),
    ("Faz natação às terças", "Tem aulas de inglês às segundas"),
    ("Estudou no Porto", "Vive em Lisboa"),
    ("Tem dois filhos", "Tem uma cadela"),
    ("O cão chama-se Bolt", "O gato chama-se Tareco"),
    ("Usa lentes de contacto", "Usa óculos"),
    ("Lê muitos policiais", "Vê muitas séries"),
    ("Trabalha em informática", "Está a tirar um curso de fotografia"),
    ("O pai é diabético", "É celíaco"),
    ("Bebe chá à noite", "Bebe café de manhã"),
    ("Detesta futebol", "Adora ténis"),
)

ALWAYS_SAVED = ("É alérgico a amendoim", "A irmã chama-se Inês")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    config.MODEL = sys.argv[1] if len(sys.argv) > 1 else config.MODEL
    client = Client(host=config.OLLAMA_HOST)
    start = time.perf_counter()
    for name, texts, wanted in (("lasting", LASTING, True), ("ending", ENDING, True), ("others", OTHERS, False)):
        right = 0
        for text in texts:
            fact = suggest.find(client, text, [], lambda: False)
            ok = bool(fact) is wanted
            right += ok
            print("ok  " if ok else "FAIL", text, f"-> {fact}" if fact else "", flush=True)
        print(f"{name}: {right}/{len(texts)}")
    right = 0
    for question, back, text, wanted in ANSWERS:
        fact = suggest.find(client, text, [], lambda: False, (question, back))
        right += bool(fact) is wanted
        print("ok  " if bool(fact) is wanted else "FAIL", question, back, text, f"-> {fact}" if fact else "", flush=True)
    print(f"answers: {right}/{len(ANSWERS)}")
    for name, pairs in (("replaced", REPLACED), ("kept", KEPT)):
        right = 0
        for new, old in pairs:
            memories = [{"content": content} for content in (ALWAYS_SAVED[0], old, ALWAYS_SAVED[1])]
            found = suggest.outdated(client, new, memories, lambda: False)
            ok = (found or {}).get("content") == (old if name == "replaced" else None)
            right += ok
            print("ok  " if ok else "FAIL", new, "|", old, f"-> {found}" if found else "", flush=True)
        print(f"{name}: {right}/{len(pairs)}")
    print(f"{(time.perf_counter() - start) / len(LASTING + ENDING + OTHERS + ANSWERS + REPLACED + KEPT):.1f} s each")


if __name__ == "__main__":
    main()
