from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "portal.db"


def normalize_digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def hash_secret(value: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), salt, 210_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_secret(value: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        candidate = hash_secret(value, bytes.fromhex(salt_hex)).split("$", 1)[1]
        return hmac.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError):
        return False


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS employees (
                matricula TEXT PRIMARY KEY,
                cpf_hash TEXT NOT NULL,
                nome TEXT NOT NULL,
                celular TEXT,
                ativo INTEGER NOT NULL DEFAULT 1,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT
            );

            CREATE TABLE IF NOT EXISTS remuneration (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                competencia TEXT NOT NULL,
                meta REAL NOT NULL DEFAULT 0,
                resultado_percentual REAL NOT NULL DEFAULT 0,
                valor_variavel REAL NOT NULL DEFAULT 0,
                data_pagamento TEXT,
                UNIQUE (matricula, competencia),
                FOREIGN KEY (matricula) REFERENCES employees(matricula)
            );

            CREATE TABLE IF NOT EXISTS access_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT,
                event TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS confirmations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                competencia TEXT NOT NULL,
                total REAL NOT NULL,
                confirmed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (matricula, competencia)
            );

            CREATE TABLE IF NOT EXISTS daily_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricula TEXT NOT NULL,
                nome TEXT NOT NULL,
                competencia TEXT NOT NULL,
                data_referencia TEXT NOT NULL,
                tma REAL NOT NULL DEFAULT 0,
                efc REAL NOT NULL DEFAULT 0,
                tarefas REAL NOT NULL DEFAULT 0,
                total REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                categoria TEXT,
                descricao TEXT,
                resposta TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                responded_at TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (matricula, data_referencia)
            );
            """
        )
        count = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        if count == 0:
            seed = pd.read_csv(BASE_DIR / "modelo_importacao.csv", dtype={"matricula": str, "cpf": str, "celular": str})
            import_dataframe(seed, conn=conn)


def authenticate(matricula: str, cpf: str) -> dict | None:
    matricula = str(matricula).strip()
    cpf = normalize_digits(cpf)
    with connect() as conn:
        row = conn.execute(
            "SELECT matricula, cpf_hash, nome, celular, failed_attempts, locked_until FROM employees WHERE matricula = ? AND ativo = 1",
            (matricula,),
        ).fetchone()
        now = datetime.now(timezone.utc)
        if row and row["locked_until"]:
            locked_until = datetime.fromisoformat(row["locked_until"])
            if locked_until > now:
                conn.execute("INSERT INTO access_log (matricula, event) VALUES (?, 'LOGIN_BLOQUEADO')", (matricula,))
                return None
        if row and verify_secret(cpf, row["cpf_hash"]):
            conn.execute("UPDATE employees SET failed_attempts = 0, locked_until = NULL WHERE matricula = ?", (matricula,))
            conn.execute("INSERT INTO access_log (matricula, event) VALUES (?, 'LOGIN_OK')", (matricula,))
            return {"matricula": row["matricula"], "nome": row["nome"], "celular": row["celular"]}
        if row:
            attempts = int(row["failed_attempts"] or 0) + 1
            lock = (now + timedelta(minutes=15)).isoformat() if attempts >= 5 else None
            conn.execute(
                "UPDATE employees SET failed_attempts = ?, locked_until = ? WHERE matricula = ?",
                (0 if lock else attempts, lock, matricula),
            )
        conn.execute("INSERT INTO access_log (matricula, event) VALUES (?, 'LOGIN_FALHA')", (matricula,))
    return None


def get_remuneration(matricula: str) -> pd.DataFrame:
    with connect() as conn:
        return pd.read_sql_query(
            """
            SELECT competencia, meta, resultado_percentual, valor_variavel, data_pagamento
            FROM remuneration
            WHERE matricula = ?
            ORDER BY competencia DESC
            """,
            conn,
            params=(matricula,),
        )


def save_confirmation(matricula: str, competencia: str, total: float) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO confirmations (matricula, competencia, total)
            VALUES (?, ?, ?)
            ON CONFLICT(matricula, competencia) DO UPDATE SET
                total = excluded.total,
                confirmed_at = CURRENT_TIMESTAMP
            """,
            (str(matricula), str(competencia), float(total)),
        )
        conn.execute("INSERT INTO access_log (matricula, event) VALUES (?, 'RV_CONFIRMADA')", (str(matricula),))


def get_confirmation(matricula: str, competencia: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT total, confirmed_at FROM confirmations WHERE matricula = ? AND competencia = ?",
            (str(matricula), str(competencia)),
        ).fetchone()
        return dict(row) if row else None


def get_daily_reviews(matricula: str, competencia: str) -> dict[str, dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM daily_reviews
            WHERE matricula = ? AND competencia = ?
            ORDER BY data_referencia
            """,
            (str(matricula), str(competencia)),
        ).fetchall()
    return {row["data_referencia"]: dict(row) for row in rows}


def confirm_day(
    matricula: str,
    nome: str,
    competencia: str,
    data_referencia: str,
    tma: float,
    efc: float,
    tarefas: float,
    total: float,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO daily_reviews
                (matricula, nome, competencia, data_referencia, tma, efc, tarefas, total, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMADO')
            ON CONFLICT(matricula, data_referencia) DO UPDATE SET
                nome = excluded.nome,
                competencia = excluded.competencia,
                tma = excluded.tma,
                efc = excluded.efc,
                tarefas = excluded.tarefas,
                total = excluded.total,
                status = 'CONFIRMADO',
                categoria = NULL,
                descricao = NULL,
                resposta = NULL,
                responded_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            """,
            (str(matricula), nome, competencia, data_referencia, tma, efc, tarefas, total),
        )
        conn.execute(
            "INSERT INTO access_log (matricula, event) VALUES (?, 'DIA_CONFIRMADO')",
            (str(matricula),),
        )


def save_daily_issue(
    matricula: str,
    nome: str,
    competencia: str,
    data_referencia: str,
    tma: float,
    efc: float,
    tarefas: float,
    total: float,
    categoria: str,
    descricao: str,
) -> None:
    if not descricao.strip():
        raise ValueError("Informe o problema encontrado.")
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO daily_reviews
                (matricula, nome, competencia, data_referencia, tma, efc, tarefas, total,
                 status, categoria, descricao)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDENTE', ?, ?)
            ON CONFLICT(matricula, data_referencia) DO UPDATE SET
                nome = excluded.nome,
                competencia = excluded.competencia,
                tma = excluded.tma,
                efc = excluded.efc,
                tarefas = excluded.tarefas,
                total = excluded.total,
                status = 'PENDENTE',
                categoria = excluded.categoria,
                descricao = excluded.descricao,
                resposta = NULL,
                responded_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                str(matricula), nome, competencia, data_referencia,
                tma, efc, tarefas, total, categoria, descricao.strip(),
            ),
        )
        conn.execute(
            "INSERT INTO access_log (matricula, event) VALUES (?, 'DIVERGENCIA_ENVIADA')",
            (str(matricula),),
        )


def list_daily_issues() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM daily_reviews
            WHERE status IN ('PENDENTE', 'RESPONDIDO', 'RESOLVIDO')
            ORDER BY CASE status WHEN 'PENDENTE' THEN 0 ELSE 1 END, created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def respond_daily_issue(review_id: int, resposta: str, resolved: bool = False) -> None:
    if not resposta.strip():
        raise ValueError("Digite uma resposta para o colaborador.")
    status = "RESOLVIDO" if resolved else "RESPONDIDO"
    with connect() as conn:
        conn.execute(
            """
            UPDATE daily_reviews
            SET resposta = ?, status = ?, responded_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status IN ('PENDENTE', 'RESPONDIDO', 'RESOLVIDO')
            """,
            (resposta.strip(), status, int(review_id)),
        )


def import_dataframe(frame: pd.DataFrame, conn: sqlite3.Connection | None = None) -> tuple[int, int]:
    required = {
        "matricula", "cpf", "nome", "celular", "competencia", "meta",
        "resultado_percentual", "valor_variavel", "data_pagamento",
    }
    frame = frame.copy()
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError("Colunas ausentes: " + ", ".join(sorted(missing)))

    own_conn = conn is None
    conn = conn or connect()
    employees = 0
    records = 0
    try:
        for item in frame.to_dict("records"):
            matricula = str(item["matricula"]).strip()
            cpf = normalize_digits(item["cpf"])
            if not matricula or len(cpf) != 11:
                raise ValueError(f"Matrícula/CPF inválido na matrícula {matricula or '(vazia)'}")
            current = conn.execute("SELECT cpf_hash FROM employees WHERE matricula = ?", (matricula,)).fetchone()
            cpf_hash = current["cpf_hash"] if current and verify_secret(cpf, current["cpf_hash"]) else hash_secret(cpf)
            conn.execute(
                """
                INSERT INTO employees (matricula, cpf_hash, nome, celular)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(matricula) DO UPDATE SET
                    cpf_hash = excluded.cpf_hash,
                    nome = excluded.nome,
                    celular = excluded.celular,
                    ativo = 1
                """,
                (matricula, cpf_hash, str(item["nome"]).strip(), normalize_digits(item["celular"])),
            )
            employees += 1
            conn.execute(
                """
                INSERT INTO remuneration
                    (matricula, competencia, meta, resultado_percentual, valor_variavel, data_pagamento)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(matricula, competencia) DO UPDATE SET
                    meta = excluded.meta,
                    resultado_percentual = excluded.resultado_percentual,
                    valor_variavel = excluded.valor_variavel,
                    data_pagamento = excluded.data_pagamento
                """,
                (
                    matricula,
                    str(item["competencia"]).strip(),
                    float(item["meta"]),
                    float(item["resultado_percentual"]),
                    float(item["valor_variavel"]),
                    str(item["data_pagamento"]).strip(),
                ),
            )
            records += 1
        conn.commit()
    finally:
        if own_conn:
            conn.close()
    return employees, records


def admin_password() -> str:
    return os.getenv("PORTAL_ADMIN_PASSWORD", "").strip()
