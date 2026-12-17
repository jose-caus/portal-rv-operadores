# teste
linha2
    indent
"""Leitura das abas do Turno C usadas pelo portal dos ajudantes.

Bases:
- Aba de resumo (gid 888493913): tabela lateral com Usuário, Matrícula e CPF
  (usada no login) e os meses de Janeiro a Dezembro (histórico mensal).
- Aba "Turno C (RELATÓRIO DE RATEIO)" (gid 396488268): uma linha por ajudante e
  dia com Créditos, Débitos, Total de pontos, Valor e Valor final (já com o
  multiplicador da faixa de pontos).

Este arquivo é independente do portal dos operadores (sheets_source.py):
não importa nem altera nada dele.
"""

from __future__ import annotations

import re
import unicodedata

import pandas as pd

MONTH_NAMES = {
    1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
    5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
    9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro",
}


def digits(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return "".join(ch for ch in text if ch.isdigit())


def money(value: object) -> float:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("R$", "").replace(" ", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return 0.0


SHEET_ID = "1yup_xOJkY91WAf4uROH1-3oIKVo9nhwVUgJw-XJfsas"
RESUMO_GID = "888493913"
RATEIO_GID = "396488268"


def csv_url(gid: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={gid}"


RESUMO_CSV_URL = csv_url(RESUMO_GID)
RATEIO_CSV_URL = csv_url(RATEIO_GID)

MONTH_HEADERS = [
    "JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO",
    "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO",
]


def normalized_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.upper().split())


def number(value: object) -> float:
    """Converte '23199', '53,89', '1.234,5' ou 'R$ 10,00' em float."""
    return money(value)


def cpf_prefix(value: object) -> str:
    """Devolve os 3 primeiros dígitos do CPF.

    Aceita na planilha tanto o CPF completo quanto só os 3 primeiros números.
    Como a planilha guarda o valor como número, os zeros à esquerda somem
    ("062" vira "62" e "06209339921" vira "6209339921"), então eles são
    recolocados antes de cortar.
    """
    cpf = digits(value)
    if not cpf:
        return ""
    if len(cpf) <= 3:
        return cpf.zfill(3)
    return cpf.zfill(11)[:3]


def _read(url: str) -> pd.DataFrame:
    return pd.read_csv(url, header=None, dtype=str, keep_default_na=False)


def load_users(url: str = RESUMO_CSV_URL) -> pd.DataFrame:
    """Lê a tabela lateral Usuário / Matrícula / CPF / Janeiro..Dezembro."""
    raw = _read(url)
    found = None
    for row_index in range(min(len(raw), 10)):
        for column_index in range(raw.shape[1] - 14):
            if normalized_name(raw.iat[row_index, column_index]) != "USUARIO":
                continue
            months = [normalized_name(raw.iat[row_index, column_index + 3 + k]) for k in range(12)]
            if months == MONTH_HEADERS:
                found = (row_index, column_index)
                break
        if found:
            break
    if not found:
        raise ValueError("Tabela de usuários (Usuário / Janeiro..Dezembro) não encontrada na aba do Turno C.")

    header_row, col = found
    rows = raw.iloc[header_row + 1:, col:col + 15].copy()
    rows.columns = ["nome", "matricula", "cpf"] + [f"m{k}" for k in range(1, 13)]
    rows["nome"] = rows["nome"].astype(str).str.strip()
    rows["matricula"] = rows["matricula"].map(digits)
    rows["cpf_3"] = rows["cpf"].map(cpf_prefix)
    rows["nome_normalizado"] = rows["nome"].map(normalized_name)
    rows = rows[rows["nome"].ne("") & rows["matricula"].ne("")]
    for k in range(1, 13):
        rows[f"m{k}"] = rows[f"m{k}"].map(money)
    return rows.drop(columns=["cpf"]).drop_duplicates("matricula", keep="last").reset_index(drop=True)


def load_daily(url: str = RATEIO_CSV_URL) -> pd.DataFrame:
    """Lê a aba de rateio: colunas B (Data) até I (Valor final)."""
    raw = _read(url)
    if raw.shape[1] < 9:
        raise ValueError("A aba de rateio do Turno C não possui as colunas esperadas (B até I).")
    rows = raw.iloc[:, :9].copy()
    rows.columns = ["chave", "data", "nome", "tipo", "creditos", "debitos", "pontos", "valor", "valor_final"]
    rows["data"] = pd.to_datetime(rows["data"].str.strip(), dayfirst=True, errors="coerce")
    rows["nome"] = rows["nome"].astype(str).str.strip()
    rows = rows[rows["data"].notna() & rows["nome"].ne("")].copy()
    for column in ["creditos", "debitos", "pontos", "valor", "valor_final"]:
        rows[column] = rows[column].map(number)
    rows["multiplicador"] = (rows["valor_final"] / rows["valor"]).where(rows["valor"].ne(0), 0.0).round(2)
    rows["nome_normalizado"] = rows["nome"].map(normalized_name)
    rows["competencia"] = rows["data"].dt.strftime("%Y-%m")
    return rows.drop(columns=["chave"]).sort_values(["nome_normalizado", "data"]).reset_index(drop=True)


def authenticate(matricula: str, cpf_3: str, users: pd.DataFrame) -> dict | None:
    matricula = digits(matricula)
    cpf_3 = digits(cpf_3)
    if len(cpf_3) != 3 or not matricula:
        return None
    found = users[(users["matricula"] == matricula) & (users["cpf_3"] == cpf_3)]
    if found.empty:
        return None
    row = found.iloc[-1]
    return {
        "matricula": matricula,
        "nome": row["nome"],
        "nome_normalizado": row["nome_normalizado"],
        "funcao": "Ajudante - Turno C",
        "source": "turno_c",
    }


def operator_daily(nome: str, daily: pd.DataFrame) -> pd.DataFrame:
    return daily[daily["nome_normalizado"] == normalized_name(nome)].copy()


def operator_monthly(matricula: str, users: pd.DataFrame) -> pd.DataFrame:
    found = users[users["matricula"] == digits(matricula)]
    if found.empty:
        return pd.DataFrame(columns=["mes", "mes_nome", "total"])
    row = found.iloc[-1]
    result = pd.DataFrame({
        "mes": list(range(1, 13)),
        "mes_nome": [MONTH_NAMES[k] for k in range(1, 13)],
        "total": [float(row[f"m{k}"]) for k in range(1, 13)],
    })
    return result[result["total"].ne(0)].reset_index(drop=True)


def preferred_competence_turno_c(data: pd.DataFrame) -> str | None:
    if data.empty:
        return None
    populated = data.loc[data["valor_final"].ne(0), "competencia"]
    if not populated.empty:
        return str(populated.max())
    return str(data["competencia"].max())
