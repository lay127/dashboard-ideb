"""Página de upload das bases do INEP.

Responsável: Anna.

Fluxo esperado:
1. O usuário escolhe o tipo de base e o ano e envia o arquivo do INEP.
2. Se data/raw/<tipo>/<ano>/ já tiver arquivo, avisa e não salva de novo.
3. Se for nova, salva o arquivo bruto nessa pasta, chama o tratamento daquele
   tipo (src/processing) e atualiza o Parquet em data/processed/.
"""
import os
import datetime
import streamlit as st
import pandas as pd

# Listas de opções padronizadas
CATEGORIAS = ["IDEB", "Taxa de Rendimento Escolar", "TDI", "INSE", "HAD", "ATU", "Censo", "SAEB"]

# Mapeamento de colunas esperadas para validação do arquivo enviado para bases mais extensas (Censo e SAEB)
COLUNAS_ESPERADAS = {
    "Censo": ["NU_ANO_CENSO", "CO_ENTIDADE", "NO_MUNICIPIO", "SG_UF", "DT_ANO_LETIVO_INICIO", "DT_ANO_LETIVO_TERMINO", "IN_AGUA_POTAVEL", "IN_ENERGIA_REDE_PUBLICA", "IN_ESGOTO_REDE_PUBLICA", "IN_LIXO_SERVICO_COLETA", "IN_ALMOXARIFADO", "IN_AREA_VERDE", "IN_AREA_PLANTIO", "IN_AUDITORIO", "IN_BIBLIOTECA", "IN_COZINHA", "IN_DESPENSA", "IN_REFEITORIO", "IN_LABORATORIO_CIENCIAS", "IN_LABORATORIO_INFORMATICA", "IN_QUADRA_ESPORTES", "IN_PARQUE_INFANTIL", "IN_SALA_ATENDIMENTO_ESPECIAL", "IN_ACESSIBILIDADE_CORRIMAO", "IN_ACESSIBILIDADE_ELEVADOR", "IN_ACESSIBILIDADE_PISOS_TATEIS", "IN_ACESSIBILIDADE_VAO_LIVRE", "IN_ACESSIBILIDADE_RAMPAS", "IN_ACESSIBILIDADE_SINAL_SONORO", "IN_ACESSIBILIDADE_SINAL_TATIL","IN_ACESSIBILIDADE_SINAL_VISUAL", "IN_IMPRESSORA", "IN_INTERNET", "IN_EQUIP_MULTIMIDIA", "IN_ALIMENTACAO", "QT_MAT_BAS","QT_MAT_INF","QT_MAT_INF_CRE","QT_MAT_INF_PRE","QT_MAT_FUND","QT_MAT_FUND_AI","QT_MAT_FUND_AI_1","QT_MAT_FUND_AI_2","QT_MAT_FUND_AI_3","QT_MAT_FUND_AI_4","QT_MAT_FUND_AI_5","QT_MAT_ESP","QT_MAT_ESP_CC","QT_MAT_ESP_CE","QT_MAT_BAS_FEM","QT_MAT_BAS_MASC","QT_MAT_BAS_ND","QT_MAT_BAS_BRANCA","QT_MAT_BAS_PRETA","QT_MAT_BAS_PARDA","QT_MAT_BAS_AMARELA","QT_MAT_BAS_INDIGENA","QT_MAT_BAS_0_3","QT_MAT_BAS_4_5","QT_MAT_BAS_6_10","QT_MAT_BAS_11_14","QT_MAT_BAS_15_17","QT_MAT_BAS_18_MAIS","QT_MAT_BAS_D","QT_MAT_BAS_N","QT_MAT_BAS_EAD","QT_MAT_INF_INT","QT_MAT_INF_CRE_INT","QT_MAT_INF_PRE_INT","QT_MAT_FUND_INT","QT_MAT_FUND_AI_INT","QT_MAT_FUND_AF_INT","QT_MAT_MED_INT","QT_MAT_ZR_URB","QT_MAT_ZR_RUR","QT_MAT_ZR_NA","QT_TRANSP_PUBLICO","QT_TRANSP_RESP_EST","QT_TRANSP_RESP_MUN", "QT_DOC_BAS", "QT_DOC_FUND", "QT_TUR_BAS", "QT_TUR_INF", "QT_TUR_CRE", "QT_TUR_PRE", "QT_TUR_FUND"],
    "SAEB": ["ID_ESCOLA", "PROFICIENCIA_LP_SAEB", "DESVIO_PADRAO_LP_SAEB", "PROFICIENCIA_MT_SAEB", "DESVIO_PADRAO_MT_SAEB", "TX_RESP_Q001", "TX_RESP_Q002", "TX_RESP_Q046"]
}

def validar_colunas(df, categoria):
    """Verifica se o arquivo contém as colunas esperadas para o tipo selecionado."""
    colunas_necessarias = COLUNAS_ESPERADAS.get(categoria, [])
    for col in colunas_necessarias:
        if col not in df.columns:
            return False
    return True

st.title("Upload de Bases de Dados")

# Pega o ano atual para definir como limite ou padrão
ano_atual = datetime.datetime.now().year

# 1. Seleção padronizada de categoria e ano
categoria = st.selectbox("Selecione a Categoria/Tipo de Base", CATEGORIAS)
ano = st.number_input(
    "Digite o Ano de Lançamento",
    min_value=2000,
    max_value=ano_atual,
    value=ano_atual, # Valor padrão inicial
    step=1,
    format="%d" # Garante exibição como número inteiro (sem vírgula/ponto de milhar)
)
# Convertendo para string para usar no caminho dos diretórios
ano_str = str(ano)

# 2. Upload do arquivo
uploaded_file = st.file_uploader("Selecione o arquivo", type=["csv", "xlsx"])

if uploaded_file is not None:
    # Padronização do caminho mantendo consistência de caixa e nome de pasta
    tipo_dir = categoria.lower()
    caminho_dir = os.path.join("data", "raw", tipo_dir, str(ano))
    
    # Define a extensão com base no arquivo enviado
    extensao = os.path.splitext(uploaded_file.name)[1].lower()
    nome_arquivo_padrao = f"{tipo_dir}_{ano}{extensao}"
    caminho_arquivo_bruto = os.path.join(caminho_dir, nome_arquivo_padrao)

    if st.button("Processar Upload"):
        # Verificar se a base e o ano já existem
        if os.path.exists(caminho_arquivo_bruto):
            st.error(f"A base do tipo **{categoria}** para o ano **{ano}** já existe em `{caminho_arquivo_bruto}`.")
        else:
            try:
                # Carregamento temporário para leitura/validação
                if extensao == ".csv":
                    df = pd.read_csv(uploaded_file, low_memory=False)
                else:
                    df = pd.read_excel(uploaded_file)

                # Validar colunas esperadas
                if not validar_colunas(df, categoria):
                    st.error(f"O arquivo enviado não corresponde à estrutura esperada para a categoria **{categoria}**.")
                else:
                    # Criar diretório se não existir
                    os.makedirs(caminho_dir, exist_ok=True)

                    # Salvar o arquivo bruto
                    with open(caminho_arquivo_bruto, "wb") as f:
                        f.write(uploaded_file.getbuffer())

                    st.success(f"Arquivo bruto salvo com sucesso em `{caminho_arquivo_bruto}`!")

                    # Chamar pipeline específico de tratamento e conversão para Parquet
                    # ex: processar_e_salvar_parquet(df, categoria, ano)
            except Exception as e:
                st.error(f"Ocorreu um erro ao processar o arquivo: {e}")

def render_pagina_upload() -> None:
    """Desenha a página de upload no Streamlit."""
    # TODO (Anna): st.selectbox com TIPOS_BASE, st.number_input do ano,
    # st.file_uploader e as mensagens de sucesso/erro.
    raise NotImplementedError
