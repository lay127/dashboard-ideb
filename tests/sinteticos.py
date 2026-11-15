"""Gera planilhas sintéticas com os layouts reais descritos no diagnóstico."""
import openpyxl
from pathlib import Path

ID9 = ["Ano","Região","UF","Código do Município","Nome do Município","Código da Escola","Nome da Escola","Localização","Dependência Administrativa"]
def ids(ano, cod_mun, cod_esc, nome="EM X"):
    return [ano,"Sudeste","MG",cod_mun,"Nova Lima" if cod_mun==3144805 else "Outro",cod_esc,nome,"Urbana","Municipal"]
def TIT(txt): return [["Ministério da Educação"],["Instituto Nacional de Estudos e Pesquisas Educacionais Anísio Teixeira"],[None],[txt],["Descrição"]]
def escrever(path, linhas, aba="ESCOLAS"):
    wb=openpyxl.Workbook(); ws=wb.active; ws.title=aba
    for l in linhas: ws.append(l)
    wb.save(path)

def rend2019(path, ano=2019):
    sub1=["Total","Anos Iniciais","Anos Finais"]+[f"{i}º Ano" for i in range(1,10)]+["Total","1ª série","2ª série","3ª série","4ª série","Não-Seriado"]
    n=len(sub1)  # 12 EF + 6 EM = 18 por métrica
    lab=ID9+["Taxa de Aprovação"]+[None]*(n-1)+["Taxa de Reprovação"]+[None]*(n-1)+["Taxa de Abandono"]+[None]*(n-1)
    meio=[None]*9
    for _ in range(3): meio+= ["Ensino Fundamental de 8 e 9 anos"]+[None]*11+["Ensino Médio"]+[None]*5
    sub=[None]*9+sub1*3
    dados=[]
    for esc,mun,ap,rp,ab in [(31012769,3144805,90,8,2),(31000001,3106200,80,15,5),(11000058,1100205,70,20,10)]:
        linha=ids(ano,mun,esc)
        for v in (ap,rp,ab):
            linha+= [v]*n
        dados.append(linha)
    escrever(path, TIT("Taxas de Rendimento Escolar por escola - 2019")+[lab,meio,sub]+dados)

def atu2023(path, ano=2023):
    sub=["Total","Creche","Pré-Escola"]+["Total","Anos Iniciais","Anos Finais"]+[f"{i}º Ano" for i in range(1,10)]+["Multi"]+["Total","1ª série","2ª série","3ª série","4ª série","Não-Seriado"]
    lab=ID9+["Média de Alunos por Turma / Etapas de Ensino"]+[None]*(len(sub)-1)
    meio=[None]*9+["Educação Infantil"]+[None]*2+["Ensino Fundamental"]+[None]*(3+9+1-1)+["Ensino Médio"]+[None]*5
    meio=meio[:9+len(sub)]
    dados=[ids(ano,3144805,31012769)+[21.5]*len(sub), ids(ano,3106200,31000001)+[30.0]*len(sub), ids(ano,1100205,11000058)+[25.0]*len(sub)]
    escrever(path, TIT("Média de Alunos por Turma - Escolas - 2023")+[lab,meio,[None]*9+sub]+dados, aba="ESCOLA")

def had2015(path, ano=2015):
    ID10=ID9[:8]+["Extra"]+["Dependência Administrativa"]
    sub=["Total","Creche","Pré-Escola","Total","Anos Iniciais","Anos Finais"]+[f"{i}º Ano" for i in range(1,10)]+["Total","1ª Série","2ª Série","3ª Série","4ª Série","Não-Seriado"]
    n=len(sub)
    # grupos no topo (estilo HAD)
    topo=ID10+["Educação Infantil"]+[None]*2+["Ensino Fundamental"]+[None]*11+["Ensino Médio"]+[None]*5
    dados=[ids(ano,3144805,31012769)[:8]+["x","Municipal"]+[5.0]*n, ids(ano,3106200,31000001)[:8]+["x","Municipal"]+[4.5]*n]
    escrever(path, TIT("Média de Horas-Aula Diária por escola em 2015")+[topo,[None]*10+sub]+dados, aba="ESCOLA")

def tdi2017(path, ano=2017):
    sub=["Total","Anos Iniciais","Anos Finais"]+[f"{i}º Ano" for i in range(1,10)]+["Total","1ª Série","2ª Série","3ª Série","4ª Série"]
    topo=ID9+["Ensino Fundamental de 8 e 9 anos"]+[None]*11+["Ensino Médio"]+[None]*4
    dados=[ids(ano,3144805,31012769)+[12.0]*len(sub), ids(ano,3106200,31000001)+[20.0]*len(sub)]
    escrever(path, TIT("Taxa de Distorção Idade-Série por Escola - 2017")+[topo,[None]*9+sub]+dados)

def inse1113(path):
    cab=["COD_ESCOLA","NOME_ESCOLA","COD_ESTADO","NOME_ESTADO","COD_MUNICIPIO","NOME_MUNICIPIO","ID_AREA","AREA","ID_REDE","REDE","ID_LOCALIZACAO","LOCALIZACAO","QTD_ALUNOS_INSE","INSE - VALOR ABSOLUTO","INSE - CLASSIFICAÇÃO"]
    dados=[[31012769,"EM DAVID FINLAY",31,"MG",3144805,"NOVA LIMA",2,"Interior",3,"Municipal",1,"Urbana",63,56.21,"Alto"],
           [11000001,"X",11,"RO",1100205,"PORTO VELHO",1,"Capital",3,"Municipal",1,"Urbana",10,40.0,"Baixo"]]
    escrever(path, [["INSE_2011-2013 Indicador de Nível Socioeconômico por escola"],["*Mais informações sobre o Indicador de Nível Socioeconômico consultar nota técnica."]]+[[None]]*7+[cab]+dados, aba="Banco")

def inse2019(path):
    cab=["CO_ESCOLA","NOME_ESCOLA","CO_UF","NOME_UF","CO_MUNICIPIO","NOME_MUNICIPIO","ID_AREA","TP_DEPENDENCIA","TP_LOCALIZACAO","QTD_ALUNOS_INSE","INSE_VALOR_ABSOLUTO","INSE_CLASSIFICACAO"]+[f"PC_NIVEL_{i}" for i in range(1,9)]
    dados=[[31012769,"EM DAVID FINLAY",31,"Minas Gerais",3144805,"Nova Lima",2,3,1,36,5.73,"Nível VI",0,2.63,3.04,14.78,9.11,30.16,32.39,7.89]]
    escrever(path,[cab]+dados,aba="INSE_2019")

def ideb(path, etapa="anos_iniciais", ideb_escola=6.1):
    """Arquivo do IDEB por escola. O INEP publica um por etapa (aba e colunas de aprovação mudam)."""
    anos=[2005,2007,2019,2021,2023]
    lab=["Sigla da UF","Código do Município","Nome do Município","Código da Escola","Nome da Escola","Rede"]
    meio=[None]*6; sub=[None]*6
    series = {"anos_iniciais": ["1º ao 5º ano","1º","2º","3º","4º","5º"],
              "anos_finais": ["6º ao 9º ano","6º","7º","8º","9º","Total"],
              "ensino_medio": ["Total","1ª série","2ª série","3ª série","4ª série","Não-seriado"]}[etapa]
    aba = {"anos_iniciais": "IDEB_Escolas (Anos_Iniciais)", "anos_finais": "IDEB_Escolas (Anos_Finais)",
           "ensino_medio": "IDEB_Escolas (Ensino_Medio)"}[etapa]
    # bloco aprovação: 7 colunas por ano (total da etapa + séries + Indicador de Rendimento)
    for a in anos:
        lab+= [f"Taxa de Aprovação - {a}"]+[None]*6
        meio+= [None]*7
        sub+= series+["Indicador de Rendimento (P)"]
    for a in anos:
        lab+= [f"Nota SAEB - {a}"]+[None]*2; meio+=["Matemática","Língua Portuguesa","Nota Média Padronizada (N)"]; sub+=[None]*3
    for a in anos:
        lab+= [f"IDEB - {a}"]; meio+=[None]; sub+=[None]
    for a in anos[1:]:
        lab+= [f"Meta Projetada - {a}"]; meio+=[None]; sub+=[None]
    def linha(uf,mun,esc,base):
        l=[uf,mun,"X",esc,"EM X","Municipal"]
        for a in anos: l+=[95.0,90,91,92,93,94,0.95]
        for a in anos: l+=[220.0,215.0,5.4]
        for a in anos: l+=[base]
        for a in anos[1:]: l+=[5.0]
        return l
    escrever(path, TIT("Indicadores educacionais compostos por: Taxa de Aprovação, SAEB e IDEB")+[lab,meio,sub]+[linha("MG",3144805,31012769,ideb_escola),linha("MG",3106200,31000001,5.0),linha("RO",1100205,11000058,4.0)], aba=aba)


# --- Layouts reais encontrados nas bases (out/2026) ---------------------------------
# Desde 2013 (ATU/HAD) e 2015 (Rendimento/TDI) o INEP põe uma linha de códigos de variável
# logo acima dos dados; antes de 2012 os rótulos usam "4ª Série/5º Ano" e "Idade-Série".
COD9 = ["NU_ANO_CENSO","NO_REGIAO","SG_UF","CO_MUNICIPIO","NO_MUNICIPIO","CO_ENTIDADE","NO_ENTIDADE","NO_CATEGORIA","NO_DEPENDENCIA"]

def rend2021(path, ano=2021):
    """tx_rend_escolas_2021+: Taxa | Etapa | Série | código (1_CAT_FUN...)."""
    sub = ["Total","Anos Iniciais","Anos Finais"]+[f"{i}º Ano" for i in range(1,10)]+["Total","1ª série","2ª série","3ª série","4ª série","Não-Seriado"]
    suf = ["FUN","FUN_AI","FUN_AF"]+[f"FUN_0{i}" for i in range(1,10)]+["MED","MED_01","MED_02","MED_03","MED_04","MED_NS"]
    lab, meio, subs, cods = ID9[:], [None]*9, [None]*9, COD9[:]
    for k, taxa in enumerate(["Taxa de Aprovação","Taxa de Reprovação","Taxa de Abandono"], start=1):
        lab += [taxa]+[None]*(len(sub)-1)
        meio += ["Ensino Fundamental de 8 e 9 anos"]+[None]*11+["Ensino Médio"]+[None]*5
        subs += sub
        cods += [f"{k}_CAT_{s}" for s in suf]
    dados = []
    for esc, mun, vals in [(31012769,3144805,(92.1,6.4,1.5)),(31000001,3106200,(80,15,5)),(11000058,1100205,(70,20,10))]:
        l = ids(ano, mun, esc)
        for v in vals:
            l += [v]*len(sub)
        dados.append(l)
    escrever(path, TIT(f"Taxas de Rendimento Escolar por escola - {ano}")+[lab,meio,subs,cods]+dados)

def tdi2013(path, ano=2013):
    """TDI_ESCOLAS_2013/2014: 'Idade-Série' no grupo, 'Total Fundamental', códigos PK_COD_* e linha vazia."""
    ids13 = ["Ano","Região","UF","Município","Código do Município","Código da Escola","Nome da Escola","Localização","Rede"]
    cod13 = [None,"NO_REGIAO","SIGLA","NO_MUNICIPIO","PK_COD_MUNICIPIO","PK_COD_ENTIDADE","NO_ENTIDADE","TIPOLOCA","Dependad"]
    sub = ["Total Fundamental","1º ao 5º Ano","6º ao 9º Ano"]+[f"{i}º Ano" for i in range(1,10)]+["Total Médio","1ª Série","2ª Série","3ª Série","4ª Série"]
    cods = ["TDI_FUN","TDI_F14","TDI_F58"]+[f"TDI_F0{i}" for i in range(9)]+["TDI_MED","TDI_M01","TDI_M02","TDI_M03","TDI_M04"]
    lab = ids13+["Taxa de Distorção Idade-Série - Ensino Fundamental de 8 e 9 anos"]+[None]*11+["Taxa de Distorção Idade-Série - Ensino Médio"]+[None]*4
    def l(esc, mun, v):
        return [ano,"Sudeste","MG","Nova Lima",mun,esc,"EM X","Urbana","Municipal"]+[v]*len(sub)
    escrever(path, TIT(f"Taxa de Distorção Idade-Série por Escola - {ano}")+[lab,[None]*9+sub,cod13+cods,[None]]
             +[l(31012769,3144805,11.0), l(31000001,3106200,20.0)], aba=f"ESC_{ano}")

def atu2015(path, ano=2015):
    """ATU 2013-2015: 4 níveis (Etapas | Etapa | Séries/Anos | série) + códigos ATU_*."""
    lab = ID9+["Média de Alunos por Turma / Etapas de Ensino"]+[None]*21
    etapa = [None]*9+["Educação Infantil",None,None,"Ensino Fundamental 8 e 9 anos"]+[None]*12+["Ensino Médio"]+[None]*5
    grupo = [None]*12+["Séries/Anos"]+[None]*11+["Turmas Unificadas 1","Séries"]+[None]*5
    sub = [None]*9+["Total","Creche","Pré-Escola","Total","Anos Iniciais","Anos Finais"]+[f"{i}° ano" for i in range(1,10)]+[None,"Total Médio","1ª série","2ª série","3ª série","4ª série","Médio Não-Seriado"]
    cods = COD9+["ATU_INF","ATU_CRE","ATU_PRE","ATU_FUN","ATU_F14","ATU_F58"]+[f"ATU_F0{i}" for i in range(9)]+["ATU_UNIFICADA","ATU_MED","ATU_M01","ATU_M02","ATU_M03","ATU_M04","ATU_MNS"]
    n = len(cods) - 9
    dados = [ids(ano,3144805,31012769)+[22.0]*n, ids(ano,3106200,31000001)+[30.0]*n]
    escrever(path, TIT(f"Média de Alunos por Turma - Escolas, em {ano}")+[lab,etapa,grupo,sub,cods,[None]]+dados, aba="ESCOLA")

def had2010(path, ano=2010):
    """Bases até 2011: '4ª Série/ | 5º Ano' e 'TOTAL FUNDAMENTAL 8 E 9 ANOS', sem códigos."""
    ids10 = ["Ano","Região","UF","Município","Código do Município","Código da Escola","Nome da Escola","Localização","Rede"]
    serie = [None]+[f"{i}ª Série/" for i in range(1,9)]+["1ª a 4ª Série","5ª a 8ª Série","TOTAL FUNDAMENTAL 8 E 9 ANOS"]
    anos = ["1º Ano"]+[f"{i}º Ano" for i in range(2,10)]+["1º ao 5º Ano","6º ao 9º Ano",None]  # total mesclado na vertical
    lab = ids10+["Hora-aula diária média - Ensino Fundamental 8 e 9 anos"]+[None]*11
    def l(esc, mun, v):
        return [ano,"Sudeste","MG","Nova Lima",mun,esc,"EM X","Urbana","Municipal"]+[v]*12
    escrever(path, TIT(f"Média de Horas-Aula diária - Escolas - {ano}")+[lab,[None]*9+serie,[None]*9+anos]
             +[l(31012769,3144805,4.5), l(31000001,3106200,4.0)], aba="SUDESTE")

def ideb_codigos(path):
    """IDEB 2005-2025 real: linha de códigos (ID_ESCOLA, VL_*) e metas '(2007-2021) | 2009'."""
    anos = [2005, 2007, 2009]
    lab = ["Sigla da UF","Código do Município","Nome do Município","Código da Escola","Nome da Escola","Rede"]
    sub = [None]*6
    cod = ["SG_UF","CO_MUNICIPIO","NO_MUNICIPIO","ID_ESCOLA","NO_ESCOLA",None]
    for a in anos:
        lab += [f"Taxa de Aprovação - {a}"]+[None]*2
        sub += ["1º ao 5º ano","5º","Indicador de Rendimento (P)"]
        cod += [f"VL_APROVACAO_{a}_SI_4", f"VL_APROVACAO_{a}_4", f"VL_INDICADOR_REND_{a}"]
    for a in anos:
        lab += [f"IDEB\n{a}\n(N x P)"]; sub += [None]; cod += [f"VL_OBSERVADO_{a}"]
    lab += ["Metas do 1º ciclo do Ideb2,3 (2007-2021)", None]; sub += [2007, 2009]
    cod += ["VL_PROJECAO_2007", "VL_PROJECAO_2009"]
    def linha(uf, mun, esc, base):
        l = [uf, mun, "X", esc, "EM X", "Municipal"]
        for a in anos: l += [95.0, 94.0, 0.95]
        for a in anos: l += [base]
        return l + [4.8, 5.1]
    escrever(path, TIT("Indicadores educacionais: Taxa de Aprovação, SAEB e IDEB")+[lab, sub, cod]
             +[linha("MG",3144805,31012769,6.1), linha("RO",1100205,11000058,4.0)], aba="IDEB_Escolas (Anos_Iniciais)")

def inse2015(path):
    """INSE_2015 real: NOME_MUNICIPIO traz o código IBGE e localização/dependência vêm como código."""
    cab=["CO_ESCOLA","NOME_ESCOLA","CO_UF","NOME_UF","CO_MUNICIPIO","NOME_MUNICIPIO","TP_DEPENDENCIA","TP_LOCALIZACAO","QTD_ALUNOS_INSE","INSE_VALOR_ABSOLUTO","INSE_CLASSIFICACAO"]
    dados=[[31012769,"EM DAVID FINLAY",31,"MG",3144805,3144805,3,1,50,55.1,"Grupo 5"]]
    escrever(path,[["INSE 2015 - Indicador de Nível Socioeconômico"]]+[[None]]*8+[cab]+dados,aba="INSE_2015")
