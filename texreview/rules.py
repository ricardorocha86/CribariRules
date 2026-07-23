from __future__ import annotations

import re


BASELINE_RULES = [
    "O texto deve estar correto em português, sem erros de ortografia, acentuação, pontuação, regência, concordância nominal ou verbal.",
    "A redação deve usar linguagem acadêmica clara, objetiva, coesa e formal, sem ambiguidades, repetições desnecessárias, coloquialismos ou períodos excessivamente confusos.",
    "A terminologia técnica, as siglas, os símbolos e a notação matemática devem ser definidos no primeiro uso e permanecer consistentes em todo o manuscrito.",
    "Toda figura e toda tabela citada no texto deve existir; toda figura e toda tabela inserida no manuscrito deve ser citada no texto; numeração, legenda e rótulo devem estar consistentes.",
    "Toda citação feita no texto deve possuir uma entrada correspondente na bibliografia, e toda entrada incluída na bibliografia deve ser citada no texto.",
    "Todas as referências cruzadas, citações e rótulos LaTeX devem resolver corretamente, sem marcadores indefinidos como ??, chaves ausentes ou rótulos duplicados.",
    "Título, resumo, introdução, objetivo, método, resultados, discussão e conclusão devem ser coerentes entre si; a conclusão deve responder ao objetivo e não introduzir resultados novos.",
    "Métodos, dados, métricas, unidades, amostras e procedimentos estatísticos devem estar descritos com precisão suficiente para compreensão e, quando aplicável, reprodução.",
    "Não devem permanecer marcas de rascunho, comentários ao autor, TODOs, texto provisório, trechos vazios ou instruções do template no manuscrito final.",
    "O PDF final deve estar legível e visualmente íntegro, sem conteúdo cortado, sobreposto, desalinhado, fora das margens ou com figuras, tabelas e equações ilegíveis.",
]


DEFAULT_RULES = """Todas as figuras devem ser quadradas (proporção 1:1).
As referências cruzadas devem usar \\autoref, nunca referências numéricas digitadas manualmente.
O método estatístico deve ser descrito com hipótese, nível de significância e software utilizado.
A conclusão deve responder explicitamente ao objetivo declarado na introdução."""

PREFIX_PATTERN = re.compile(
    r"^\s*(?:[-*•–—]\s+|\d+[\.\)]\s+|[A-Za-z][\.\)]\s+|\[[ xX]\]\s*)"
)


def parse_rules(text: str) -> list[str]:
    """Turn one-rule-per-line text into a clean, de-duplicated rule list."""
    rules: list[str] = []
    seen: set[str] = set()
    for raw_line in text.splitlines():
        line = PREFIX_PATTERN.sub("", raw_line).strip()
        if not line:
            continue
        normalized = re.sub(r"\s+", " ", line).casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        rules.append(line)
    return rules


def combine_rules(baseline: list[str], specific: list[str]) -> list[str]:
    """Combine fixed and user rules while avoiding exact duplicates."""
    return parse_rules("\n".join([*baseline, *specific]))
