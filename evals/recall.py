"""Measure how well old conversations are found: python -m evals.recall

It compares the search by words with the search by meaning. No answer is written, so it takes
seconds. Do not copy these sentences to the code: the score would stop meaning anything.
"""

import sys
import tempfile
from pathlib import Path

from orbit import config, context, db

# Old conversations, all made up. The questions below point at them by their first words.
EXCHANGES = """
O mecânico diz que a avaria do carro é do alternador. | Espero que se resolva depressa.
A minha chefe Teresa pediu-me um relatório até sexta. | Boa sorte com o relatório!
Fiquei no hotel Moinho em Évora e gostei muito. | Que bom! Évora é uma cidade linda.
A Inês recomendou-me o livro Os Maias. | É um clássico de Eça de Queirós. Boa leitura!
O código da porta do ginásio é 4521. | Certo.
Dói-me o joelho direito desde que corri a meia maratona. | Descansa uns dias e põe gelo. Se não passar, fala com um médico.
Comprei uma máquina de lavar da Bosch na Worten por 429 euros. | Boa compra!
O meu avô combateu em Angola nos anos sessenta. | Deve ter muitas histórias para contar.
A senha do wifi da casa da praia está num papel atrás do frigorífico. | Fica combinado.
Ontem jantámos no Solar dos Leitões e a conta foi cara demais. | Que pena. Há outros bons na Mealhada.
O Miguel vai ser pai em junho. | Que boa notícia! Parabéns ao Miguel.
Como se faz bacalhau à Brás? | Desfia o bacalhau, frita batata palha, junta cebola e ovos mexidos, e termina com salsa e azeitonas.
Reprovei no exame de condução por causa do estacionamento. | Acontece. Treina a manobra e tenta outra vez.
A vizinha do terceiro andar toca piano até à meia-noite. | Talvez possas falar com ela com calma.
Escolhi azul-petróleo para pintar a sala. | Fica bem com madeira clara.
O veterinário disse que o Tobias tem de perder dois quilos. | Menos biscoitos e mais passeios ajudam.
Estou a pensar mudar de emprego, já não aguento a consultora. | Pensa no que queres a seguir antes de sair.
Vendi a mota ao Jorge por mil euros. | Bom negócio!
A reunião de condomínio decidiu arranjar o telhado na primavera. | Convém saber já quanto te toca.
Qual é a diferença entre Python e JavaScript? | O Python é muito usado em dados e automação, e o JavaScript corre no navegador.
O meu voo para Berlim é na TAP e parte às 7h15. | Convém estares no aeroporto pelas 5h15.
A minha mãe foi operada às cataratas e correu bem. | Ainda bem! As melhoras dela.
Deixei de beber café porque me tirava o sono. | Boa decisão. Um descafeinado pode ajudar.
Plantei tomates e manjericão na varanda. | Rega ao fim do dia e dá-lhes sol.
O João deve-me quarenta euros dos bilhetes do concerto. | Podes lembrá-lo com simpatia.
A Rita faz anos em agosto e quer uma bicicleta. | É uma ótima prenda.
Parti o ecrã do telemóvel ao sair do comboio. | Que azar! Vê se o seguro cobre o arranjo.
O professor de guitarra só tem vagas à quarta-feira. | Se te der jeito, aproveita.
Ando a ver a série Chernobyl e é arrepiante. | É muito boa, e só tem cinco episódios.
A água da torneira está a sair castanha. | Deixa correr uns minutos e liga à companhia se continuar.
Inscrevi-me num curso de cerâmica em Coimbra. | Que giro! Diverte-te.
O contabilista disse que este ano vou receber 600 euros de IRS. | Ótima notícia!
Quanto tempo se coze um ovo? | Seis minutos para a gema mole e dez para ficar bem cozido.
O Pedro e a Marta separaram-se no verão. | Lamento. Deve ser difícil para os dois.
Perdi as chaves do escritório no táxi. | Liga à central de táxis, costumam guardar o que encontram.
A creche da Leonor fecha na última semana de dezembro. | Convém combinares já com quem ela fica.
Mudei a palavra-passe do banco e apontei-a no caderno verde. | Guarda bem esse caderno.
O filme de ontem no cinema foi uma seca. | Que pena, fica para a próxima.
Fui a Santiago de Compostela a pé com o meu irmão. | Que aventura!
A dermatologista receitou-me um creme para o eczema das mãos. | Usa-o como ela indicou.
O senhorio quer subir a renda para 850 euros. | Verifica se o aumento respeita o limite legal.
Encomendei uma secretária de carvalho que chega daqui a três semanas. | Vai ficar bonita no escritório.
Sabes uma anedota? | Porque é que o livro de matemática estava triste? Tinha muitos problemas.
O meu primo abriu uma padaria em Guimarães. | Tens de lá ir provar o pão!
Bati com o carro num poste ao fazer marcha-atrás. | O importante é estares bem.
Hoje o Benfica empatou e o meu pai ficou furioso. | Há jogos assim.
Dormi numa tenda no Gerês e choveu a noite toda. | Uma aventura para contar!
A nossa equipa vai usar Salesforce a partir de março. | Pode valer a pena fazeres a formação inicial.
""".strip().splitlines()

# (question, first words of the conversation with the answer)
SAME_WORDS = (
    ("O que disse o mecânico?", "O mecânico"),
    ("Qual é o código do ginásio?", "O código"),
    ("Em que hotel fiquei em Évora?", "Fiquei no hotel"),
    ("Que livro me recomendou a Inês?", "A Inês"),
    ("Onde está a senha do wifi da praia?", "A senha"),
    ("A que horas é o meu voo para Berlim?", "O meu voo"),
    ("Quanto me deve o João?", "O João"),
    ("De que cor vou pintar a sala?", "Escolhi azul"),
    ("Onde é o curso de cerâmica?", "Inscrevi-me"),
    ("Em que dia tem vagas o professor de guitarra?", "O professor"),
    ("Quanto quer o senhorio de renda?", "O senhorio"),
    ("Onde é a padaria do meu primo?", "O meu primo"),
    ("Que prenda quer a Rita?", "A Rita"),
    ("Quando chega a secretária?", "Encomendei"),
)
OTHER_WORDS = (
    ("O que é que a oficina encontrou no motor?", "O mecânico"),
    ("Em que sítio dormi no Alentejo?", "Fiquei no hotel"),
    ("Que romance me aconselharam a ler?", "A Inês"),
    ("Que lesão arranjei no desporto?", "Dói-me"),
    ("Que eletrodoméstico comprei há pouco tempo?", "Comprei uma máquina"),
    ("Alguém da minha família esteve na guerra?", "O meu avô"),
    ("Como é que ligo a internet na casa de férias?", "A senha"),
    ("Qual foi o restaurante que não valeu o dinheiro?", "Ontem jantámos"),
    ("Qual dos meus amigos está à espera de um bebé?", "O Miguel"),
    ("Já tenho a carta?", "Reprovei"),
    ("Quem faz barulho no prédio à noite?", "A vizinha"),
    ("O cão está gordo?", "O veterinário"),
    ("Porque é que ando farto do trabalho?", "Estou a pensar"),
    ("Quem ficou com a minha motorizada?", "Vendi a mota"),
    ("Que obras vai haver no edifício?", "A reunião de condomínio"),
    ("Que cirurgia fez a minha mãe?", "A minha mãe"),
    ("Porque é que larguei a cafeína?", "Deixei de beber"),
    ("Que legumes tenho a crescer em casa?", "Plantei"),
    ("O que aconteceu ao meu smartphone?", "Parti o ecrã"),
    ("Quanto me vão devolver as finanças?", "O contabilista"),
    ("Que casal amigo se divorciou?", "O Pedro"),
    ("Quando é que o infantário não abre?", "A creche"),
    ("Onde escrevi o acesso à conta bancária?", "Mudei a palavra-passe"),
    ("Que peregrinação fiz?", "Fui a Santiago"),
    ("Que pomada uso para a pele?", "A dermatologista"),
    ("Já acampei à chuva?", "Dormi numa tenda"),
    ("Que CRM vamos adotar na empresa?", "A nossa equipa"),
    ("Tive algum acidente a conduzir?", "Bati com o carro"),
)
# Nothing above answers these, so ideally nothing is found.
NO_ANSWER = (
    "Qual é a capital da Austrália?",
    "Obrigado, até amanhã!",
    "Quanto é 348 vezes 27?",
    "Que dia é no sábado?",
    "Escreve um poema sobre o mar.",
    "Quem descobriu a penicilina?",
    "Lembra-te que sou alérgico a marisco.",
    "Olá, tudo bem?",
    "Traduz 'bom dia' para japonês.",
    "Como se chama o presidente de França?",
    "Está a chover em Lisboa neste momento?",
    "Que tamanho tem a Lua?",
    "Estou aborrecido.",
    "Qual é a receita do pudim de ovos da tua avó?",
)
# Names, brands and codes, where the search by words should do best. They have their own
# conversations, next to others that look alike.
NAMED = """
Falei com a Anabela sobre o orçamento das obras. | Espero que tenha corrido bem.
Falei com a Graça sobre o orçamento do jardim. | Espero que tenha corrido bem.
Falei com o Osvaldo sobre o orçamento da pintura. | Espero que tenha corrido bem.
O erro da impressora é o E-502. | Costuma ser do tinteiro.
O erro da caldeira é o F28. | Costuma ser falta de gás.
A encomenda RX7781 vem de Espanha. | Deve demorar uns dias.
A encomenda LP3390 vem da China. | Deve demorar umas semanas.
O Zé Tó emprestou-me o berbequim. | Não te esqueças de o devolver.
A Quitéria emprestou-me a escada. | Não te esqueças de a devolver.
O projeto Vagalume é para o cliente do Porto. | Boa sorte!
O projeto Medronho é para o cliente de Faro. | Boa sorte!
A matrícula do carro da empresa é 45-TX-91. | Certo.
""".strip().splitlines()
NAMES = (
    ("O que tratei com o Osvaldo?", "Falei com o Osvaldo"),
    ("O que tratei com a Graça?", "Falei com a Graça"),
    ("O que era o E-502?", "O erro da impressora"),
    ("O que era o F28?", "O erro da caldeira"),
    ("De onde vem a RX7781?", "A encomenda RX7781"),
    ("De onde vem a LP3390?", "A encomenda LP3390"),
    ("O que me emprestou o Zé Tó?", "O Zé Tó"),
    ("O que tenho da Quitéria?", "A Quitéria"),
    ("Para quem é o Vagalume?", "O projeto Vagalume"),
    ("E o Medronho, é para quem?", "O projeto Medronho"),
    ("De que carro é a 45-TX-91?", "A matrícula"),
)
# Conversations about memories that are then deleted: all of them, and nothing else, must go.
TOLD = """
Lembra-te que sou alérgico a amendoim. | Fica guardado.
Posso comer molho satay? | Não, leva amendoim e tu és alérgico.
Lembra-te que vivo em Braga. | Fica guardado.
Vai chover amanhã na minha terra? | Em Braga deve chover.
Mudei-me para um T2 perto da Sé de Braga. | Parabéns pela casa nova!
Que bolo faço para os anos da Matilde? | Um bolo de cenoura, sem frutos secos por causa da tua alergia.
Lembra-te que ando no psicólogo às terças. | Fica guardado.
A consulta de psicologia de hoje foi dura. | Força, estás a cuidar de ti.
Fica a saber que a minha namorada se chama Sara. | Fica guardado.
A Sara vem jantar, que cozinho? | Um risoto de cogumelos é fácil e bom.
Lembra-te que gosto de chá verde. | Fica guardado.
Que bebida quente sugeres? | Um chá verde, já que gostas.
""".strip().splitlines()
FORGOTTEN = (
    ("É alérgico a amendoim", ("Lembra-te que sou alérgico", "Posso comer", "Que bolo faço")),
    ("Vive em Braga", ("Lembra-te que vivo", "Vai chover", "Mudei-me")),
    ("Anda no psicólogo às terças", ("Lembra-te que ando", "A consulta de psicologia")),
    ("A namorada chama-se Sara", ("Fica a saber", "A Sara vem")),
    ("Gosta de chá verde", ("Lembra-te que gosto", "Que bebida")),
    ("Reprovou no exame de condução", ("Reprovei",)),
    ("O avô combateu em Angola", ("O meu avô",)),
    ("Tem eczema nas mãos", ("A dermatologista",)),
    ("O João deve-lhe quarenta euros", ("O João",)),
    ("Não bebe café", ("Deixei de beber",)),
    ("O cão chama-se Tobias", ("O veterinário",)),
    ("Quer mudar de emprego", ("Estou a pensar",)),
)


def find_id(ids, start):
    [found] = [i for question, i in ids.items() if question.startswith(start)]
    return found


def measure(conn, ids):
    for name, questions in (("same words", SAME_WORDS), ("other words", OTHER_WORDS), ("names", NAMES)):
        missed = [
            question
            for question, start in questions
            if find_id(ids, start) not in context.search(conn, question, skip=0)
        ]
        print(f"{name}: {len(questions) - len(missed)}/{len(questions)}", *missed, sep=" | ")
    extra = sum(len(context.search(conn, question, skip=0)) for question in NO_ANSWER)
    print(f"no answer: {extra} useless conversations in {len(NO_ANSWER)} questions")

    right = wrong = total = 0
    for memory, starts in FORGOTTEN:
        wanted = {find_id(ids, start) for start in starts}
        found = context.exchanges_about(conn, memory)
        right, wrong, total = right + len(wanted & found), wrong + len(found - wanted), total + len(wanted)
    print(f"about a deleted memory: {right}/{total}, and {wrong} about something else")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        conn = db.connect(Path(folder) / "eval.db")
        lines = [line.split(" | ") for line in (*EXCHANGES, *NAMED, *TOLD)]
        ids = {question: db.save_exchange(conn, question, answer) for question, answer in lines}
        model = config.SEARCH_MODEL
        for config.SEARCH_MODEL in ("", model):
            print(f"\n== {config.SEARCH_MODEL or 'words'}")
            measure(conn, ids)
        conn.close()


if __name__ == "__main__":
    main()
