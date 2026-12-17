from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import db
from db import (
    admin_password,
    confirm_day,
    get_daily_reviews,
    initialize,
    list_daily_issues,
    respond_daily_issue,
    save_daily_issue,
)
from sheets_source_turno_c import (
    authenticate,
    load_daily,
    load_users,
    operator_daily,
    operator_monthly,
    preferred_competence_turno_c,
)

BASE_DIR = Path(__file__).resolve().parent

# Banco separado: confirmações e divergências do Turno C não se misturam com
# as do portal dos operadores (data/portal.db).
db.DB_PATH = db.DATA_DIR / "portal_turno_c.db"
# Na tabela daily_reviews, as colunas tma/efc/tarefas guardam, no Turno C,
# pontos / valor base / multiplicador.

st.set_page_config(page_title="Remuneração Variável - Ajudantes Turno C", page_icon="📦", layout="centered")
initialize()


@st.cache_data(ttl=300, show_spinner=False)
def sheet_data() -> pd.DataFrame:
    data = load_daily()
    data.attrs["loaded_at"] = datetime.now().astimezone().strftime("%d/%m/%Y às %H:%M:%S")
    return data


@st.cache_data(ttl=300, show_spinner=False)
def users_data() -> pd.DataFrame:
    return load_users()


def pts(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def mult(value: float) -> str:
    return f"{value:.1f}x".replace(".", ",")


def brl(value: float) -> str:
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


st.markdown(
    """
    <style>
    .block-container {max-width: 760px; padding-top: 2rem;}
    .hero {background: linear-gradient(135deg,#173B57,#245C7D); color:white; padding:1.5rem;
           border-radius:16px; margin-bottom:1rem;}
    .hero h1 {margin:0; font-size:1.75rem;}
    .hero p {margin:.4rem 0 0; opacity:.9;}
    [data-testid="stMetric"] {background:white; border:1px solid #E5E7EB; padding:12px; border-radius:12px;}
    [class*="st-key-day_"] {border-bottom:1px solid #E5E7EB; padding:.2rem 0;}
    [class*="st-key-ok_"] button {background:#16803C; color:white; border-color:#16803C;}
    [class*="st-key-ok_"] button:hover {background:#11652F; color:white; border-color:#11652F;}
    [class*="st-key-issue_"] button {background:#C62828; color:white; border-color:#C62828;}
    [class*="st-key-issue_"] button:hover {background:#9F1F1F; color:white; border-color:#9F1F1F;}
    [class*="st-key-ok_"] button p, [class*="st-key-issue_"] button p {font-size:1.05rem;}
    @media (max-width: 768px) {
        .block-container {padding-left:.65rem; padding-right:.65rem; padding-top:1rem;}
        [class*="st-key-day_"] [data-testid="stHorizontalBlock"],
        .st-key-daily_header [data-testid="stHorizontalBlock"] {
            display:grid !important;
            grid-template-columns:1.35fr repeat(4, 1fr) .62fr .62fr !important;
            gap:.18rem !important;
            align-items:center !important;
        }
        [class*="st-key-day_"] [data-testid="stColumn"],
        .st-key-daily_header [data-testid="stColumn"] {
            width:auto !important;
            min-width:0 !important;
            flex:none !important;
        }
        [class*="st-key-day_"] p,
        .st-key-daily_header p {
            font-size:.68rem !important;
            white-space:nowrap !important;
            margin:0 !important;
        }
        [class*="st-key-day_"] button {
            min-height:2rem !important;
            padding:.15rem !important;
        }
        [class*="st-key-day_"] button p {font-size:.82rem !important;}
        [class*="st-key-day_"] {padding:.3rem 0;}
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown('<div class="hero"><h1>Remuneração Variável — Ajudantes</h1><p>Turno C • Consulta individual e confidencial</p></div>', unsafe_allow_html=True)

if "user" not in st.session_state:
    st.session_state.user = None
if "admin" not in st.session_state:
    st.session_state.admin = False


def logout() -> None:
    st.session_state.user = None
    st.session_state.admin = False


@st.dialog("Informar divergência")
def divergence_dialog() -> None:
    item = st.session_state.get("divergence_day")
    if not item:
        st.info("Selecione novamente o dia que deseja conferir.")
        return

    st.write(f"**Data:** {item['display_date']}")
    st.caption(f"Total apresentado: {brl(item['total'])}")
    with st.form("daily_issue_form"):
        category = st.selectbox("Onde está o problema?", ["Pontos", "Valor", "Multiplicador", "Total", "Outro"])
        description = st.text_area(
            "Descreva o problema",
            placeholder="Explique o que deveria ser corrigido neste dia.",
        )
        submitted = st.form_submit_button("Enviar divergência", type="primary", use_container_width=True)
    if submitted:
        if not description.strip():
            st.error("Descreva o problema antes de enviar.")
            return
        save_daily_issue(
            item["matricula"], item["nome"], item["competencia"], item["date"],
            item["pontos"], item["valor"], item["multiplicador"], item["total"],
            category, description,
        )
        st.session_state.pop("divergence_day", None)
        st.success("Divergência registrada. Você poderá acompanhar a resposta nesta página.")
        st.rerun()


if not st.session_state.user and not st.session_state.admin:
    employee_tab, admin_tab = st.tabs(["Funcionário", "Administrador"])

    with employee_tab:
        with st.form("login_employee"):
            matricula = st.text_input("Matrícula")
            cpf_3 = st.text_input(
                "3 primeiros dígitos do CPF",
                type="password",
                max_chars=3,
                help="Digite somente os três primeiros números do seu CPF",
            )
            submitted = st.form_submit_button("Entrar", use_container_width=True, type="primary")
        if submitted:
            user = None
            if len("".join(ch for ch in cpf_3 if ch.isdigit())) == 3:
                try:
                    user = authenticate(matricula, cpf_3, users_data())
                except Exception:
                    pass
            if user:
                st.session_state.user = user
                st.rerun()
            else:
                time.sleep(0.7)
                st.error("Matrícula ou três primeiros dígitos do CPF inválidos.")

    with admin_tab:
        with st.form("login_admin"):
            password = st.text_input("Senha administrativa", type="password")
            admin_submitted = st.form_submit_button("Acessar área administrativa", use_container_width=True)
        if admin_submitted:
            configured_admin_password = admin_password()
            if configured_admin_password and password == configured_admin_password:
                st.session_state.admin = True
                st.rerun()
            else:
                st.error("Senha administrativa inválida.")

elif st.session_state.user:
    user = st.session_state.user
    col_title, col_exit = st.columns([4, 1])
    with col_title:
        st.subheader(f"Olá, {user['nome']}")
        st.caption(f"Matrícula {user['matricula']}")
    with col_exit:
        st.button("Sair", on_click=logout, use_container_width=True)

    live_data = pd.DataFrame()
    if user.get("source") == "turno_c":
        try:
            live_data = operator_daily(user["nome"], sheet_data())
        except Exception as exc:
            st.error(f"Não foi possível atualizar os dados do Google Sheets: {exc}")

    if not live_data.empty:
        view = st.radio(
            "Consulta",
            ["Dados diários", "Histórico mensal"],
            horizontal=True,
            label_visibility="collapsed",
        )

        if view == "Histórico mensal":
            st.markdown("### Histórico mensal")
            st.caption("Valores mensais fechados na aba do Turno C.")
            try:
                history = operator_monthly(user["matricula"], users_data())
            except Exception as exc:
                st.error(f"Não foi possível consultar o histórico: {exc}")
                st.stop()

            if history.empty:
                st.info("Ainda não há fechamento mensal disponível para você.")
            else:
                st.dataframe(
                    history[["mes_nome", "total"]].rename(columns={"mes_nome": "Mês", "total": "Total"}),
                    hide_index=True,
                    use_container_width=True,
                    column_config={"Total": st.column_config.NumberColumn(format="R$ %.2f")},
                )
            st.stop()

        competences = sorted(live_data["competencia"].unique(), reverse=True)
        initial_competence = preferred_competence_turno_c(live_data)
        initial_index = competences.index(initial_competence) if initial_competence in competences else 0
        competence_col, refresh_col = st.columns([2, 1], vertical_alignment="bottom")
        with competence_col:
            competence = st.selectbox("Competência", competences, index=initial_index)
        with refresh_col:
            if st.button("🔄 Atualizar dados", use_container_width=True, help="Buscar agora os dados mais recentes da planilha"):
                sheet_data.clear()
                users_data.clear()
                st.rerun()
        loaded_at = sheet_data().attrs.get("loaded_at")
        if loaded_at:
            st.caption(f"Última atualização da planilha: {loaded_at}")
        month = live_data[live_data["competencia"] == competence].copy()
        total_points = float(month["pontos"].sum())
        total_base = float(month["valor"].sum())
        total = float(month["valor_final"].sum())

        st.caption(user.get("funcao", "Ajudante - Turno C"))
        c1, c2, c3 = st.columns(3)
        c1.metric("Total de pontos", pts(total_points))
        c2.metric("Valor base", brl(total_base))
        c3.metric("Total da RV", brl(total))
        st.caption(
            "Faixas do multiplicador: 17.000 pontos = 1,2x • 20.000 = 1,5x • "
            "25.000 = 2x • 30.000 = 3x"
        )

        st.markdown("### Conferência diária")
        st.caption("Use 👍 para confirmar ou 👎 para informar uma divergência.")
        reviews = get_daily_reviews(user["matricula"], competence)

        with st.container(key="daily_header"):
            header = st.columns([1.35, 1, 1, 1, 1, .62, .62])
            for column, label in zip(header, ["Data", "Pontos", "Valor", "Mult.", "Total", "", ""]):
                column.markdown(f"**{label}**")

        for row in month.sort_values("data").itertuples():
            date_key = row.data.strftime("%Y-%m-%d")
            display_date = row.data.strftime("%d/%m/%Y")
            review = reviews.get(date_key)
            with st.container(key=f"day_{date_key}"):
                date_col, points_col, value_col, mult_col, total_col, ok_col, issue_col = st.columns(
                    [1.35, 1, 1, 1, 1, .62, .62], vertical_alignment="center"
                )
                date_col.write(display_date)
                points_col.write(pts(float(row.pontos)))
                value_col.write(brl(float(row.valor)))
                mult_col.write(mult(float(row.multiplicador)))
                total_col.write(brl(float(row.valor_final)))

                if not review:
                    if ok_col.button("👍", key=f"ok_{date_key}", help="Os valores deste dia estão corretos", use_container_width=True):
                        confirm_day(
                            user["matricula"], user["nome"], competence, date_key,
                            float(row.pontos), float(row.valor), float(row.multiplicador),
                            float(row.valor_final),
                        )
                        st.rerun()
                    if issue_col.button("👎", key=f"issue_{date_key}", help="Informar uma divergência neste dia", use_container_width=True):
                        st.session_state.divergence_day = {
                            "matricula": user["matricula"], "nome": user["nome"],
                            "competencia": competence, "date": date_key,
                            "display_date": display_date, "pontos": float(row.pontos),
                            "valor": float(row.valor), "multiplicador": float(row.multiplicador),
                            "total": float(row.valor_final),
                        }
                        divergence_dialog()
                elif review["status"] == "CONFIRMADO":
                    ok_col.markdown("✅")
                    issue_col.caption("OK")
                else:
                    status_label = {
                        "PENDENTE": "Divergência enviada — aguardando resposta",
                        "RESPONDIDO": "Respondido",
                        "RESOLVIDO": "Resolvido",
                    }.get(review["status"], review["status"])
                    ok_col.markdown("⚠️")
                    issue_col.caption(review["status"].title())
                    st.warning(status_label)
                    st.write(f"**Problema informado ({review['categoria']}):** {review['descricao']}")
                    if review.get("resposta"):
                        st.info(f"**Resposta:** {review['resposta']}")

        st.stop()

    st.info("Ainda não há dados do Turno C disponíveis para você.")

else:
    col_title, col_exit = st.columns([4, 1])
    with col_title:
        st.subheader("Área administrativa")
    with col_exit:
        st.button("Sair", on_click=logout, use_container_width=True)
    st.warning("Protótipo: altere a senha administrativa antes de publicar.")

    st.markdown("### Divergências dos ajudantes")
    issues = list_daily_issues()
    if not issues:
        st.info("Nenhuma divergência registrada.")
    else:
        pending_count = sum(item["status"] == "PENDENTE" for item in issues)
        st.caption(f"{pending_count} pendente(s) de resposta • {len(issues)} registro(s) no total")
        for issue in issues:
            status_label = {
                "PENDENTE": "Pendente",
                "RESPONDIDO": "Respondido",
                "RESOLVIDO": "Resolvido",
            }.get(issue["status"], issue["status"])
            title = f"{status_label} — {issue['nome']} — {issue['data_referencia']}"
            with st.expander(title, expanded=issue["status"] == "PENDENTE"):
                st.caption(f"Matrícula {issue['matricula']} • Competência {issue['competencia']}")
                st.write(f"**Item indicado:** {issue['categoria']}")
                st.write(f"**Problema:** {issue['descricao']}")
                st.write(
                    f"**Valores do dia:** Pontos {pts(issue['tma'])} • Valor {brl(issue['efc'])} • "
                    f"Multiplicador {mult(issue['tarefas'])} • Total {brl(issue['total'])}"
                )
                if issue.get("resposta"):
                    st.info(f"Resposta atual: {issue['resposta']}")
                with st.form(f"response_{issue['id']}"):
                    response = st.text_area(
                        "Resposta ao colaborador",
                        value=issue.get("resposta") or "",
                        key=f"response_text_{issue['id']}",
                    )
                    resolved = st.checkbox("Marcar como resolvido", key=f"resolved_{issue['id']}")
                    if st.form_submit_button("Salvar resposta", type="primary"):
                        try:
                            respond_daily_issue(issue["id"], response, resolved)
                            st.success("Resposta salva.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))


st.divider()
st.caption("Protótipo interno • Dados fictícios • Não utilizar em produção sem validação do TI/RH")
