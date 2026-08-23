"""Grounded answer generation from retrieved context."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import logging
import re
import unicodedata
from typing import Sequence

from app.services.embeddings import OCIEmbeddingService
from app.services.retriever import Retriever
from app.services.vector_store import SearchResult
from app.utils.config import ConfigurationError, Settings


LOGGER = logging.getLogger(__name__)
NOT_FOUND_ANSWER = "Não encontrei essa informação na documentação disponível."

SYSTEM_PROMPT = """Você é um assistente especializado em logística.

Responda exclusivamente com base no contexto fornecido. Não use conhecimento externo e não invente informações.
Caso a informação não esteja presente no contexto ou não seja suficiente para responder com segurança, responda exatamente:
"Não encontrei essa informação na documentação disponível."

Quando houver informações relacionadas a prazo, diferencie claramente prazo de fabricação de prazo total.
Considere as condições apresentadas nos documentos. Se a resposta depender de uma condição não confirmada,
informe essa dependência. Não afirme o status atual de um pedido sem uma fonte de status conectada.
Responda em português do Brasil, de forma objetiva, sem criar uma seção de fontes."""


class AgentError(RuntimeError):
    """Raised when the generation provider cannot produce an answer."""


class GenerationService(ABC):
    """Provider-independent answer generator."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider identifier."""

    @abstractmethod
    def generate(self, question: str, context: str) -> str:
        """Generate an answer constrained to the supplied context."""


class LocalGroundedGenerationService(GenerationService):
    """Extract answers from FAQ-like text for offline development."""

    TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:\+[0-9]+)?", re.IGNORECASE)
    SENTENCE_PATTERN = re.compile(r"(?<=[?!.])\s+")
    STOPWORDS = {
        "a", "ao", "aos", "as", "acontece", "como", "consulta", "consulto", "da",
        "das", "de", "do", "dos", "e", "em", "essa", "esse", "esta", "este", "foi",
        "ha", "isso", "na", "nas", "no", "nos", "o", "onde", "os", "para", "pela",
        "pelo", "por", "qual", "quando", "que", "se", "sem", "ser", "significa", "um",
        "uma",
    }

    @property
    def provider_name(self) -> str:
        return "local-extractive"

    @staticmethod
    def _plain(text: str) -> str:
        normalized = unicodedata.normalize("NFKD", text.casefold())
        return "".join(char for char in normalized if not unicodedata.combining(char))

    @classmethod
    def _terms(cls, text: str) -> set[str]:
        return {
            token
            for token in cls.TOKEN_PATTERN.findall(cls._plain(text))
            if token not in cls.STOPWORDS and len(token) > 1
        }

    @staticmethod
    def _clean_answer(text: str) -> str:
        text = re.sub(r"^\[Fonte:[^]]+]\s*", "", text).strip()
        text = re.sub(r"^Página\s+\d+\s+", "", text, flags=re.IGNORECASE)
        return text.strip()

    def generate(self, question: str, context: str) -> str:
        question_terms = self._terms(question)
        if not question_terms or not context.strip():
            return NOT_FOUND_ANSWER

        raw_sentences = [
            sentence.strip()
            for sentence in self.SENTENCE_PATTERN.split(context.replace("\n", " "))
            if sentence.strip() and sentence.strip() != "---"
        ]
        best_index = -1
        best_score = 0.0
        for index, sentence in enumerate(raw_sentences):
            sentence_terms = self._terms(sentence)
            if not sentence_terms:
                continue
            coverage = len(question_terms & sentence_terms) / len(question_terms)
            precision = len(question_terms & sentence_terms) / len(sentence_terms)
            question_bonus = 0.35 if sentence.endswith("?") else 0.0
            urgency_penalty = (
                0.35
                if "urgent" in self._plain(sentence) and "urgent" not in self._plain(question)
                else 0.0
            )
            score = coverage + (0.2 * precision) + question_bonus - urgency_penalty
            if score > best_score:
                best_index, best_score = index, score

        # At least 60% of the meaningful user terms must be evidenced by one sentence.
        if best_index < 0:
            return NOT_FOUND_ANSWER
        matched_terms = self._terms(raw_sentences[best_index]) & question_terms
        if len(matched_terms) / len(question_terms) < 0.6:
            return NOT_FOUND_ANSWER

        if raw_sentences[best_index].endswith("?") and best_index + 1 < len(raw_sentences):
            answer = raw_sentences[best_index + 1]
        else:
            answer = raw_sentences[best_index]
        orient_index = answer.casefold().find("orientar a consulta")
        if orient_index > 0:
            answer = answer[orient_index:]
        answer = self._clean_answer(answer)
        return answer if answer and not answer.startswith("[Fonte:") else NOT_FOUND_ANSWER


class OCIGenerationService(GenerationService):
    """OCI Generative AI chat adapter supporting Cohere and generic models."""

    def __init__(self, settings: Settings) -> None:
        if not settings.has_oci_generation_config():
            raise ConfigurationError("A configuração de geração OCI está incompleta.")
        self.settings = settings
        self._oci, self._client = OCIEmbeddingService._build_client(settings)

    @property
    def provider_name(self) -> str:
        return f"oci-{self.settings.oci_generation_model_id}"

    def _chat_request(self, question: str, context: str):
        models = self._oci.generative_ai_inference.models
        user_prompt = f"CONTEXTO:\n{context}\n\nPERGUNTA:\n{question}"
        if "cohere" in self.settings.oci_generation_model_id.casefold():
            return models.CohereChatRequest(
                api_format="COHERE",
                preamble_override=SYSTEM_PROMPT,
                message=user_prompt,
                temperature=0.0,
                max_tokens=500,
            )
        return models.GenericChatRequest(
            api_format="GENERIC",
            messages=[
                models.SystemMessage(
                    role="SYSTEM",
                    content=[models.TextContent(type="TEXT", text=SYSTEM_PROMPT)],
                ),
                models.UserMessage(
                    role="USER",
                    content=[models.TextContent(type="TEXT", text=user_prompt)],
                ),
            ],
            temperature=0.0,
            max_tokens=500,
        )

    def generate(self, question: str, context: str) -> str:
        models = self._oci.generative_ai_inference.models
        try:
            details = models.ChatDetails(
                compartment_id=self.settings.oci_compartment_id,
                serving_mode=models.OnDemandServingMode(
                    serving_type="ON_DEMAND",
                    model_id=self.settings.oci_generation_model_id,
                ),
                chat_request=self._chat_request(question, context),
            )
            response = self._client.chat(chat_details=details)
            chat_response = response.data.chat_response
            if "cohere" in self.settings.oci_generation_model_id.casefold():
                answer = chat_response.text
            else:
                contents = chat_response.choices[0].message.content
                answer = "\n".join(item.text for item in contents if getattr(item, "text", None))
            if not answer or not answer.strip():
                raise AgentError("O modelo OCI retornou uma resposta vazia.")
            return answer.strip()
        except AgentError:
            raise
        except Exception as exc:
            LOGGER.exception("Falha ao gerar resposta com OCI Generative AI")
            raise AgentError(
                "Não foi possível gerar a resposta com o OCI Generative AI."
            ) from exc


@dataclass(frozen=True)
class SourceReference:
    document: str
    page: int
    score: float


@dataclass(frozen=True)
class AgentResponse:
    answer: str
    sources: tuple[SourceReference, ...]


class LogisticsAgent:
    """Combine retrieved evidence with a grounded generation provider."""

    def __init__(self, generation_service: GenerationService) -> None:
        self.generation_service = generation_service

    def answer(self, question: str, results: Sequence[SearchResult]) -> AgentResponse:
        if not question.strip() or not results:
            return AgentResponse(answer=NOT_FOUND_ANSWER, sources=())
        context = Retriever.format_context(results)
        answer = self.generation_service.generate(question.strip(), context).strip()
        if not answer:
            answer = NOT_FOUND_ANSWER
        if answer == NOT_FOUND_ANSWER:
            return AgentResponse(answer=answer, sources=())

        unique_sources: list[SourceReference] = []
        seen: set[tuple[str, int]] = set()
        for result in results:
            key = (result.chunk.source, result.chunk.page)
            if key not in seen:
                seen.add(key)
                unique_sources.append(
                    SourceReference(
                        document=result.chunk.source,
                        page=result.chunk.page,
                        score=result.score,
                    )
                )
        return AgentResponse(answer=answer, sources=tuple(unique_sources))


def create_generation_service(settings: Settings) -> GenerationService:
    provider = settings.resolved_generation_provider()
    if provider == "oci":
        return OCIGenerationService(settings)
    return LocalGroundedGenerationService()
