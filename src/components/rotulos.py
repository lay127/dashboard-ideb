"""Textos e cores do painel (tudo que a professora lê na tela fica aqui).

Mudar um nome ou uma cor do painel = mudar uma linha neste arquivo.
"""

# --- Entidades comparadas (valores da coluna "nivel" dos Parquets) -------------------
ESCOLA, MUNICIPIO, ESTADO = "escola", "municipio", "estado"
NIVEIS = (ESCOLA, MUNICIPIO, ESTADO)

ROTULOS_NIVEL = {
    ESCOLA: "Escola David Finlay",
    MUNICIPIO: "Rede municipal de Nova Lima",
    ESTADO: "Rede municipal de MG",
}

# Nomes curtos para legendas e dicas dos gráficos (cabem em uma linha)
ROTULOS_CURTOS = {ESCOLA: "Escola", MUNICIPIO: "Nova Lima", ESTADO: "MG"}


def aplicar_escola(alvo) -> None:
    """Troca os nomes de escola, município e estado pelos da escola analisada (src/escola_alvo.py).

    Os dicionários são alterados no lugar, para que todos os módulos que já os importaram
    (gráficos, tabelas, frases) passem a usar os nomes novos.
    """
    if alvo.eh_padrao:
        ROTULOS_NIVEL.update({ESCOLA: "Escola David Finlay", MUNICIPIO: "Rede municipal de Nova Lima",
                              ESTADO: "Rede municipal de MG"})
        ROTULOS_CURTOS.update({MUNICIPIO: "Nova Lima", ESTADO: "MG"})
        return
    ROTULOS_NIVEL.update({ESCOLA: alvo.titulo, MUNICIPIO: f"Rede municipal de {alvo.nome_municipio}",
                          ESTADO: f"Rede municipal de {alvo.uf}"})
    ROTULOS_CURTOS.update({MUNICIPIO: alvo.nome_municipio, ESTADO: alvo.uf})

# --- Etapas oferecidas no filtro (o painel só mostra as que têm dados da escola) ------
ROTULOS_ETAPA = {
    "anos_iniciais": "Anos iniciais (1º ao 5º ano)",
    "5_ano": "Somente o 5º ano",
    "anos_finais": "Anos finais (6º ao 9º ano)",
    "ensino_medio": "Ensino médio",
    "fundamental": "Ensino fundamental (total)",
}

# --- IDEB: o INEP divulga um IDEB por etapa ------------------------------------------
ETAPAS_IDEB = {
    "anos_iniciais": "Anos iniciais (1º ao 5º ano)",
    "anos_finais": "Anos finais (6º ao 9º ano)",
    "ensino_medio": "Ensino médio",
}
# Série avaliada pelo SAEB em cada etapa do IDEB
SERIE_SAEB = {"anos_iniciais": "5º ano", "anos_finais": "9º ano", "ensino_medio": "3ª série do ensino médio"}
# Nota a partir da qual o Todos Pela Educação considera o aprendizado adequado: (Português, Matemática)
REFERENCIA_SAEB = {"anos_iniciais": (200, 225), "anos_finais": (275, 300), "ensino_medio": (300, 350)}
# Etapa dos outros indicadores que combina com cada etapa do IDEB (escolha inicial do filtro)
ETAPA_INDICADORES_DO_IDEB = {"anos_iniciais": "anos_iniciais", "anos_finais": "anos_finais",
                             "ensino_medio": "ensino_medio"}

# --- Cores (azul = escola, laranja = Nova Lima, cinza = MG; verde = identidade; amarelo = metas) ---
COR = {
    ESCOLA: "#2a78d6",      # azul: a escola é o assunto do painel
    MUNICIPIO: "#eb6834",   # laranja
    ESTADO: "#8a8985",      # cinza: contexto
    "meta": "#52514e",
    # identidade visual: verde institucional, amarelo suave para metas e destaques, fundo off-white
    "verde": "#173f33",
    "verde_claro": "#e8f1ea",
    "amarelo": "#f2c14e",
    "amarelo_borda": "#9a7410",
    "amarelo_suave": "#fbf0cf",
    "fundo": "#faf9f4",
    "bom": "#1e8a4c",       # variação favorável nos cartões
    "ruim": "#d03b3b",      # variação desfavorável
    "neutro": "#6b6a66",
    "texto": "#1f1e1c",
    "texto_suave": "#6b6a66",
    "grade": "#e8e7e3",
    "acima": "#2a78d6",     # divergente: acima da meta
    "abaixo": "#e34948",    # divergente: abaixo da meta
    "vazio": "#ecebe6",
}

# --- Marcos que ajudam a ler as séries ------------------------------------------------
# (x, texto). O tempo integral começou em julho de 2022 (documento do projeto).
MARCO_PANDEMIA = (2021, "Pandemia")
MARCO_INTEGRAL = (2022.5, "Tempo integral")

# --- INSE: duas escalas que NÃO podem ser comparadas ----------------------------------
INSE_ATE_2015 = "inse_valor_ate_2015"   # escala de 0 a 100
INSE_DESDE_2019 = "inse_valor"          # escala de 0 a 10
ROMANOS = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII"}

# --- Censo: infraestrutura (grupo, rótulo) -------------------------------------------
INFRA = {
    "in_agua_potavel": ("Serviços básicos", "Água potável"),
    "in_energia_rede_publica": ("Serviços básicos", "Energia da rede pública"),
    "in_esgoto_rede_publica": ("Serviços básicos", "Esgoto da rede pública"),
    "in_lixo_servico_coleta": ("Serviços básicos", "Coleta de lixo"),
    "in_internet": ("Serviços básicos", "Internet"),
    "in_cozinha": ("Alimentação", "Cozinha"),
    "in_alimentacao": ("Alimentação", "Alimentação escolar"),
    "in_refeitorio": ("Alimentação", "Refeitório"),
    "in_despensa": ("Alimentação", "Despensa"),
    "in_biblioteca": ("Espaços pedagógicos", "Biblioteca"),
    "in_laboratorio_informatica": ("Espaços pedagógicos", "Laboratório de informática"),
    "in_laboratorio_ciencias": ("Espaços pedagógicos", "Laboratório de ciências"),
    "in_sala_atendimento_especial": ("Espaços pedagógicos", "Sala de atendimento especial"),
    "in_auditorio": ("Espaços pedagógicos", "Auditório"),
    "in_almoxarifado": ("Espaços pedagógicos", "Almoxarifado"),
    "in_equip_multimidia": ("Equipamentos", "Equipamento multimídia"),
    "in_impressora": ("Equipamentos", "Impressora"),
    "in_quadra_esportes": ("Esporte e lazer", "Quadra de esportes"),
    "in_parque_infantil": ("Esporte e lazer", "Parque infantil"),
    "in_area_verde": ("Esporte e lazer", "Área verde"),
    "in_acessibilidade_rampas": ("Acessibilidade", "Rampas"),
    "in_acessibilidade_corrimao": ("Acessibilidade", "Corrimão"),
    "in_acessibilidade_elevador": ("Acessibilidade", "Elevador"),
    "in_acessibilidade_pisos_tateis": ("Acessibilidade", "Pisos táteis"),
}
