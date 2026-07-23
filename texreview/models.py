from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


RuleStatus = Literal["conforme", "parcial", "nao_conforme", "nao_verificavel"]


class RuleAssessment(BaseModel):
    rule_id: str = Field(description="Identificador exato da regra, como R01.")
    rule: str = Field(description="Texto integral da regra avaliada.")
    status: RuleStatus = Field(description="Resultado objetivo da avaliação.")
    compliant: bool = Field(description="True somente quando a regra está totalmente atendida.")
    confidence: int = Field(ge=0, le=100, description="Confiança da avaliação em percentual.")
    finding: str = Field(description="Parecer técnico curto, específico e fundamentado.")
    evidence: list[str] = Field(description="Evidências concretas encontradas nos arquivos.")
    missing: list[str] = Field(description="Itens ausentes ou inadequados para cumprir a regra.")
    recommended_action: str = Field(description="Correção prática recomendada; vazio se nada for necessário.")
    source_files: list[str] = Field(description="Arquivos que sustentam a conclusão.")


class ReviewReport(BaseModel):
    manuscript_name: str = Field(description="Identificação do manuscrito.")
    ready_to_submit: bool = Field(description="True somente se todas as regras estiverem conformes.")
    score: int = Field(ge=0, le=100, description="Percentual global de aderência.")
    verdict: str = Field(description="Veredito curto de submissão.")
    executive_summary: str = Field(description="Síntese editorial do estado do trabalho.")
    assessments: list[RuleAssessment] = Field(description="Uma avaliação para cada regra recebida.")
    blocking_issues: list[str] = Field(description="Problemas que impedem a submissão.")
    next_steps: list[str] = Field(description="Ações priorizadas para finalizar o manuscrito.")
    files_reviewed: list[str] = Field(description="Nomes dos arquivos efetivamente avaliados.")
    caveats: list[str] = Field(description="Limitações ou pontos que exigem verificação humana.")

