"""Backends de execução dos agentes (CrewAI real thread-safe com fallback 503 + Mock offline)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar

from pydantic import BaseModel

from ai_job_hunter.config import EnvSettings
from ai_job_hunter.crew.agents import (
    build_application_assistant_agent,
    build_career_analyst_agent,
    build_job_parser_agent,
    build_profile_matcher_agent,
)
from ai_job_hunter.crew.tasks import (
    build_application_assistant_task,
    build_career_analyst_task,
    build_job_parser_task,
    build_profile_matcher_task,
)
from ai_job_hunter.models.application import (
    ApplicationPackage,
    ResumeAdjustment,
    TailoredExperience,
    TailoredResume,
)
from ai_job_hunter.models.evaluation import CareerAnalysis, MatchDimensionScores, MatchResult
from ai_job_hunter.models.job import ParsedJob, RawJob
from ai_job_hunter.models.profile import CandidateProfile, PreferencesConfig

TModel = TypeVar("TModel", bound=BaseModel)


def _is_transient_overload_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("503", "unavailable", "high demand", "overloaded", "resource_exhausted", "429")
    )


class AgentBackend(Protocol):
    """Interface abstrata dos 4 agentes LLM para desacoplar testes offline."""

    def parse_job(self, raw_job: RawJob) -> ParsedJob: ...

    def match_profile(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        preferences: PreferencesConfig,
    ) -> MatchDimensionScores: ...

    def analyze_career(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        match_result: MatchResult,
    ) -> CareerAnalysis: ...

    def build_application_package(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        match_result: MatchResult,
        career_analysis: CareerAnalysis,
    ) -> ApplicationPackage: ...


class CrewAIAgentBackend:
    """Executa cada agente CrewAI de forma thread-safe com fallback imediato de 503 para LLM_FAST."""

    def __init__(self, env: EnvSettings) -> None:
        self.env = env

    def _kickoff(self, agent: object, task: object, model_cls: type[TModel]) -> TModel:
        from crewai import Crew, Process

        crew = Crew(
            agents=[agent],  # type: ignore[list-item]
            tasks=[task],  # type: ignore[list-item]
            process=Process.sequential,
            verbose=False,
        )
        result = crew.kickoff()
        if result.pydantic is not None and isinstance(result.pydantic, model_cls):
            return result.pydantic
        return model_cls.model_validate_json(result.raw)

    def _run_with_smart_fallback(
        self,
        build_agent: Callable[[bool], object],
        build_task: Callable[[object], object],
        model_cls: type[TModel],
    ) -> TModel:
        """Tenta com LLM_SMART; em caso de 503/sobrecarga cai imediatamente para LLM_FAST."""
        try:
            agent = build_agent(False)
            task = build_task(agent)
            return self._kickoff(agent, task, model_cls)
        except Exception as exc:
            if self.env.llm_smart != self.env.llm_fast and _is_transient_overload_error(exc):
                fast_agent = build_agent(True)
                fast_task = build_task(fast_agent)
                return self._kickoff(fast_agent, fast_task, model_cls)
            raise

    def parse_job(self, raw_job: RawJob) -> ParsedJob:
        agent = build_job_parser_agent(self.env)
        task = build_job_parser_task(agent, raw_job)
        return self._kickoff(agent, task, ParsedJob)

    def match_profile(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        preferences: PreferencesConfig,
    ) -> MatchDimensionScores:
        agent = build_profile_matcher_agent(self.env)
        task = build_profile_matcher_task(agent, raw_job, parsed_job, profile, preferences)
        return self._kickoff(agent, task, MatchDimensionScores)

    def analyze_career(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        match_result: MatchResult,
    ) -> CareerAnalysis:
        return self._run_with_smart_fallback(
            build_agent=lambda fast: build_career_analyst_agent(self.env, use_fast_llm=fast),
            build_task=lambda ag: build_career_analyst_task(
                ag, raw_job, parsed_job, profile, match_result  # type: ignore[arg-type]
            ),
            model_cls=CareerAnalysis,
        )

    def build_application_package(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        match_result: MatchResult,
        career_analysis: CareerAnalysis,
    ) -> ApplicationPackage:
        return self._run_with_smart_fallback(
            build_agent=lambda fast: build_application_assistant_agent(self.env, use_fast_llm=fast),
            build_task=lambda ag: build_application_assistant_task(
                ag,  # type: ignore[arg-type]
                raw_job,
                parsed_job,
                profile,
                match_result,
                career_analysis,
            ),
            model_cls=ApplicationPackage,
        )


class MockAgentBackend:
    """Backend determinístico offline para testes ponta a ponta sem chamadas pagas de LLM."""

    KNOWN_TECHS = [
        "Python",
        "FastAPI",
        "Django",
        "Pydantic",
        "CrewAI",
        "LangGraph",
        "RAG",
        "Docker",
        "Kubernetes",
        "PostgreSQL",
        "AWS",
        "GCP",
        "Streamlit",
        "Java",
        "Spring Boot",
        "Oracle",
        "pytest",
    ]

    def parse_job(self, raw_job: RawJob) -> ParsedJob:
        desc_lower = raw_job.description.lower()
        title_lower = raw_job.title.lower()
        is_pt = any(tok in desc_lower for tok in ("buscamos", "requisitos", "remota", "presencial"))
        lang = "pt" if is_pt else "en"

        if "senior" in title_lower or "sênior" in title_lower:
            seniority = "senior"
        elif "pleno" in title_lower or "mid" in title_lower:
            seniority = "mid"
        elif "junior" in title_lower or "júnior" in title_lower:
            seniority = "junior"
        else:
            seniority = "unknown"

        techs = [t for t in self.KNOWN_TECHS if t.lower() in desc_lower or t.lower() in title_lower]
        return ParsedJob(
            detected_language=lang,
            seniority=seniority,  # type: ignore[arg-type]
            work_mode=raw_job.work_mode,
            required_skills=techs[:5] or ["Python"],
            nice_to_have_skills=techs[5:],
            technologies=techs,
            key_responsibilities=[f"Atuar como {raw_job.title} na {raw_job.company}."],
            language_requirements=["English"] if lang == "en" else ["Português"],
            summary_pt=f"Vaga de {raw_job.title} na {raw_job.company} ({raw_job.work_mode}).",
        )

    def match_profile(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        preferences: PreferencesConfig,
    ) -> MatchDimensionScores:
        profile_skills_lower = {s.lower() for s in profile.skills}
        req = parsed_job.required_skills or parsed_job.technologies
        matched = [s for s in req if s.lower() in profile_skills_lower]
        missing = [s for s in req if s.lower() not in profile_skills_lower]
        ratio = (len(matched) / len(req)) if req else 0.5
        tech_score = round(min(100.0, 25.0 + ratio * 75.0), 1)
        sen_score = 82.0 if parsed_job.seniority in {"senior", "mid", "unknown"} else 65.0
        dom_score = round(min(100.0, 35.0 + ratio * 60.0), 1)
        mode_score = 90.0 if raw_job.work_mode in preferences.allowed_work_modes else 20.0

        return MatchDimensionScores(
            technical_stack_score=tech_score,
            technical_stack_reason=f"Aderência técnica offline baseada em {len(matched)}/{len(req)} requisitos.",
            seniority_experience_score=sen_score,
            seniority_experience_reason="Senioridade compatível com o perfil informado.",
            domain_responsibilities_score=dom_score,
            domain_responsibilities_reason="Alinhamento estimado pelas tecnologias e foco do cargo.",
            language_culture_mode_score=mode_score,
            language_culture_mode_reason=f"Modalidade '{raw_job.work_mode}' comparada às preferências.",
            matched_skills=matched,
            missing_required_skills=missing,
            missing_nice_to_have_skills=[
                s for s in parsed_job.nice_to_have_skills if s.lower() not in profile_skills_lower
            ],
        )

    def analyze_career(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        match_result: MatchResult,
    ) -> CareerAnalysis:
        if match_result.blocked_by_dealbreaker:
            return CareerAnalysis(
                recommendation="skip",
                should_apply=False,
                executive_summary="Vaga bloqueada por violação de dealbreaker configurado.",
                strengths=[],
                gaps_and_risks=list(match_result.dealbreaker_flags),
                mitigation_tips=["Revise seus filtros caso queira flexibilizar essa restrição."],
                verdict_rationale="Não vale investir tempo por violar regras rígidas do perfil.",
            )

        score = match_result.final_score
        if score >= 80:
            rec, apply_flag = "strong_apply", True
        elif score >= 70:
            rec, apply_flag = "apply", True
        elif score >= 55:
            rec, apply_flag = "consider", False
        else:
            rec, apply_flag = "skip", False

        return CareerAnalysis(
            recommendation=rec,  # type: ignore[arg-type]
            should_apply=apply_flag,
            executive_summary=(
                f"Score final de {score:.1f}/100 para {raw_job.title} na {raw_job.company}."
            ),
            strengths=[
                f"Domínio demonstrado em: {', '.join(match_result.dimensions.matched_skills) or 'base técnica compatível'}."
            ],
            gaps_and_risks=[
                f"Requisitos ausentes: {', '.join(match_result.dimensions.missing_required_skills) or 'nenhum gap crítico detectado'}."
            ],
            mitigation_tips=[
                "Destaque projetos práticos com as tecnologias aderentes logo no resumo profissional."
            ],
            verdict_rationale="Avaliação simulada em modo offline (--mock-llm).",
        )

    def build_application_package(
        self,
        raw_job: RawJob,
        parsed_job: ParsedJob,
        profile: CandidateProfile,
        match_result: MatchResult,
        career_analysis: CareerAnalysis,
    ) -> ApplicationPackage:
        lang = (parsed_job.detected_language or "en").lower()[:2]
        experiences = [
            TailoredExperience(
                role=exp.role,
                company=exp.company,
                location=exp.location,
                period=exp.period,
                bullets=list(exp.highlights),
            )
            for exp in profile.experiences
        ]
        if lang == "pt":
            cover = (
                f"Olá equipe da {raw_job.company},\n\n"
                f"Tenho grande interesse na vaga de {raw_job.title}. Minha experiência prática em "
                f"{', '.join(match_result.dimensions.matched_skills) or 'engenharia de software'} "
                f"está alinhada aos desafios descritos.\n\nAtenciosamente,\n{profile.full_name}"
            )
            msg = (
                f"Olá! Vi a vaga de {raw_job.title} na {raw_job.company} e notei forte aderência "
                f"com minha experiência em {', '.join(match_result.dimensions.matched_skills[:3]) or 'Python/IA'}. "
                f"Adoraria conversar sobre como posso contribuir!"
            )
            summary = profile.summary or f"Profissional com foco em {raw_job.title}."
        else:
            cover = (
                f"Dear {raw_job.company} Hiring Team,\n\n"
                f"I am excited to apply for the {raw_job.title} role. My hands-on background in "
                f"{', '.join(match_result.dimensions.matched_skills) or 'software engineering'} "
                f"aligns directly with your requirements.\n\nBest regards,\n{profile.full_name}"
            )
            msg = (
                f"Hi! I saw the {raw_job.title} opening at {raw_job.company} and noticed strong "
                f"alignment with my background in {', '.join(match_result.dimensions.matched_skills[:3]) or 'Python/AI'}. "
                f"Would love to connect!"
            )
            summary = profile.summary or f"Engineer focused on {raw_job.title}."

        tailored = TailoredResume(
            full_name=profile.full_name,
            headline=f"{profile.headline or raw_job.title}",
            email=profile.email,
            phone=profile.phone,
            location=profile.location,
            linkedin=profile.linkedin,
            github=profile.github,
            portfolio=profile.portfolio,
            professional_summary=summary,
            skill_groups=profile.skill_groups or {"Core Skills": profile.skills},
            experiences=experiences,
            projects=profile.projects,
            education=profile.education,
            certifications=profile.certifications,
            languages=profile.languages,
        )
        return ApplicationPackage(
            output_language=lang,
            ats_keywords_to_highlight=match_result.dimensions.matched_skills,
            resume_adjustments=[
                ResumeAdjustment(
                    section="Summary",
                    original_focus="Resumo genérico",
                    suggested_rewrite=summary,
                    reason="Alinhar terminologia ATS ao cargo-alvo usando apenas experiências reais.",
                )
            ],
            cover_letter=cover,
            linkedin_recruiter_message=msg[:500],
            tailored_resume=tailored,
        )
