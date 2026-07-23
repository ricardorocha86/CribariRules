from __future__ import annotations

import html
import inspect
import json
import os

import streamlit as st

from texreview import models as schema_models
from texreview.gemini import GeminiReviewError, build_prompt_preview, review_submission
from texreview.models import ReviewReport
from texreview.report import report_to_markdown
from texreview.rules import BASELINE_RULES, DEFAULT_RULES, combine_rules, parse_rules


MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

st.set_page_config(
    page_title="CribariRules",
    page_icon="✓",
    layout="wide",
    initial_sidebar_state="auto",
)


def inject_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background:
                radial-gradient(circle at 82% 8%, rgba(211, 158, 72, .10), transparent 28rem),
                radial-gradient(circle at 12% 72%, rgba(65, 110, 112, .10), transparent 32rem),
                var(--st-background-color);
        }
        [data-testid="stHeader"] {
            background: rgba(13, 18, 22, .78);
            backdrop-filter: blur(14px);
        }
        [data-testid="stSidebar"] {
            border-right: 1px solid rgba(211, 158, 72, .25);
        }
        .block-container {
            max-width: 1260px;
            padding-top: 2.4rem;
            padding-bottom: 5rem;
        }
        .hero-title {
            color: #F3ECDD;
            font-family: Georgia, "Times New Roman", serif;
            font-size: clamp(2.5rem, 5vw, 4.2rem);
            font-weight: 500;
            letter-spacing: -.055em;
            line-height: 1;
            margin: 0;
        }
        .hero-copy {
            color: #AEB7B5;
            font-size: 1rem;
            line-height: 1.65;
            max-width: 720px;
            margin: .9rem 0 1.6rem;
        }
        .hero-rule {
            height: 1px;
            background: linear-gradient(90deg, #D39E48, rgba(211,158,72,0));
            margin: .5rem 0 2rem;
        }
        .section-label {
            color: #D39E48;
            font-size: .72rem;
            font-weight: 750;
            letter-spacing: .14em;
            text-transform: uppercase;
            margin: 0 0 .4rem;
        }
        .section-title {
            color: #F3ECDD;
            font-family: Georgia, "Times New Roman", serif;
            font-size: 1.55rem;
            font-weight: 500;
            margin: 0 0 .4rem;
        }
        .model-chip {
            display: inline-flex;
            align-items: center;
            gap: .48rem;
            border: 1px solid rgba(211, 158, 72, .35);
            border-radius: 999px;
            color: #E6C98F;
            background: rgba(211, 158, 72, .08);
            font-family: "Source Code Pro", monospace;
            font-size: .76rem;
            padding: .35rem .7rem;
        }
        .model-dot {
            width: .48rem;
            height: .48rem;
            border-radius: 50%;
            background: #68B486;
            box-shadow: 0 0 0 .22rem rgba(104, 180, 134, .12);
        }
        .status-card {
            border: 1px solid rgba(255,255,255,.09);
            border-radius: 1.1rem;
            padding: 1.25rem 1.35rem;
            min-height: 138px;
            background: linear-gradient(145deg, rgba(255,255,255,.045), rgba(255,255,255,.015));
        }
        .status-card.ready {
            border-color: rgba(104,180,134,.42);
            background: linear-gradient(145deg, rgba(104,180,134,.12), rgba(104,180,134,.025));
        }
        .status-card.blocked {
            border-color: rgba(211,158,72,.42);
            background: linear-gradient(145deg, rgba(211,158,72,.12), rgba(211,158,72,.025));
        }
        .status-eyebrow {
            color: #8F9A98;
            font-size: .68rem;
            font-weight: 750;
            letter-spacing: .13em;
            text-transform: uppercase;
        }
        .status-value {
            color: #F3ECDD;
            font-family: Georgia, "Times New Roman", serif;
            font-size: 1.9rem;
            line-height: 1.1;
            margin: .5rem 0 .35rem;
        }
        .status-note {
            color: #AEB7B5;
            font-size: .84rem;
            line-height: 1.45;
        }
        .rule-meta {
            color: #8F9A98;
            font-size: .82rem;
            margin-bottom: .7rem;
        }
        .evidence-box {
            border-left: 2px solid rgba(211,158,72,.55);
            padding: .25rem 0 .25rem .85rem;
            margin: .6rem 0;
            color: #C9D0CE;
        }
        div[data-testid="stFileUploader"] {
            border: 1px dashed rgba(211,158,72,.42);
            border-radius: 1rem;
            padding: .4rem;
            background: rgba(211,158,72,.025);
        }
        div[data-testid="stMetric"] {
            border: 1px solid rgba(255,255,255,.08);
            border-radius: .9rem;
            padding: .85rem 1rem;
            background: rgba(255,255,255,.025);
        }
        .stButton > button[kind="primary"] {
            min-height: 3.25rem;
            font-weight: 750;
            letter-spacing: .02em;
        }
        .stTextArea textarea {
            line-height: 1.55;
        }
        #MainMenu, footer {visibility: hidden;}
        </style>
        """,
        unsafe_allow_html=True,
    )


def get_configured_api_key() -> str:
    try:
        secret_key = st.secrets.get("GEMINI_API_KEY", "")
    except (FileNotFoundError, KeyError):
        secret_key = ""
    return str(secret_key or os.getenv("GEMINI_API_KEY", "")).strip()


def render_sidebar() -> str:
    with st.sidebar:
        st.markdown("### Configuração")

        st.markdown(
            f'<div class="model-chip"><span class="model-dot"></span>{html.escape(MODEL_NAME)}</div>',
            unsafe_allow_html=True,
        )
        st.divider()
        st.caption("TEX e PDF obrigatórios. BIB opcional.")
        st.caption("O PDF é removido da Files API depois da revisão.")
    return get_configured_api_key()


def render_header() -> None:
    st.markdown('<h1 class="hero-title">CribariRules</h1>', unsafe_allow_html=True)
    st.markdown(
        """
        <p class="hero-copy">
            Envie os arquivos do manuscrito para verificar se ele atende às regras definidas.
        </p>
        <div class="hero-rule"></div>
        """,
        unsafe_allow_html=True,
    )


def render_input_panel(api_key: str) -> None:
    manuscript_name = st.text_input(
        "Nome do trabalho (opcional)",
        placeholder="Ex.: Artigo — versão para submissão",
    )
    uploaded_files = st.file_uploader(
        "Arquivos do manuscrito",
        type=["tex", "bib", "pdf"],
        accept_multiple_files=True,
        help="Envie pelo menos um arquivo .tex e o PDF compilado. O arquivo .bib é opcional.",
    )
    has_tex = any(file.name.lower().endswith(".tex") for file in uploaded_files or [])
    has_pdf = any(file.name.lower().endswith(".pdf") for file in uploaded_files or [])
    if uploaded_files:
        total_mb = sum(file.size for file in uploaded_files) / (1024 * 1024)
        st.caption(f"{len(uploaded_files)} arquivo(s) · {total_mb:.1f} MB")
        missing_files = []
        if not has_tex:
            missing_files.append(".tex")
        if not has_pdf:
            missing_files.append("PDF")
        if missing_files:
            st.warning(f"Falta enviar: {', '.join(missing_files)}.")

    with st.expander("Regras específicas"):
        rules_text = st.text_area(
            "Uma regra por linha",
            value=DEFAULT_RULES,
            height=320,
        )
        specific_rules = parse_rules(rules_text)
        st.caption(
            f"{len(BASELINE_RULES)} verificações básicas fixas + "
            f"{len(specific_rules)} regra(s) específica(s)"
        )

    rules = combine_rules(BASELINE_RULES, specific_rules)

    prompt_preview = build_prompt_preview(
        manuscript_name=manuscript_name or "Manuscrito sem título",
        rules=rules,
        uploaded_files=uploaded_files or [],
    )
    with st.expander("Ver prompt completo enviado ao Gemini"):
        st.code(prompt_preview, language="text", line_numbers=True)

    with st.expander("Ver modelo Pydantic do output estruturado"):
        st.code(inspect.getsource(schema_models), language="python", line_numbers=True)

    can_review = bool(api_key and rules and has_tex and has_pdf)
    if st.button(
        "Revisar manuscrito",
        type="primary",
        use_container_width=True,
        disabled=not can_review,
    ):
        if not any(file.name.lower().endswith(".tex") for file in uploaded_files):
            st.warning("Inclua pelo menos um arquivo `.tex` para iniciar a revisão.")
            return
        if not any(file.name.lower().endswith(".pdf") for file in uploaded_files):
            st.warning("Inclua o PDF compilado para iniciar a revisão.")
            return

        try:
            with st.spinner(
                "Revisando o manuscrito com o Gemini…",
                show_time=True,
                width="stretch",
            ):
                report = review_submission(
                    api_key=api_key,
                    model=MODEL_NAME,
                    manuscript_name=manuscript_name or "Manuscrito sem título",
                    rules=rules,
                    uploaded_files=uploaded_files,
                )
                st.session_state["review_report"] = report.model_dump(mode="json")
                st.session_state["review_rules"] = rules
            st.success("Revisão concluída.")
        except GeminiReviewError as exc:
            st.error(str(exc))
        except Exception as exc:  # Streamlit should show a useful message, not a raw crash.
            st.error(f"Falha ao analisar o manuscrito: {exc}")


def render_rule_assessment(item) -> None:
    status_labels = {
        "conforme": "✓ Conforme",
        "parcial": "◐ Parcial",
        "nao_conforme": "✕ Não conforme",
        "nao_verificavel": "? Não verificável",
    }
    icon = status_labels[item.status]
    with st.expander(f"{item.rule_id} · {icon} — {item.rule}", expanded=item.status != "conforme"):
        st.markdown(
            f'<div class="rule-meta">Confiança: {item.confidence}% · '
            f'Arquivos consultados: {html.escape(", ".join(item.source_files) or "não informados")}</div>',
            unsafe_allow_html=True,
        )
        st.markdown("**Parecer**")
        st.write(item.finding)
        if item.evidence:
            st.markdown("**Evidências**")
            for evidence in item.evidence:
                st.markdown(
                    f'<div class="evidence-box">{html.escape(evidence)}</div>',
                    unsafe_allow_html=True,
                )
        if item.missing:
            st.markdown("**O que falta**")
            for missing in item.missing:
                st.markdown(f"- {missing}")
        if item.recommended_action:
            st.markdown("**Ação recomendada**")
            st.info(item.recommended_action)


def render_report() -> None:
    raw_report = st.session_state.get("review_report")
    if not raw_report:
        return

    report = ReviewReport.model_validate(raw_report)
    st.markdown("---")
    st.markdown('<div class="section-title">Resultado</div>', unsafe_allow_html=True)

    card_class = "ready" if report.ready_to_submit else "blocked"
    verdict = "Pronto para submeter" if report.ready_to_submit else "Revisão necessária"
    note = (
        "Todas as regras foram atendidas."
        if report.ready_to_submit
        else "Há critérios que exigem correção ou verificação."
    )
    top_left, top_right = st.columns([1.35, 1], gap="medium")
    with top_left:
        st.markdown(
            f"""
            <div class="status-card {card_class}">
                <div class="status-eyebrow">Veredito</div>
                <div class="status-value">{verdict}</div>
                <div class="status-note">{html.escape(note)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with top_right:
        st.markdown(
            f"""
            <div class="status-card">
                <div class="status-eyebrow">Aderência global</div>
                <div class="status-value">{report.score}%</div>
                <div class="status-note">{html.escape(report.verdict)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.progress(report.score)
    counts = {
        "Conformes": sum(item.status == "conforme" for item in report.assessments),
        "Parciais": sum(item.status == "parcial" for item in report.assessments),
        "Pendentes": sum(item.status == "nao_conforme" for item in report.assessments),
        "Não verificáveis": sum(item.status == "nao_verificavel" for item in report.assessments),
    }
    metric_cols = st.columns(4)
    for column, (label, value) in zip(metric_cols, counts.items()):
        column.metric(label, value)

    st.markdown("### Síntese")
    st.write(report.executive_summary)

    if report.blocking_issues:
        st.markdown("### Bloqueios")
        for issue in report.blocking_issues:
            st.warning(issue, icon="⚠️")

    st.markdown("### Avaliação regra por regra")
    status_filter = st.segmented_control(
        "Filtrar critérios",
        options=["Todos", "Conformes", "Com pendência"],
        default="Todos",
        label_visibility="collapsed",
    )
    for assessment in report.assessments:
        if status_filter == "Conformes" and assessment.status != "conforme":
            continue
        if status_filter == "Com pendência" and assessment.status == "conforme":
            continue
        render_rule_assessment(assessment)

    if report.next_steps:
        st.markdown("### Próximos passos")
        for index, step in enumerate(report.next_steps, start=1):
            st.markdown(f"**{index:02d}.** {step}")

    if report.caveats:
        with st.expander("Limitações desta análise"):
            for caveat in report.caveats:
                st.markdown(f"- {caveat}")

    markdown_report = report_to_markdown(report)
    json_report = json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2)
    download_left, download_right = st.columns(2)
    download_left.download_button(
        "Baixar parecer em Markdown",
        data=markdown_report,
        file_name="parecer_cribari_rules.md",
        mime="text/markdown",
        use_container_width=True,
    )
    download_right.download_button(
        "Baixar dados estruturados (JSON)",
        data=json_report,
        file_name="parecer_cribari_rules.json",
        mime="application/json",
        use_container_width=True,
    )


inject_styles()
api_key = render_sidebar()
render_header()
render_input_panel(api_key)
render_report()
