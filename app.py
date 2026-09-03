from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from db import (
    admin_password,
    confirm_day,
    get_daily_reviews,
    get_remuneration,
    import_dataframe,
    initialize,
    list_daily_issues,
    respond_daily_issue,
    save_daily_issue,
)
from sheets_source import (
    authenticate_from_sheet,
    closed_history_for_operator,
    load_closed_history,
    load_operator_data,
    operator_history,
)

BASE_DIR = Path(__file__).resolve().parent


st.set_page_config(page_title="Remuneração Variável", page_icon="📊", layout="centered")
initialize()


@st.cache_data(ttl=300, show_spinner=False)
def sheet_data() -> pd.DataFrame:
    data = load_operator_data()
    data.attrs["loaded_at"] = datetime.now().astimezone().strftime("%d/%m/%Y às %H:%M:%S")
    return data


@st.cache_data(ttl=300, show_spinner=False)
def closed_history_data() -> pd.DataFrame:
    return load_closed_history()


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

st.markdown('<div class="hero"><h1>Remuneração Variável</h1><p>Consulta individual e confidencial</p></div>', unsafe_allow_html=True)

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
        category = st.selectbox("Onde está o problema?", ["TMA", "EFC", "Tarefas", "Total", "Outro"])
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
            item["tma"], item["efc"], item["tasks"], item["total"],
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
                    user = authenticate_from_sheet(matricula, cpf_3, sheet_data())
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
    if user.get("source") == "sheets":
        try:
            live_data = operator_history(user["matricula"], sheet_data())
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
            st.caption("Valores mensais já fechados na planilha de histórico.")
            try:
                history = closed_history_for_operator(user["nome"], closed_history_data())
            except Exception as exc:
                st.error(f"Não foi possível consultar o histórico: {exc}")
                st.stop()

            if history.empty:
                st.info("Ainda não há fechamento mensal disponível para você.")
            else:
                shown_history = history[["mes_nome", "tma", "efc", "tarefas", "total"]].rename(
                    columns={
                        "mes_nome": "Mês",
                        "tma": "TMA",
                        "efc": "EFC / EFD",
                        "tarefas": "Tarefas",
                        "total": "Total",
                    }
                )
                st.dataframe(
                    shown_history,
                    hide_index=True,
                    use_container_width=True,
                    column_config={
                        "TMA": st.column_config.NumberColumn(format="R$ %.2f"),
                        "EFC / EFD": st.column_config.NumberColumn(format="R$ %.2f"),
                        "Tarefas": st.column_config.NumberColumn(format="R$ %.2f"),
                        "Total": st.column_config.NumberColumn(format="R$ %.2f"),
                    },
                )
            st.stop()

        competences = sorted(live_data["competencia"].unique(), reverse=True)
        competence_col, refresh_col = st.columns([2, 1], vertical_alignment="bottom")
        with competence_col:
            competence = st.selectbox("Competência", competences)
        with refresh_col:
            if st.button("🔄 Atualizar dados", use_container_width=True, help="Buscar agora os dados mais recentes da planilha"):
                sheet_data.clear()
                st.rerun()
        loaded_at = sheet_data().attrs.get("loaded_at")
        if loaded_at:
            st.caption(f"Última atualização da planilha: {loaded_at}")
        month = live_data[live_data["competencia"] == competence].copy()
        task_count = int(month["quantidade_tarefas"].max())
        total_tma = float(month["tma"].sum())
        total_efc = float(month["efc"].sum())
        total_tasks = float(month["tarefas_valor"].sum())
        total = float(month["valor_diario"].sum())

        st.caption(user.get("funcao", "Operador"))
        st.metric("Total de tarefas realizadas", f"{task_count:,}".replace(",", "."))
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("TMA", brl(total_tma))
        c2.metric("EFC", brl(total_efc))
        c3.metric("Tarefas", brl(total_tasks))
        c4.metric("Total da RV", brl(total))

        st.markdown("### Conferência diária")
        st.caption("Use 👍 para confirmar ou 👎 para informar uma divergência.")
        reviews = get_daily_reviews(user["matricula"], competence)

        with st.container(key="daily_header"):
            header = st.columns([1.35, 1, 1, 1, 1, .62, .62])
            for column, label in zip(header, ["Data", "TMA", "EFC", "Tarefas", "Total", "", ""]):
                column.markdown(f"**{label}**")

        for row in month.sort_values("data").itertuples():
            date_key = row.data.strftime("%Y-%m-%d")
            display_date = row.data.strftime("%d/%m/%Y")
            review = reviews.get(date_key)
            with st.container(key=f"day_{date_key}"):
                date_col, tma_col, efc_col, tasks_col, total_col, ok_col, issue_col = st.columns(
                    [1.35, 1, 1, 1, 1, .62, .62], vertical_alignment="center"
                )
                date_col.write(display_date)
                tma_col.write(brl(float(row.tma)))
                efc_col.write(brl(float(row.efc)))
                tasks_col.write(brl(float(row.tarefas_valor)))
                total_col.write(brl(float(row.valor_diario)))

                if not review:
                    if ok_col.button("👍", key=f"ok_{date_key}", help="Os valores deste dia estão corretos", use_container_width=True):
                        confirm_day(
                            user["matricula"], user["nome"], competence, date_key,
                            float(row.tma), float(row.efc), float(row.tarefas_valor),
                            float(row.valor_diario),
                        )
                        st.rerun()
                    if issue_col.button("👎", key=f"issue_{date_key}", help="Informar uma divergência neste dia", use_container_width=True):
                        st.session_state.divergence_day = {
                            "matricula": user["matricula"], "nome": user["nome"],
                            "competencia": competence, "date": date_key,
                            "display_date": display_date, "tma": float(row.tma),
                            "efc": float(row.efc), "tasks": float(row.tarefas_valor),
                            "total": float(row.valor_diario),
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

    data = get_remuneration(user["matricula"])
    if data.empty:
        st.info("Ainda não há remuneração disponível para sua matrícula.")
    else:
        current = data.iloc[0]
        st.markdown(f"### Competência {current['competencia']}")
        c1, c2 = st.columns(2)
        c1.metric("Meta", brl(float(current["meta"])))
        c2.metric("Resultado", f"{float(current['resultado_percentual']):.1f}%")
        st.metric("Remuneração variável", brl(float(current["valor_variavel"])))
        st.caption(f"Data prevista de pagamento: {current['data_pagamento']}")

        st.markdown("### Histórico")
        shown = data.rename(columns={
            "competencia": "Competência",
            "meta": "Meta",
            "resultado_percentual": "Resultado (%)",
            "valor_variavel": "Valor variável",
            "data_pagamento": "Pagamento",
        })
        st.dataframe(
            shown,
            hide_index=True,
            use_container_width=True,
            column_config={
                "Meta": st.column_config.NumberColumn(format="R$ %.2f"),
                "Resultado (%)": st.column_config.NumberColumn(format="%.1f%%"),
                "Valor variável": st.column_config.NumberColumn(format="R$ %.2f"),
            },
        )

else:
    col_title, col_exit = st.columns([4, 1])
    with col_title:
        st.subheader("Área administrativa")
    with col_exit:
        st.button("Sair", on_click=logout, use_container_width=True)
    st.warning("Protótipo: altere a senha administrativa antes de publicar.")

    st.markdown("### Divergências dos operadores")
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
                st.write(f"**Meta indicada:** {issue['categoria']}")
                st.write(f"**Problema:** {issue['descricao']}")
                st.write(
                    f"**Valores do dia:** TMA {brl(issue['tma'])} • EFC {brl(issue['efc'])} • "
                    f"Tarefas {brl(issue['tarefas'])} • Total {brl(issue['total'])}"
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
    st.markdown("### Importação da base mensal")
    uploaded = st.file_uploader("Importar base mensal", type=["csv"])
    st.download_button(
        "Baixar modelo CSV",
        data=(BASE_DIR / "modelo_importacao.csv").read_bytes(),
        file_name="modelo_remuneracao.csv",
        mime="text/csv",
    )
    if uploaded is not None:
        try:
            frame = pd.read_csv(uploaded, dtype={"matricula": str, "cpf": str, "celular": str})
            st.dataframe(frame.head(20), hide_index=True, use_container_width=True)
            if st.button("Confirmar importação", type="primary"):
                employees, records = import_dataframe(frame)
                st.success(f"Importação concluída: {employees} funcionário(s) e {records} registro(s).")
        except Exception as exc:
            st.error(f"Não foi possível ler a base: {exc}")

st.divider()
st.caption("Protótipo interno • Dados fictícios • Não utilizar em produção sem validação do TI/RH")
