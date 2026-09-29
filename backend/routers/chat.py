"""
Chat endpoint for conversational AI with streaming support.

POST /chat — Send a message and receive a streaming response
"""

from __future__ import annotations

import logging
from typing import Annotated, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from analyzer.llm.client import LLMClient, LLMConfigError, LLMError
from analyzer.retrieval.hybrid_retriever import HybridRetriever
from backend.dependencies import get_hybrid_retriever, get_llm_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["Chat"])


class ChatMessage(BaseModel):
    """A single chat message."""

    role: str = Field(..., description="Message role: 'user' or 'assistant'")
    content: str = Field(..., description="Message content")


class ChatRequest(BaseModel):
    """Request body for chat endpoint."""

    messages: list[ChatMessage] = Field(..., description="Chat history including the new user message")
    repository_id: str | None = Field(None, description="Optional repository ID for context retrieval")
    use_rag: bool = Field(True, description="Whether to use RAG to retrieve relevant code context")
    stream: bool = Field(True, description="Whether to stream the response")


async def stream_openrouter_response(
    messages: list[dict[str, str]],
    llm_client: LLMClient,
) -> AsyncGenerator[str, None]:
    """Stream chat completion from OpenRouter.

    Parameters
    ----------
    messages : list[dict[str, str]]
        List of message dicts with 'role' and 'content' keys
    llm_client : LLMClient
        Configured LLM client

    Yields
    ------
    str
        Chunks of the response text as they arrive
    """
    if not llm_client._config.is_configured:
        raise LLMConfigError("OpenRouter API key is not configured. Set OPENROUTER_API_KEY.")

    try:
        import openai  # noqa: PLC0415
    except ImportError as exc:
        raise LLMError("openai package is not installed.") from exc

    try:
        client = openai.OpenAI(
            api_key=llm_client._config.api_key,
            base_url=llm_client._config.base_url,
            timeout=llm_client._config.timeout,
        )

        stream = client.chat.completions.create(
            model=llm_client._config.model,
            messages=messages,
            max_tokens=llm_client._config.max_tokens,
            temperature=llm_client._config.temperature,
            stream=True,
        )

        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                content = chunk.choices[0].delta.content
                # Send each chunk as a server-sent event
                yield f"data: {content}\n\n"

        # Send completion marker
        yield "data: [DONE]\n\n"

    except Exception as exc:
        logger.error("Streaming error: %s", exc)
        yield f"data: [ERROR: {str(exc)}]\n\n"


@router.post(
    "",
    summary="Chat with AI assistant",
    description=(
        "Send a message and receive a streaming response from the AI assistant. "
        "Optionally retrieves relevant code context using RAG before responding."
    ),
)
async def chat(
    request: ChatRequest,
    llm_client: LLMClient = Depends(get_llm_client),
    retriever: HybridRetriever = Depends(get_hybrid_retriever),
) -> StreamingResponse:
    """Handle chat requests with optional RAG context retrieval."""
    
    if not llm_client._config.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service is not configured. Set OPENROUTER_API_KEY environment variable.",
        )

    # Convert Pydantic messages to dict format
    messages = [{"role": msg.role, "content": msg.content} for msg in request.messages]
    
    # If RAG is enabled and we have a repository, retrieve relevant context
    if request.use_rag and request.repository_id and messages:
        last_user_message = next(
            (msg for msg in reversed(messages) if msg["role"] == "user"),
            None
        )
        
        if last_user_message:
            try:
                # Retrieve relevant code context
                query = last_user_message["content"]
                results = retriever.retrieve(
                    query=query,
                    limit=5,
                    graph_depth=1,
                    repository_id=request.repository_id,
                )
                
                # Build context string from results
                context_parts = []
                for result in results.results[:5]:  # Top 5 results
                    if result.entity:
                        context_parts.append(
                            f"[{result.entity.name}] in {result.entity.file_path or 'unknown'}"
                        )
                        if result.chunk and result.chunk.content:
                            # Limit chunk content to 500 chars
                            content = result.chunk.content[:500]
                            context_parts.append(f"```\n{content}\n```")
                
                if context_parts:
                    context_message = (
                        "Here is relevant code context from the repository:\n\n"
                        + "\n\n".join(context_parts)
                        + "\n\nPlease use this context to answer the user's question."
                    )
                    
                    # Insert context before the last user message
                    messages.insert(-1, {
                        "role": "system",
                        "content": context_message,
                    })
                    
                    logger.info("Retrieved %d context results for chat", len(results.results))
            except Exception as exc:
                logger.warning("Failed to retrieve RAG context: %s", exc)
                # Continue without RAG context

    # Add system message if not present
    if not any(msg["role"] == "system" for msg in messages):
        system_message = {
            "role": "system",
            "content": (
                "You are LegacyLens AI, an assistant specialized in analyzing legacy codebases. "
                "You help developers understand code structure, dependencies, and business logic. "
                "Provide clear, concise explanations based on the code context you're given."
            )
        }
        messages.insert(0, system_message)

    if request.stream:
        return StreamingResponse(
            stream_openrouter_response(messages, llm_client),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",  # Disable nginx buffering
            },
        )
    else:
        # Non-streaming response
        try:
            # Extract user and system prompts
            system_prompt = ""
            user_prompt = ""
            
            for msg in messages:
                if msg["role"] == "system":
                    system_prompt = msg["content"]
                elif msg["role"] == "user":
                    user_prompt = msg["content"]
            
            response_text = llm_client.complete(user_prompt, system_prompt)
            
            return {
                "role": "assistant",
                "content": response_text,
            }
        except LLMConfigError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except LLMError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"LLM API error: {exc}",
            ) from exc
