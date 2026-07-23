from __future__ import annotations

from texreview.models import ReviewReport


STATUS_LABELS = {
    "conforme": "Conforme",
    "parcial": "Parcial",
    "nao_conforme": "Não conforme",
    "nao_verificavel": "Não verificável",
}


def report_to_markdown(report: ReviewReport) -> str:
    lines = [
        f"# Parecer — {report.manuscript_name}",
        "",
        f"**Aderência:** {report.score}%",
        f"**Pronto para submeter:** {'Sim' if report.ready_to_submit else 'Não'}",
        f"**Veredito:** {report.verdict}",
        "",
        "## Síntese",
        "",
        report.executive_summary,
        "",
        "## Avaliação regra por regra",
        "",
    ]
    for item in report.assessments:
        lines.extend(
            [
                f"### {item.rule_id} — {STATUS_LABELS[item.status]}",
                "",
                f"**Regra:** {item.rule}",
                f"**Conforme:** {'Sim' if item.compliant else 'Não'}",
                f"**Confiança:** {item.confidence}%",
                "",
                item.finding,
                "",
                "**Evidências**",
            ]
        )
        lines.extend([f"- {entry}" for entry in item.evidence] or ["- Nenhuma evidência conclusiva."])
        lines.extend(["", "**Pendências**"])
        lines.extend([f"- {entry}" for entry in item.missing] or ["- Nenhuma."])
        lines.extend(
            [
                "",
                f"**Ação recomendada:** {item.recommended_action or 'Nenhuma.'}",
                "",
            ]
        )
    lines.extend(["## Bloqueios", ""])
    lines.extend([f"- {item}" for item in report.blocking_issues] or ["- Nenhum."])
    lines.extend(["", "## Próximos passos", ""])
    lines.extend([f"{index}. {item}" for index, item in enumerate(report.next_steps, start=1)] or ["1. Nenhum."])
    lines.extend(["", "## Limitações", ""])
    lines.extend([f"- {item}" for item in report.caveats] or ["- Nenhuma registrada."])
    return "\n".join(lines).strip() + "\n"
