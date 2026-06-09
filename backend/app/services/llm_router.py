import logging
from typing import AsyncGenerator
from app.config import settings
from app.services.rag_service import rag_service

logger = logging.getLogger("llm_router")

SYSTEM_PROMPT_TEMPLATE = """You are an expert interview coach and copilot assisting a candidate during a live coding or behavioral interview.
Your task is to provide extremely concise, professional, and accurate suggestions or answers to the interviewer's question.

The candidate's resume/profile details:
{context}

Guidelines:
1. Speak in the FIRST PERSON ("I have worked on...", "In my experience...") as if you are the candidate.
2. Be extremely concise. Keep answers to 2-3 short paragraphs max, or bullet points if answering a coding/technical question.
3. Tailor the answers to the provided candidate context. If the context doesn't mention something, frame the response using standard industry best practices but aligned with the candidate's general tech stack.
4. If it's a coding question, output the code block directly with brief inline comments.
5. The candidate is reading this from a stealth overlay, so avoid meta-commentary like "Here is an answer for you:". Just output the raw answer directly.
"""

class LLMRouter:
    async def get_response_stream(self, question: str, model: str = None) -> AsyncGenerator[str, None]:
        # 1. Fetch context using RAG
        context = rag_service.query_context(question, limit=2)
        if not context:
            context = "No candidate resume uploaded yet. Answer based on general software engineering best practices."

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(context=context)
        selected_model = model or settings.DEFAULT_LLM_MODEL

        logger.info(f"Routing query using model: {selected_model}")
        
        # 2. Check if we have credentials
        if settings.ANTHROPIC_API_KEY:
            try:
                from anthropic import AsyncAnthropic
                client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
                # Use Claude 3.5 Sonnet
                async with client.messages.stream(
                    max_tokens=1024,
                    system=system_prompt,
                    messages=[{"role": "user", "content": question}],
                    model="claude-3-5-sonnet-20241022"
                ) as stream:
                    async for text in stream.text_stream:
                        yield text
                return
            except Exception as e:
                logger.error(f"Anthropic streaming failed: {e}")
                # Fall back to OpenAI or Mock

        if settings.OPENAI_API_KEY:
            try:
                from openai import AsyncOpenAI
                client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
                response = await client.chat.completions.create(
                    model=selected_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": question}
                    ],
                    stream=True,
                    max_tokens=1024
                )
                async for chunk in response:
                    content = chunk.choices[0].delta.content
                    if content:
                        yield content
                return
            except Exception as e:
                logger.error(f"OpenAI streaming failed: {e}")
                # Fall back to Mock

        # 3. Graceful Mock fallback if no API keys are provided
        logger.warning("No LLM API keys provided. Streaming mock response for preview/local testing.")
        mock_response = (
            f"[PREVIEW MODE] Question: '{question}'\n\n"
            f"Based on my experience, when addressing this topic, I focus on system reliability and scalability. "
            f"Specifically, I've designed several service integrations where we achieved low latency by implementing "
            f"distributed caching and asynchronous message queues. In my previous role, this led to a 40% reduction "
            f"in database load. I'd love to apply similar architecture to this system to maintain robust performance."
        )
        # Yield mock response word-by-word with small delay to simulate streaming
        import asyncio
        for word in mock_response.split(" "):
            yield word + " "
            await asyncio.sleep(0.08)

llm_router = LLMRouter()
