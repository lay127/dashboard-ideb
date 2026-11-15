"""Exportação do painel: planilha Excel (todas as tabelas) e PDF resumido (leituras + indicadores-chave)."""
from __future__ import annotations

import io
from datetime import date

import pandas as pd

from src import escola_alvo
from src.components.dados import Kpi, fmt


def titulo() -> str:
    """'Escola Municipal David Finlay - Nova Lima (MG)' (ou a escola escolhida no painel)."""
    alvo = escola_alvo.atual()
    return f"{alvo.titulo} - {alvo.nome_municipio} ({alvo.uf})"


FONTES = "Fonte: INEP (IDEB, SAEB, Censo Escolar, indicadores educacionais, INSE). Dados públicos agregados por escola."


def _texto_pdf(txt: str) -> str:
    """A fonte padrão do PDF só tem Latin-1: troca símbolos fora dele e tira a marcação em negrito."""
    troca = {"–": "-", "—": "-", "·": "-", "•": "-", "≥": ">=", "≤": "<=", "’": "'", "“": '"', "”": '"', "×": "x"}
    for a, b in troca.items():
        txt = txt.replace(a, b)
    return txt.replace("**", "").encode("latin-1", "replace").decode("latin-1")


def gerar_xlsx(tabelas: dict[str, pd.DataFrame], leituras: list[str], descricao: str,
               pontos_atencao: list[str] | None = None) -> bytes:
    """Uma aba de resumo + uma aba por indicador (linhas = anos)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    ws["A1"] = titulo()
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = descricao
    ws["A3"] = f"Gerado em {date.today():%d/%m/%Y}"
    ws["A5"] = "Em resumo"
    ws["A5"].font = Font(bold=True)
    for i, frase in enumerate(leituras, start=6):
        ws.cell(row=i, column=1, value=frase.replace("**", "")).alignment = Alignment(wrap_text=True, vertical="top")
    linha = 7 + len(leituras)
    if pontos_atencao:
        ws.cell(row=linha, column=1, value="Pontos de atenção").font = Font(bold=True)
        for j, frase in enumerate(pontos_atencao, start=linha + 1):
            ws.cell(row=j, column=1, value=frase.replace("**", "")).alignment = Alignment(wrap_text=True, vertical="top")
        linha += len(pontos_atencao) + 2
    ws.cell(row=linha, column=1, value=FONTES)
    ws.column_dimensions["A"].width = 110

    cab = PatternFill("solid", fgColor="E8F0FB")
    for nome, t in tabelas.items():
        aba = wb.create_sheet(nome[:31].replace("/", "-"))
        t = t.reset_index()
        aba.append(list(t.columns))
        for linha in t.itertuples(index=False):
            aba.append([None if pd.isna(v) else (int(v) if c == t.columns[0] else float(v))
                        for c, v in zip(t.columns, linha)])
        for c in aba[1]:
            c.font = Font(bold=True)
            c.fill = cab
        for j in range(1, len(t.columns) + 1):
            aba.column_dimensions[get_column_letter(j)].width = 30 if j > 1 else 8
        for linha in aba.iter_rows(min_row=2, min_col=2):
            for c in linha:
                c.number_format = "0.0"
        aba.freeze_panes = "B2"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def gerar_pdf(kpis: list[Kpi], leituras: list[str], descricao: str, aviso_projecao: str | None = None,
              pontos_atencao: list[str] | None = None) -> bytes:
    """Relatório de uma página: título, indicadores-chave e leituras. Para quem só quer o resumo."""
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_margins(18, 16, 18)
    pdf.set_x(18)

    pdf.set_font("Helvetica", "B", 17)
    pdf.cell(0, 9, _texto_pdf(titulo()), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(107, 106, 102)
    pdf.cell(0, 6, _texto_pdf(f"{descricao}  |  gerado em {date.today():%d/%m/%Y}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    pdf.set_text_color(31, 30, 28)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Indicadores-chave", new_x="LMARGIN", new_y="NEXT")
    largura = (pdf.w - 36) / 5
    y0 = pdf.get_y()
    for i, k in enumerate(kpis):
        x = 18 + i * largura
        pdf.set_xy(x, y0)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(107, 106, 102)
        pdf.multi_cell(largura - 2, 4, _texto_pdf(k.rotulo), new_x="LEFT", new_y="NEXT")
        pdf.set_x(x)
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_text_color(42, 120, 214)
        pdf.cell(largura - 2, 8, _texto_pdf(k.valor), new_x="LEFT", new_y="NEXT")
        pdf.set_x(x)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(107, 106, 102)
        pdf.multi_cell(largura - 2, 4, _texto_pdf(k.delta or ""), new_x="LEFT", new_y="NEXT")
        pdf.set_x(x)
        pdf.multi_cell(largura - 2, 4, _texto_pdf(k.comparacao), new_x="LEFT", new_y="NEXT")
    pdf.set_xy(18, y0 + 34)

    pdf.set_text_color(31, 30, 28)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Em resumo", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10.5)
    for frase in leituras:
        pdf.multi_cell(0, 5.5, _texto_pdf("- " + frase), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)

    if pontos_atencao:
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, _texto_pdf("Pontos de atenção (sugestões para a equipe)"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10.5)
        for frase in pontos_atencao:
            pdf.multi_cell(0, 5.5, _texto_pdf("- " + frase), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1.5)

    if aviso_projecao:
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, "Estimativa do proximo ciclo (experimental)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 5.5, _texto_pdf(aviso_projecao), new_x="LMARGIN", new_y="NEXT")

    pdf.set_y(-26)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(107, 106, 102)
    pdf.multi_cell(0, 4, _texto_pdf(FONTES + " Nao ha ranking de escolas nem dados de alunos."),
                   new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
