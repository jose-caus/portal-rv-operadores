from __future__ import annotations

import re
import unicodedata
from datetime import datetime

import pandas as pd


SHEET_ID = "1yup_xOJkY91WAf4uROH1-3oIKVo9nhwVUgJw-XJfsas"
SHEET_GID = "1434024293"
CSV_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={SHEET_GID}"
HISTORY_GID = "1358850378"
HISTORY_CSV_URL = (
    f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={HISTORY_GID}"
)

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


def integer(value: object) -> int:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return 0
    text = str(value).strip().replace(".", "").replace(",", ".")
    try:
        return int(float(text))
    except ValueError:
        return 0


def normalized_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.upper().split())


def load_operator_data(url: str = CSV_URL) -> pd.DataFrame:
    raw = pd.read_csv(url, header=None, dtype=str)
    if raw.shape[1] < 11:
        raise ValueError("A aba BOT OPERADOR não possui as colunas esperadas.")

    blocks: list[pd.DataFrame] = []
    header_rows = raw.index[
        raw.iloc[:, 1].fillna("").astype(str).str.strip().str.lower().str.startswith("usu")
    ].tolist()

    for position, header_row in enumerate(header_rows):
        next_header = header_rows[position + 1] if position + 1 < len(header_rows) else len(raw)
        summary_row = raw.iloc[header_row - 1] if header_row > 0 else pd.Series(dtype=object)
        rows = raw.iloc[header_row + 1:next_header].copy()

        block = pd.DataFrame({
            "nome": rows.iloc[:, 1].fillna("").astype(str).str.strip(),
            "funcao": rows.iloc[:, 2].fillna("").astype(str).str.strip(),
            "matricula": rows.iloc[:, 3].map(digits),
            "cpf_3": rows.iloc[:, 4].map(digits).str[:3].str.zfill(3),
            "data": pd.to_datetime(rows.iloc[:, 5], dayfirst=True, errors="coerce"),
            "tma": rows.iloc[:, 6].map(money),
            "efc": rows.iloc[:, 7].map(money),
            "tarefas_valor": rows.iloc[:, 8].map(money),
            "total_planilha": rows.iloc[:, 10].map(money),
        })
        block = block[block["matricula"].ne("") & block["data"].notna()].copy()
        if block.empty:
            continue

        block["quantidade_tarefas"] = integer(summary_row.iloc[5] if len(summary_row) > 5 else 0)
        calculated_total = block["tma"] + block["efc"] + block["tarefas_valor"]
        block["valor_diario"] = block["total_planilha"].where(
            block["total_planilha"].ne(0) | calculated_total.eq(0), calculated_total
        )
        blocks.append(block.drop(columns=["total_planilha"]))

    if not blocks:
        raise ValueError("Nenhum bloco de operador válido foi encontrado na aba BOT OPERADOR.")

    result = pd.concat(blocks, ignore_index=True)
    result["competencia"] = result["data"].dt.strftime("%Y-%m")
    return result.sort_values(["matricula", "data"]).reset_index(drop=True)


def authenticate_from_sheet(matricula: str, cpf_3: str, data: pd.DataFrame) -> dict | None:
    matricula = digits(matricula)
    cpf_3 = digits(cpf_3)
    if len(cpf_3) != 3:
        return None
    found = data[(data["matricula"] == matricula) & (data["cpf_3"] == cpf_3)]
    if found.empty:
        return None
    row = found.iloc[-1]
    return {
        "matricula": matricula,
        "nome": row["nome"],
        "funcao": row["funcao"],
        "source": "sheets",
    }


def operator_history(matricula: str, data: pd.DataFrame) -> pd.DataFrame:
    return data[data["matricula"] == digits(matricula)].copy()


def load_closed_history(url: str = HISTORY_CSV_URL) -> pd.DataFrame:
    """Lê somente os blocos individuais MES/NOME/TMA/EFC/TAREFAS/TOTAL."""
    raw = pd.read_csv(url, header=None, dtype=str)
    blocks: list[pd.DataFrame] = []

    for row_index in range(len(raw)):
        for column_index in range(max(0, raw.shape[1] - 5)):
            header = [
                str(raw.iat[row_index, column_index + offset] or "").strip().upper()
                if not pd.isna(raw.iat[row_index, column_index + offset]) else ""
                for offset in range(6)
            ]
            if header != ["MES", "NOME", "TMA", "EFC", "TAREFAS", "TOTAL"]:
                continue

            rows = raw.iloc[
                row_index + 1:min(row_index + 13, len(raw)),
                column_index:column_index + 6,
            ].copy()
            rows.columns = ["mes", "nome", "tma", "efc", "tarefas", "total"]
            rows["mes"] = rows["mes"].map(integer)
            rows["nome"] = rows["nome"].fillna("").astype(str).str.strip()
            for column in ["tma", "efc", "tarefas", "total"]:
                rows[column] = rows[column].map(money)

            rows = rows[rows["mes"].between(1, 12) & rows["nome"].ne("")].copy()
            rows = rows[rows[["tma", "efc", "tarefas", "total"]].ne(0).any(axis=1)]
            if not rows.empty:
                blocks.append(rows)

    if not blocks:
        return pd.DataFrame(columns=["mes", "mes_nome", "nome", "tma", "efc", "tarefas", "total"])

    result = pd.concat(blocks, ignore_index=True).drop_duplicates(
        subset=["mes", "nome"], keep="last"
    )
    result["mes_nome"] = result["mes"].map(MONTH_NAMES)
    result["nome_normalizado"] = result["nome"].map(normalized_name)
    return result.sort_values(["nome_normalizado", "mes"]).reset_index(drop=True)


def closed_history_for_operator(nome: str, data: pd.DataFrame) -> pd.DataFrame:
    if data.empty:
        return data.copy()
    return data[data["nome_normalizado"] == normalized_name(nome)].copy()
