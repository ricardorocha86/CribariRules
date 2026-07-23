from __future__ import annotations

import json
import mimetypes
import re
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol

from google import genai
from google.genai import types
from pydantic import ValidationError

from texreview.models import ReviewReport, RuleAssessment


TEXT_EXTENSIONS = {".tex", ".bib"}
MEDIA_MIME_TYPES = {
    ".pdf": "application/pdf",
}
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_TEXT_CHARS = 4_000_000

SYSTEM_INSTRUCTION = """
Você é um orientador de doutorado extremamente criterioso e um revisor técnico de
manuscritos LaTeX. Sua função é auditar, sem complacência, um conjunto de arquivos
contra uma lista fechada de regras fornecida pelo usuário.

Princípios obrigatórios:
- Avalie cada regra exatamente uma vez e preserve seu identificador e texto.
- Faça revisão linguística completa do português: ortografia, gramática, pontuação,
  concordância, regência, clareza, coesão e adequação à linguagem acadêmica.
- Confira relações nos dois sentidos: figuras/tabelas citadas devem existir e as
  existentes devem ser citadas; citações devem existir na bibliografia e todas as
  entradas bibliográficas incluídas devem ser citadas no texto.
- Verifique referências cruzadas, rótulos, consistência estrutural, vestígios de
  rascunho e integridade visual do PDF.
- Cruze fontes TeX/BibTeX com o PDF compilado; não conclua com base em um
  único arquivo quando outra evidência estiver disponível.
- Cite evidências verificáveis: arquivo, comando LaTeX, seção, figura, tabela ou
  aspecto visual. Nunca invente número de linha, página ou conteúdo.
- Use "nao_verificavel" quando os arquivos não permitirem comprovar a regra.
- "compliant" só pode ser true quando a regra estiver totalmente atendida.
- "ready_to_submit" só pode ser true quando todas as regras estiverem conformes.
- Diferencie problemas bloqueadores de melhorias opcionais.
- Escreva em português brasileiro, com tom técnico, direto e construtivo.
- Toda saída textual deve usar português brasileiro em UTF-8, com acentuação
  gráfica completa. Nunca translitere para ASCII: escreva "síntese", "avaliação",
  "referência", "correção" e "não", jamais "sintese", "avaliacao",
  "referencia", "correcao" ou "nao".
"""

ACCENT_REPAIR_INSTRUCTION = """
Você é um revisor ortográfico de português brasileiro. Receberá um parecer em JSON.
Corrija exclusivamente a ortografia e a acentuação gráfica dos textos em linguagem
natural que tenham sido transliterados para ASCII.

Regras invioláveis:
- Preserve exatamente a estrutura e todos os campos do JSON.
- Não altere fatos, conclusões, evidências, ações, ordem ou quantidade de itens.
- Não altere identificadores, status, booleanos, percentuais ou nomes de arquivos.
- Não altere comandos LaTeX, chaves de citação, rótulos, fórmulas ou trechos de código.
- Use português brasileiro em UTF-8 com todos os diacríticos corretos.
"""

PORTUGUESE_DIACRITICS = frozenset("áàâãéêíóôõúüç")
ASCII_PORTUGUESE_MARKERS = (
    " nao ",
    " revisao",
    " citacao",
    " portugues",
    " conclusao",
    " avaliacao",
    " referencia",
    " correca",
    " academica",
    " sintese",
    " secao",
    " analise",
    " metodologica",
)


class UploadedFileLike(Protocol):
    name: str
    size: int
    type: str

    def getvalue(self) -> bytes: ...


class GeminiReviewError(RuntimeError):
    """User-facing error raised when Gemini cannot produce a valid review."""


@dataclass(frozen=True)
class PreparedReview:
    prompt: str
    media_files: list[UploadedFileLike]
    manifest: list[str]


def _safe_filename(name: str) -> str:
    cleaned = Path(name).name.replace("\x00", "")
    return cleaned or "arquivo"


def _api_safe_filename(name: str) -> str:
    """Create an ASCII-only filename for multipart uploads on Windows."""
    original = _safe_filename(name)
    suffix = Path(original).suffix.lower()
    stem = Path(original).stem
    ascii_stem = (
        unicodedata.normalize("NFKD", stem)
        .encode("ascii", errors="ignore")
        .decode("ascii")
    )
    ascii_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_stem).strip("._-")
    ascii_suffix = re.sub(r"[^a-z0-9.]+", "", suffix)
    return f"{ascii_stem[:100] or 'documento'}{ascii_suffix or '.pdf'}"


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _build_prompt(manuscript_name: str, rules: list[str], source_bundle: str, manifest: list[str]) -> str:
    indexed_rules = "\n".join(f"R{index:02d}: {rule}" for index, rule in enumerate(rules, start=1))
    return f"""
AUDITORIA EDITORIAL DO MANUSCRITO

Identificação: {manuscript_name}

REGRAS OBRIGATÓRIAS
{indexed_rules}

ARQUIVOS DISPONÍVEIS
{chr(10).join(f"- {name}" for name in manifest)}

FONTES TEXTUAIS
{source_bundle}

TAREFA
1. Examine todo o material fornecido como um único dossiê.
2. Produza exatamente {len(rules)} avaliações, na mesma ordem das regras R01 a R{len(rules):02d}.
3. Para cada regra, informe status, booleano de conformidade, confiança, evidências,
   lacunas, ação recomendada e arquivos-fonte.
4. Depois, sintetize bloqueios e próximos passos em ordem de prioridade.
5. Não trate ausência de evidência como conformidade.
""".strip()


def _prepare_review(
    manuscript_name: str,
    rules: list[str],
    files: list[UploadedFileLike],
) -> PreparedReview:
    text_sections: list[str] = []
    media_files: list[UploadedFileLike] = []
    manifest: list[str] = []
    for file in files:
        safe_name = _safe_filename(file.name)
        manifest.append(safe_name)
        extension = Path(safe_name).suffix.lower()
        if extension in TEXT_EXTENSIONS:
            decoded = _decode_text(file.getvalue())
            text_sections.append(
                f"\n===== INÍCIO: {safe_name} =====\n{decoded}\n===== FIM: {safe_name} ====="
            )
        elif extension in MEDIA_MIME_TYPES:
            media_files.append(file)

    source_bundle = "\n".join(text_sections)
    if len(source_bundle) > MAX_TEXT_CHARS:
        raise GeminiReviewError("As fontes textuais excedem o limite de 4 milhões de caracteres.")

    return PreparedReview(
        prompt=_build_prompt(manuscript_name, rules, source_bundle, manifest),
        media_files=media_files,
        manifest=manifest,
    )


def build_prompt_preview(
    *,
    manuscript_name: str,
    rules: list[str],
    uploaded_files: Iterable[UploadedFileLike],
) -> str:
    """Return a faithful, human-readable view of every part sent to Gemini."""
    prepared = _prepare_review(manuscript_name, rules, list(uploaded_files))
    media_names = {_safe_filename(file.name) for file in prepared.media_files}
    attachments = "\n".join(
        f"- {name} ({'anexo multimodal' if name in media_names else 'incluído no texto do prompt'})"
        for name in prepared.manifest
    )
    if not attachments:
        attachments = "- Nenhum arquivo selecionado."
    return (
        "[INSTRUÇÃO DE SISTEMA]\n"
        f"{SYSTEM_INSTRUCTION.strip()}\n\n"
        "[MENSAGEM DO USUÁRIO]\n"
        f"{prepared.prompt}\n\n"
        "[ANEXOS ENVIADOS SEPARADAMENTE]\n"
        f"{attachments}"
    )


def _wait_until_ready(client: genai.Client, uploaded_file, timeout_seconds: int = 90):
    deadline = time.monotonic() + timeout_seconds
    current = uploaded_file
    while "PROCESSING" in str(getattr(current, "state", "")).upper():
        if time.monotonic() >= deadline:
            raise GeminiReviewError(f"O Gemini demorou demais para processar {uploaded_file.name}.")
        time.sleep(1.5)
        current = client.files.get(name=uploaded_file.name)
    if "FAILED" in str(getattr(current, "state", "")).upper():
        raise GeminiReviewError(f"O Gemini não conseguiu processar {uploaded_file.name}.")
    return current


def _align_and_finalize(report: ReviewReport, rules: list[str]) -> ReviewReport:
    by_id = {item.rule_id.upper(): item for item in report.assessments}
    aligned: list[RuleAssessment] = []
    for index, rule in enumerate(rules, start=1):
        rule_id = f"R{index:02d}"
        item = by_id.get(rule_id)
        if item is None:
            item = RuleAssessment(
                rule_id=rule_id,
                rule=rule,
                status="nao_verificavel",
                compliant=False,
                confidence=0,
                finding="O modelo não devolveu uma avaliação válida para esta regra.",
                evidence=[],
                missing=["A regra precisa ser revisada manualmente."],
                recommended_action="Verificar este critério antes da submissão.",
                source_files=[],
            )
        else:
            item = item.model_copy(
                update={
                    "rule_id": rule_id,
                    "rule": rule,
                    "compliant": item.status == "conforme" and item.compliant,
                }
            )
        aligned.append(item)

    weights = {"conforme": 1.0, "parcial": 0.5, "nao_conforme": 0.0, "nao_verificavel": 0.0}
    score = round(100 * sum(weights[item.status] for item in aligned) / max(len(aligned), 1))
    ready = bool(aligned) and all(item.status == "conforme" and item.compliant for item in aligned)
    verdict = (
        "Todos os critérios foram atendidos; o dossiê está apto para submissão."
        if ready
        else "O manuscrito ainda requer ajustes antes da submissão."
    )
    return report.model_copy(
        update={
            "assessments": aligned,
            "score": score,
            "ready_to_submit": ready,
            "verdict": verdict,
        }
    )


def _generated_report_text(report: ReviewReport) -> str:
    """Collect only prose generated by the model, excluding identifiers and filenames."""
    parts = [
        report.verdict,
        report.executive_summary,
        *report.blocking_issues,
        *report.next_steps,
        *report.caveats,
    ]
    for assessment in report.assessments:
        parts.extend(
            [
                assessment.finding,
                assessment.recommended_action,
                *assessment.evidence,
                *assessment.missing,
            ]
        )
    return f" {' '.join(parts).casefold()} "


def _needs_accent_repair(report: ReviewReport) -> bool:
    text = _generated_report_text(report)
    diacritic_count = sum(char in PORTUGUESE_DIACRITICS for char in text)
    ascii_marker_count = sum(marker in text for marker in ASCII_PORTUGUESE_MARKERS)
    return diacritic_count < 2 and ascii_marker_count >= 2


def _repair_portuguese_accents(
    client: genai.Client,
    model: str,
    report: ReviewReport,
) -> ReviewReport:
    response = client.models.generate_content(
        model=model,
        contents=report.model_dump_json(indent=2),
        config=types.GenerateContentConfig(
            system_instruction=ACCENT_REPAIR_INSTRUCTION,
            temperature=0,
            response_mime_type="application/json",
            response_schema=ReviewReport,
        ),
    )
    if not response.text:
        raise GeminiReviewError("O Gemini não retornou a revisão ortográfica do parecer.")
    try:
        repaired = ReviewReport.model_validate_json(response.text)
    except (ValidationError, json.JSONDecodeError) as exc:
        raise GeminiReviewError(
            "O Gemini retornou a revisão ortográfica fora da estrutura esperada."
        ) from exc

    # These fields are identifiers, not prose, and must be byte-for-byte stable.
    return repaired.model_copy(
        update={
            "manuscript_name": report.manuscript_name,
            "files_reviewed": report.files_reviewed,
        }
    )


def review_submission(
    *,
    api_key: str,
    model: str,
    manuscript_name: str,
    rules: list[str],
    uploaded_files: Iterable[UploadedFileLike],
) -> ReviewReport:
    files = list(uploaded_files)
    if not api_key:
        raise GeminiReviewError("Informe uma chave válida da API Gemini.")
    if not rules:
        raise GeminiReviewError("Informe pelo menos uma regra.")
    if not files:
        raise GeminiReviewError("Envie pelo menos um arquivo do manuscrito.")
    extensions = {Path(_safe_filename(file.name)).suffix.lower() for file in files}
    if ".tex" not in extensions:
        raise GeminiReviewError("Envie pelo menos um arquivo .tex.")
    if ".pdf" not in extensions:
        raise GeminiReviewError("Envie o PDF compilado do manuscrito.")

    total_bytes = sum(file.size for file in files)
    if total_bytes > MAX_TOTAL_BYTES:
        raise GeminiReviewError("O conjunto excede 100 MB. Reduza os arquivos e tente novamente.")

    prepared = _prepare_review(manuscript_name, rules, files)

    client = genai.Client(api_key=api_key)
    remote_files = []
    try:
        with tempfile.TemporaryDirectory(prefix="cribari-rules-") as temp_dir:
            for index, file in enumerate(prepared.media_files, start=1):
                safe_name = _safe_filename(file.name)
                upload_name = _api_safe_filename(safe_name)
                local_path = Path(temp_dir) / f"{index:03d}-{upload_name}"
                local_path.write_bytes(file.getvalue())
                extension = local_path.suffix.lower()
                mime_type = MEDIA_MIME_TYPES.get(
                    extension,
                    file.type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
                )
                remote = client.files.upload(
                    file=local_path,
                    config={"mime_type": mime_type, "display_name": upload_name},
                )
                remote_files.append(_wait_until_ready(client, remote))

        contents = [prepared.prompt, *remote_files]
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=ReviewReport,
            ),
        )
        if not response.text:
            raise GeminiReviewError("O Gemini não retornou conteúdo para o parecer.")
        try:
            report = ReviewReport.model_validate_json(response.text)
        except (ValidationError, json.JSONDecodeError) as exc:
            raise GeminiReviewError("O Gemini retornou um parecer fora da estrutura esperada.") from exc
        if _needs_accent_repair(report):
            report = _repair_portuguese_accents(client, model, report)
        return _align_and_finalize(report, rules)
    except GeminiReviewError:
        raise
    except Exception as exc:
        message = str(exc)
        if "API_KEY" in message.upper() or "401" in message or "403" in message:
            raise GeminiReviewError("A chave Gemini foi recusada. Confira a GEMINI_API_KEY.") from exc
        if "429" in message or "RESOURCE_EXHAUSTED" in message:
            raise GeminiReviewError("O limite de uso da API Gemini foi atingido. Tente novamente em instantes.") from exc
        if "404" in message or "NOT_FOUND" in message:
            raise GeminiReviewError(
                f"O modelo {model} não está disponível para esta chave/região. "
                "Defina GEMINI_MODEL com um modelo compatível."
            ) from exc
        raise GeminiReviewError(f"Falha na comunicação com o Gemini: {message}") from exc
    finally:
        for remote in remote_files:
            try:
                client.files.delete(name=remote.name)
            except Exception:
                pass
