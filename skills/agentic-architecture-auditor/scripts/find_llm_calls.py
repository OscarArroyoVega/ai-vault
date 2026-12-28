#!/usr/bin/env python3
"""Find LLM call sites and the harness code around them in a repository.

This is a wide, cheap first pass: regex signals across many SDKs and agent
frameworks, grouped by file and category. It finds *candidates*; it does not
understand the code. Wrappers, config-driven agents and in-house gateways will
be missed, so follow up by reading the code and grepping for callers.

A model call is any call to a model: text generation (`llm_call`) or
transcription, speech, embeddings, moderation and images (`model_call`).
Comments and Python docstrings are not searched for calls, and a provider's
address on its own is listed as `provider_url`, not as a call.

Usage:
    python find_llm_calls.py <repo> [--out scan.json] [--include-tests]
                                    [--max-snippet 160] [--top 40]

Prints a compact summary to stdout and (with --out) writes the full results
as JSON. Never executes or imports code from the repository. Snippets are
redacted so that secret values are not copied into the output.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import sys
import tokenize
import warnings
from collections import Counter, defaultdict

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "bower_components", "vendor",
    ".venv", "venv", "env", ".env.d", "site-packages", "__pycache__",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".nox",
    "dist", "build", "out", "target", ".next", ".nuxt", ".svelte-kit",
    ".turbo", ".cache", "coverage", ".idea", ".vscode", ".gradle",
    "Pods", "DerivedData", ".terraform", "agentic-audit",
}
TEST_DIR_HINTS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "fixtures", "__mocks__"}

CODE_EXT = {
    ".py": "python", ".ipynb": "notebook",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".go": "go", ".java": "java", ".kt": "kotlin", ".scala": "scala",
    ".rb": "ruby", ".rs": "rust", ".cs": "csharp", ".php": "php",
    ".swift": "swift", ".ex": "elixir", ".exs": "elixir", ".dart": "dart",
    ".sh": "shell", ".bash": "shell",
}
CONFIG_EXT = {".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".json": "json", ".tf": "terraform"}
PROMPT_EXT = {".md", ".txt", ".prompt", ".jinja", ".jinja2", ".j2", ".mustache", ".hbs", ".tmpl"}
MANIFESTS = {
    "package.json", "requirements.txt", "pyproject.toml", "Pipfile", "setup.py",
    "setup.cfg", "go.mod", "Cargo.toml", "Gemfile", "pom.xml", "build.gradle",
    "build.gradle.kts", "composer.json", "environment.yml",
}
SKIP_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock",
    "Cargo.lock", "Gemfile.lock", "composer.lock", "go.sum",
}

# Categories that count as a call to a model.
CALLS = ("llm_call", "model_call")
# Categories whose hits make a file "AI-relevant" on their own. These are searched in code
# only, not in comments or docstrings.
PRIMARY = (*CALLS, "agent_framework", "mcp", "sdk_import", "provider_url")

# (category, label, regex). Keep patterns specific: noise here costs reading time later.
_P = [
    # ---- direct model calls -------------------------------------------------
    ("llm_call", "OpenAI chat/responses", r"\b(?:chat\.completions|responses|completions)\.(?:create|parse|stream)\s*\("),
    ("llm_call", "OpenAI legacy", r"\bopenai\.(?:ChatCompletion|Completion)\.a?create\s*\("),
    ("llm_call", "Anthropic messages", r"\bmessages\.(?:create|stream|parse)\s*\(|\bmessages\.batches\.create\s*\("),
    ("llm_call", "Google Gemini", r"\b(?:generate_content|generateContent|generateContentStream|generate_content_stream|send_message|sendMessage)\s*\("),
    ("llm_call", "AWS Bedrock", r"\b(?:invoke_model|invoke_model_with_response_stream|converse|converse_stream)\s*\(|\b(?:InvokeModel|Converse)(?:Stream)?Command\b"),
    ("llm_call", "LiteLLM", r"\blitellm\.a?(?:completion|responses|text_completion)\s*\(|\bRouter\([^)]*model_list"),
    ("llm_call", "Vercel AI SDK", r"\b(?:generateText|streamText|generateObject|streamObject)\s*\("),
    ("llm_call", "LangChain chat model", r"\b(?:Azure)?Chat(?:OpenAI|Anthropic|VertexAI|GoogleGenerativeAI|Bedrock(?:Converse)?|Ollama|Groq|MistralAI|Cohere|Fireworks|Together|LiteLLM|DeepSeek|XAI)\s*\(|\binit_chat_model\s*\("),
    ("llm_call", "LlamaIndex LLM", r"\bllama_index\.llms\b|\bSettings\.llm\s*="),
    ("llm_call", "Ollama", r"\bollama\.(?:chat|generate)\s*\("),
    ("llm_call", "Mistral / Cohere", r"\bchat\.(?:complete|stream)\s*\(|\bco\.(?:chat|generate)\s*\("),
    ("llm_call", "Hugging Face", r"\bInferenceClient\s*\(|\bpipeline\s*\(\s*[\"']text(?:2text)?-generation|\bAutoModelForCausalLM\b|\.chat_completion\s*\("),
    ("llm_call", "DSPy", r"\bdspy\.(?:Predict|ChainOfThought|ReAct|ProgramOfThought|LM)\s*\("),
    ("llm_call", "Instructor / PydanticAI", r"\binstructor\.(?:from_\w+|patch)\s*\(|\.run_sync\s*\(|\bAgent\s*\(\s*[\"'](?:openai|anthropic|google|gemini|groq|mistral|bedrock)[:\w.-]*[\"']"),
    ("llm_call", "Raw HTTP endpoint", r"/chat/completions\b|/v1/messages\b|/v1/responses\b|:(?:streamG|g)enerateContent\b|:(?:streamR|r)awPredict\b|:11434/api/(?:chat|generate)\b|api\.cohere\.(?:ai|com)/v\d/(?:chat|generate)\b"),
    # ---- calls to other kinds of model ----------------------------------------
    ("model_call", "Speech to text", r"\baudio\.(?:transcriptions|translations)\.(?:with_\w+_response\.)?create\s*\(|\bexperimental_transcribe\s*\(|\bspeech_to_text\.convert\s*\(|\bwhisper\.load_model\s*\(|\bWhisperModel\s*\(|\baai\.Transcriber\s*\(|\blisten\.(?:rest|asyncrest|prerecorded|websocket|live)\b"),
    ("model_call", "Text to speech", r"\baudio\.speech\.(?:with_\w+_response\.)?create\s*\(|\bexperimental_generateSpeech\s*\(|\btext_to_speech\.(?:convert|stream)\w*\s*\("),
    ("model_call", "Embeddings", r"\bembeddings\.create\s*\(|\ba?embed_(?:content|documents|query)\s*\(|\bembedContent\s*\(|\bembed(?:Many)?\s*\(\s*\{|\bco\.embed\s*\("),
    ("model_call", "Moderation", r"\bmoderations\.create\s*\("),
    ("model_call", "Image generation", r"\bimages\.(?:generate|edit|create_variation|createVariation)\s*\(|\bmodels\.generate_?[iI]mages\s*\(|\b(?:experimental_)?generateImage\s*\("),
    ("model_call", "Raw HTTP endpoint", r"(?:/v1|\})/(?:embeddings|moderations|audio/(?:transcriptions|translations|speech)|images/(?:generations|edits))\b|:(?:batchE|e)mbedContents?\b"),
    # ---- a provider's address: a sign of raw HTTP use, not a call by itself ------
    ("provider_url", "Provider address", r"api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|aiplatform\.googleapis\.com|openrouter\.ai/api|api\.groq\.com|api\.mistral\.ai|api\.together\.(?:xyz|ai)|api\.deepseek\.com|api\.x\.ai|api\.cohere\.(?:ai|com)|api\.fireworks\.ai|api\.perplexity\.ai|openai\.azure\.com|localhost:11434"),
    # ---- SDK imports ----------------------------------------------------------
    ("sdk_import", "Python AI SDK import", r"^\s*(?:from|import)\s+(?:openai|anthropic|google\.generativeai|google\.genai|vertexai|litellm|cohere|mistralai|groq|together|ollama|replicate|langchain\w*|langgraph\w*|llama_index|haystack|instructor|pydantic_ai|dspy|semantic_kernel|autogen\w*|crewai|smolagents|agents|claude_agent_sdk|claude_code_sdk|guidance|outlines|marvin|mcp|fastmcp|google\.adk|strands|agno|phi)\b"),
    ("sdk_import", "JS/TS AI SDK import", r"(?:from|require\()\s*[\"'](?:openai|ai|ollama|@ai-sdk/[\w-]+|@anthropic-ai/[\w-]+|@google/(?:generative-ai|genai)|@google-cloud/vertexai|@aws-sdk/client-bedrock[\w-]*|@langchain/[\w-]+|langchain(?:/[\w/-]+)?|llamaindex|@mastra/[\w-]+|@openai/agents[\w/-]*|@modelcontextprotocol/[\w/-]+|cohere-ai|@mistralai/[\w-]+|groq-sdk|together-ai|replicate|@huggingface/inference)[\"']"),
    ("sdk_import", "Go/Java/other AI SDK import", r"github\.com/(?:sashabaranov/go-openai|openai/openai-go|anthropics/anthropic-sdk-go|tmc/langchaingo|google/generative-ai-go|mark3labs/mcp-go)|dev\.langchain4j|org\.springframework\.ai|com\.openai\.|com\.anthropic\.|Microsoft\.SemanticKernel|async_openai|ruby-openai|OpenAI::Client"),
    # ---- agents & orchestration frameworks -------------------------------------
    ("agent_framework", "LangGraph", r"\b(?:StateGraph|MessageGraph)\s*\(|\badd_conditional_edges\s*\(|\bcreate_react_agent\s*\(|\bcreate_supervisor\s*\(|\bcreate_swarm\s*\("),
    ("agent_framework", "LangChain agent", r"\b(?:AgentExecutor|initialize_agent|create_tool_calling_agent|create_openai_tools_agent|create_agent|create_deep_agent)\s*\("),
    ("agent_framework", "OpenAI Agents SDK", r"\bRunner\.run(?:_sync|_streamed)?\s*\(|\bhandoffs\s*[=:]|\bnew\s+Agent\s*\(|\bAssistants?\b.*\bbeta\.(?:assistants|threads)\b|\bbeta\.threads\.runs\b"),
    ("agent_framework", "Claude Agent SDK", r"\bClaude(?:Agent|Code)Options\b|\bClaudeSDKClient\b|\bAgentDefinition\b|\ballowed_tools\b|\ballowedTools\b"),
    ("agent_framework", "CrewAI", r"\bCrew\s*\(|\bProcess\.(?:sequential|hierarchical)\b|@(?:agent|task|crew)\b"),
    ("agent_framework", "AutoGen", r"\b(?:AssistantAgent|UserProxyAgent|GroupChat(?:Manager)?|RoundRobinGroupChat|SelectorGroupChat)\s*\("),
    ("agent_framework", "LlamaIndex agent", r"\b(?:ReActAgent|FunctionAgent|AgentWorkflow|FunctionCallingAgent)\b"),
    ("agent_framework", "Other agent framework", r"\b(?:CodeAgent|ToolCallingAgent|LlmAgent|SequentialAgent|ParallelAgent|LoopAgent|Swarm)\s*\(|\bnew\s+Mastra\s*\(|\bcreateWorkflow\s*\(|\bChatCompletionAgent\b"),
    ("agent_framework", "Hand-rolled agent loop", r"\bwhile\b.*\b(?:tool_calls|tool_use|stop_reason|finish_reason|max_(?:steps|iterations|turns))\b|\bstop_reason\s*[!=]=+\s*[\"']tool_use|\bfinish_reason\s*[!=]=+\s*[\"']tool_calls|\b(?:maxSteps|max_steps|max_iterations|max_turns|stopWhen|recursion_limit)\s*[=:]"),
    # ---- tools / function calling ------------------------------------------------
    ("tool_definition", "Tool decorator/class", r"^\s*@(?:tool|function_tool|mcp\.tool|server\.tool|kernel_function|ai_function)\b|\b(?:StructuredTool|BaseTool|FunctionTool|QueryEngineTool)\b|\b(?:tool|dynamicTool|createTool)\s*\(\s*\{"),
    ("tool_definition", "Tool wiring", r"\btools\s*[=:]\s*[\[\{\w]|\btool_choice\b|\btoolChoice\b|\bbind_tools\s*\(|\bfunction_call\b|\bparallel_tool_calls\b"),
    ("tool_definition", "Tool schema / result handling", r"[\"']input_schema[\"']|[\"']type[\"']\s*:\s*[\"']function[\"']|\btool_use\b|\btool_result\b|\btool_calls\b|\bToolMessage\b|\bfunction_call_output\b"),
    # ---- MCP ---------------------------------------------------------------------
    ("mcp", "MCP server/client", r"\bFastMCP\s*\(|\bMcpServer\b|\bmcpServers\b|\bmcp_servers\b|\bStdioServerParameters\b|\bMCPServer(?:Stdio|Sse|StreamableHttp)\b|\bstdio_client\b|\bstreamablehttp_client\b|\bClientSession\b|\bMultiServerMCPClient\b|\bexperimental_createMCPClient\b|\bcreateMCPClient\b|\bMCPToolset\b|modelcontextprotocol"),
    # ---- prompts & context -------------------------------------------------------
    ("prompt", "System prompt / instructions", r"\b(?:system_prompt|SYSTEM_PROMPT|systemPrompt|system_message|SYSTEM_MESSAGE|system_instruction|systemInstruction)\b|[\"']role[\"']\s*:\s*[\"'](?:system|developer)[\"']|\brole\s*:\s*[\"'](?:system|developer)[\"']|\binstructions\s*[=:]\s*(?:f?[\"'`]|\w+_PROMPT)"),
    ("prompt", "Prompt template", r"\b(?:Chat)?PromptTemplate\b|\bMessagesPlaceholder\b|\bSystemMessage(?:PromptTemplate)?\s*\(|\bhub\.pull\s*\(|\b\w*_PROMPT(?:_TEMPLATE)?\s*=\s*(?:f?[\"'`])|\bdspy\.Signature\b"),
    ("prompt", "Context management", r"\bcache_control\b|\bprompt_cache\w*\b|\btrim_messages\b|\bsummariz\w*_(?:history|messages|conversation)\b|\bcount_tokens\b|\btiktoken\b|\bmax_(?:context|input)_tokens\b|\bcontext_window\b|\bcompact(?:ion|_history|_messages)\b"),
    # ---- retrieval, memory, state --------------------------------------------------
    ("retrieval_memory", "Embeddings", r"\b\w*Embeddings?\s*\(|text-embedding-[\w-]+|\bSentenceTransformer\s*\("),
    ("retrieval_memory", "Vector store", r"\b(?:pinecone|chromadb|qdrant_client|weaviate|pymilvus|lancedb|faiss|pgvector|opensearchpy|turbopuffer)\b|\b(?:Pinecone|Chroma|Qdrant|Weaviate|Milvus|FAISS|PGVector|LanceDB|ElasticsearchStore|SupabaseVectorStore|AzureAISearch|VectorStoreIndex)\b|<=>|vector_cosine_ops|\bfile_search\b"),
    ("retrieval_memory", "Retriever / rerank", r"\bas_retriever\s*\(|\bsimilarity_search\w*\s*\(|\b\w*Retriever\s*\(|\brerank\w*\s*\(|\bBM25\w*\b|\bas_query_engine\s*\("),
    ("retrieval_memory", "Memory / state / checkpoint", r"\b(?:MemorySaver|InMemorySaver|SqliteSaver|PostgresSaver|RedisSaver|checkpointer)\b|\bConversation\w*Memory\b|\bChatMessageHistory\b|\b(?:mem0|zep_cloud|letta)\b|\bprevious_response_id\b|\bthread_id\b|\bsession_id\b.*\b(?:history|messages)\b|\b(?:chat|message|conversation)_history\b"),
    # ---- control flow, reliability (context-only: reported in AI-relevant files) ---
    ("orchestration", "Parallel execution", r"\basyncio\.(?:gather|TaskGroup|as_completed|wait)\b|\bPromise\.(?:all|allSettled|race)\s*\(|\b(?:ThreadPool|ProcessPool)Executor\b|\bRunnableParallel\b|\b\.batch\s*\(|\b\.abatch\s*\(|\berrgroup\b|\bSend\s*\("),
    ("orchestration", "Queue / background / durable", r"\b(?:celery|dramatiq|rq|arq|bullmq|inngest|temporalio|@temporalio|trigger\.dev|sqs|pubsub|kafka)\b|\b@(?:task|shared_task|activity\.defn|workflow\.defn)\b"),
    ("orchestration", "Routing / handoff", r"\b(?:route|router|classify_intent|intent|handoff|transfer_to_\w+|supervisor|orchestrat\w+|dispatch_agent|delegate|subagent|sub_agent)\b"),
    ("reliability", "Retry / fallback / timeout", r"\b(?:tenacity|backoff|p-retry|async-retry)\b|@retry\b|\bmax_retries\b|\bmaxRetries\b|\bwith_retry\s*\(|\bwith_fallbacks\s*\(|\bfallback(?:s|_model|Model)?\b|\btimeout\s*[=:]\s*\d|\bRateLimitError\b|\bAPI(?:Timeout|Connection|Status)Error\b|\bcircuit_?breaker\b"),
    ("validation", "Structured output / guardrails", r"\bresponse_format\b|\bresponseFormat\b|\bjson_schema\b|\bwith_structured_output\s*\(|\bresponse_model\b|\boutput_type\b|\bresult_type\b|\bresponseSchema\b|\bresponse_schema\b|\b\w*OutputParser\b|\bguardrail\w*\b|\bmoderations?\.create\b|\bNeMo|\bguardrails\b|\bllama_guard\b"),
    ("validation", "Manual parsing of model output (check)", r"\bjson\.loads\s*\(|\bJSON\.parse\s*\(|\bre\.(?:search|findall|match)\s*\(.*(?:content|response|completion|output|\.text)"),
    ("validation", "Human approval", r"\b(?:human_in_the_loop|interrupt\s*\(|interrupt_before|requires_approval|needsApproval|approval_required|HumanInputMode|canUseTool|permission_mode)\b"),
    ("observability", "Tracing / evals", r"\b(?:langsmith|langfuse|helicone|braintrust|arize|phoenix|openinference|opentelemetry|logfire|weave|promptfoo|deepeval|ragas|mlflow|agentops|traceloop|opik)\b|@traceable\b|@observe\b|\bLANGCHAIN_TRACING\w*\b"),
    ("model_config", "Model name", r"[\"'`](?:gpt-[\w.-]+|o[134](?:-[\w-]+)?|chatgpt-[\w.-]+|claude-[\w.-]+|gemini-[\w.-]+|(?:us\.|eu\.|apac\.)?anthropic\.claude[\w.:-]+|amazon\.nova[\w.:-]+|mistral-[\w.-]+|codestral-[\w.-]+|command-[\w.-]+|llama[\w.:-]*\d[\w.:-]*|deepseek-[\w.-]+|grok-[\w.-]+|qwen[\w.:-]+|(?:openai|anthropic|google|meta-llama|mistralai|deepseek)/[\w.:-]+)[\"'`]"),
    ("model_config", "Sampling / limits", r"\b(?:temperature|max_tokens|max_output_tokens|max_completion_tokens|maxTokens|maxOutputTokens|top_p|reasoning_effort|thinking|budget_tokens)\s*[=:]"),
    ("model_config", "Provider credential (name only)", r"\b(?:OPENAI|ANTHROPIC|AZURE_OPENAI|GOOGLE|GEMINI|GROQ|MISTRAL|COHERE|TOGETHER|OPENROUTER|DEEPSEEK|XAI|HF|HUGGINGFACE\w*|REPLICATE|FIREWORKS|PERPLEXITY|VOYAGE|PINECONE|LANGSMITH|LANGFUSE\w*)_API_(?:KEY|TOKEN|BASE|ENDPOINT)\b|\bAWS_BEDROCK\w*\b"),
]
PATTERNS = [(c, l, re.compile(r)) for c, l, r in _P]

# Narrow signals that are worth reporting in YAML/TOML/JSON config.
CONFIG_PATTERNS = [
    ("mcp", "MCP config", re.compile(r"\bmcpServers\b|\bmcp_servers\b|modelcontextprotocol")),
    ("model_config", "Model name", re.compile(r"(?:model|model_name|deployment|llm)[\"']?\s*[:=]\s*[\"']?(?:gpt-|o[134]\b|claude-|gemini-|mistral-|llama|deepseek-|grok-|anthropic\.|openai/|anthropic/|google/)[\w.:/-]*")),
    ("agent_framework", "Declarative agent/crew config", re.compile(r"^\s*(?:agents?|crew|tasks?|handoffs|subagents|tools|system_prompt|instructions|backstory|role|goal)\s*:", re.I)),
    ("model_config", "Provider credential (name only)", re.compile(r"\b(?:OPENAI|ANTHROPIC|AZURE_OPENAI|GOOGLE|GEMINI|GROQ|MISTRAL|COHERE|OPENROUTER)_API_KEY\b")),
]

AI_DEP = re.compile(
    r"(?<![\w/@.-])(@ai-sdk/[\w-]+|@mastra/[\w-]+|@modelcontextprotocol/[\w-]+|@langchain/[\w-]+|@openai/agents|openai-agents|openai|anthropic|@anthropic-ai/[\w-]+|google-generativeai|google-genai|@google/genai|"
    r"@google/generative-ai|vertexai|google-cloud-aiplatform|litellm|cohere|mistralai|groq|ollama|"
    r"langchain[\w-]*|@langchain/[\w-]+|langgraph[\w-]*|llama-index[\w-]*|llamaindex|haystack-ai|"
    r"instructor|pydantic-ai[\w-]*|dspy(?:-ai)?|semantic-kernel|autogen[\w-]*|pyautogen|crewai[\w-]*|"
    r"smolagents|openai-agents|@openai/agents|claude-agent-sdk|@ai-sdk/[\w-]+|@mastra/[\w-]+|"
    r"mcp|fastmcp|@modelcontextprotocol/[\w-]+|transformers|sentence-transformers|tiktoken|"
    r"chromadb|pinecone[\w-]*|qdrant-client|weaviate-client|pgvector|faiss-cpu|lancedb|"
    r"langsmith|langfuse|braintrust|promptfoo|ragas|deepeval|guardrails-ai|mem0ai|"
    r"langchain4j[\w-]*|spring-ai[\w-]*|go-openai|langchaingo)(?![\w/-])"
)

SECRET_PATTERNS = [
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
SECRET_ASSIGN = re.compile(
    r"((?:api[_-]?key|secret|token|password|passwd|authorization|bearer)\w*[\"']?\s*[:=]\s*[\"'`])([^\"'`\s$\{<][^\"'`]{11,})([\"'`])",
    re.I,
)


def redact(text: str) -> tuple[str, bool]:
    """Remove secret-looking values from a snippet. Returns (text, found_secret)."""
    found = False
    for pat in SECRET_PATTERNS:
        if pat.search(text):
            found = True
            text = pat.sub("[REDACTED]", text)
    if SECRET_ASSIGN.search(text):
        found = True
        text = SECRET_ASSIGN.sub(lambda m: m.group(1) + "[REDACTED]" + m.group(3), text)
    return text, found


def is_binary(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return b"\0" in fh.read(2048)
    except OSError:
        return True


def notebook_lines(raw: str) -> list[str]:
    """Flatten code cells of a notebook into lines (line numbers are approximate)."""
    try:
        nb = json.loads(raw)
    except ValueError:
        return raw.splitlines()
    lines: list[str] = []
    for cell in nb.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        src = cell.get("source", [])
        if isinstance(src, str):
            src = src.splitlines()
        lines.extend(s.rstrip("\n") for s in src)
        lines.append("")
    return lines


def code_only(lines: list[str], language: str) -> list[str]:
    """The same lines with comments and Python docstrings blanked, so that a call which is only
    mentioned is not taken for a call. Line numbers stay the same. Other strings are kept.

    Python is read with its own parser. In other languages only comments that start their line
    are recognised: guessing where a comment starts after code would risk hiding real code.
    """
    out = list(lines)
    if language == "python":
        text = "\n".join(lines) + "\n"
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(text)
                comments = [t.start for t in tokenize.generate_tokens(io.StringIO(text).readline)
                            if t.type == tokenize.COMMENT]
        except (SyntaxError, ValueError, RecursionError, MemoryError, tokenize.TokenError):
            pass  # not valid for this Python version: fall back to whole-line comments below
        else:
            for row, col in comments:
                out[row - 1] = out[row - 1][:col]
            for node in ast.walk(tree):
                if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    for row in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                        out[row - 1] = ""
            return out
    if language in ("python", "notebook", "ruby", "shell", "elixir"):
        return ["" if ln.lstrip().startswith("#") else ln for ln in out]
    in_block = False
    for i, line in enumerate(lines):
        start = line.lstrip()
        if not in_block and start.startswith(("/*", "{/*")):
            in_block, start = True, start.split("/*", 1)[1]
        if in_block:
            body, closed, rest = start.partition("*/")
            in_block = not closed
            out[i] = rest if closed else ""
        elif start.startswith("//") or (language == "php" and start.startswith("#") and not start.startswith("#[")):
            out[i] = ""
    return out


def looks_like_prompt_file(rel: str) -> bool:
    low = rel.lower().replace("\\", "/")
    parts = low.split("/")
    name = parts[-1]
    in_prompt_dir = any(p in ("prompts", "prompt", "prompt_templates", "system_prompts", "instructions", "agents", "skills") for p in parts[:-1])
    by_name = bool(re.search(r"(prompt|system[_-]?message|instructions|persona|agent)", name)) and not name.startswith("readme")
    return name.endswith(".prompt") or in_prompt_dir or by_name


def scan_file(path: str, rel: str, max_snippet: int) -> dict | None:
    name = os.path.basename(rel)
    ext = os.path.splitext(name)[1].lower()
    if name in SKIP_FILES or name.endswith((".min.js", ".map", ".snap")):
        return None
    # Real env files hold secret values; only their example/template variants are read.
    if name.startswith(".env") and not re.search(r"(example|sample|template|dist)", name):
        return None

    if ext in CODE_EXT:
        language, patterns = CODE_EXT[ext], PATTERNS
    elif ext in CONFIG_EXT or name.startswith(".env") or name in ("Dockerfile", "docker-compose.yml", "docker-compose.yaml", ".mcp.json"):
        language, patterns = CONFIG_EXT.get(ext, "config"), CONFIG_PATTERNS
    elif ext in PROMPT_EXT:
        if not looks_like_prompt_file(rel):
            return None
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                n = sum(1 for _ in fh)
        except OSError:
            return None
        return {"path": rel, "language": "prompt-file", "lines": n,
                "hits": [{"line": 1, "category": "prompt", "label": "Prompt file (by path/name)", "snippet": ""}]}
    else:
        return None

    if is_binary(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return None
    lines = notebook_lines(raw) if ext == ".ipynb" else raw.splitlines()

    code = code_only(lines, language) if patterns is PATTERNS else lines
    hits, seen = [], set()
    secret_lines = []
    for i, line in enumerate(lines, 1):
        if len(line) > 2000:  # minified or data blob
            continue
        if patterns is PATTERNS and (any(p.search(line) for p in SECRET_PATTERNS) or SECRET_ASSIGN.search(line)):
            secret_lines.append(i)
        for category, label, rx in patterns:
            if (i, category) in seen:
                continue
            if rx.search(code[i - 1] if category in PRIMARY else line):
                snippet, had_secret = redact(line.strip()[:max_snippet])
                if had_secret:
                    secret_lines.append(i)
                hits.append({"line": i, "category": category, "label": label, "snippet": snippet})
                seen.add((i, category))
    if not hits:
        return None
    out = {"path": rel, "language": language, "lines": len(lines), "hits": hits}
    if secret_lines:
        out["possible_hardcoded_secret_lines"] = sorted(set(secret_lines))
    return out


def scan_manifest(path: str, rel: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(400_000)
    except OSError:
        return None
    deps = sorted(set(m.group(1) for m in AI_DEP.finditer(text)))
    # "mcp" and "ai"-like short names are noisy in prose; manifests are short enough to accept.
    return {"path": rel, "ai_dependencies": deps} if deps else None


def walk(repo: str, include_tests: bool, max_bytes: int, start: str | None = None):
    """Walk `start` (default: the repo root), yielding paths relative to the repo root."""
    for root, dirs, files in os.walk(start or repo):
        rel_root = os.path.relpath(root, repo)
        dirs[:] = sorted(
            d for d in dirs
            if d not in SKIP_DIRS and not (d.startswith(".") and d not in (".github", ".claude", ".cursor", ".codex", ".vscode"))
            and (include_tests or d.lower() not in TEST_DIR_HINTS)
        )
        for name in sorted(files):
            path = os.path.join(root, name)
            rel = name if rel_root == "." else os.path.join(rel_root, name)
            if os.path.islink(path):
                continue
            try:
                if os.path.getsize(path) > max_bytes:
                    continue
            except OSError:
                continue
            yield path, rel.replace(os.sep, "/")


def unit_of(rel: str) -> str:
    """A coarse 'where does this live' bucket: the first two path segments."""
    parts = rel.split("/")
    if len(parts) == 1:
        return "(repo root)"
    generic = {"src", "app", "lib", "pkg", "internal", "cmd", "services", "apps", "packages", "backend", "frontend", "server", "api"}
    if parts[0] in generic and len(parts) > 2:
        return "/".join(parts[:2])
    return parts[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--out", help="write full JSON results here")
    ap.add_argument("--include-tests", action="store_true", help="also scan test/fixture directories")
    ap.add_argument("--max-snippet", type=int, default=160)
    ap.add_argument("--max-bytes", type=int, default=1_500_000, help="skip files larger than this")
    ap.add_argument("--top", type=int, default=40, help="files to list in the printed summary")
    ap.add_argument("--only", action="append", metavar="SUBPATH",
                    help="scan only this folder (relative to the repo root); repeat for several. "
                         "Paths in the output stay relative to the repo root.")
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo):
        print(f"error: not a directory: {repo}", file=sys.stderr)
        return 2

    starts = [None]
    if args.only:
        starts = []
        for sub in args.only:
            full = os.path.normpath(os.path.join(repo, sub))
            if full != repo and not full.startswith(repo + os.sep):
                print(f"error: --only {sub!r} is outside the repo", file=sys.stderr)
                return 2
            if not os.path.isdir(full):
                print(f"error: --only {sub!r} is not a folder in the repo", file=sys.stderr)
                return 2
            starts.append(full)

    files, manifests, scanned = [], [], 0
    seen_paths: set[str] = set()
    walked = []
    for start in starts:
        for path, rel in walk(repo, args.include_tests, args.max_bytes, start):
            if rel not in seen_paths:
                seen_paths.add(rel)
                walked.append((path, rel))
    if args.only:
        # Root manifests say which AI libraries the folder can use, so read them too.
        for name in sorted(MANIFESTS):
            path = os.path.join(repo, name)
            if os.path.isfile(path) and name not in seen_paths:
                walked.append((path, name))
    for path, rel in walked:
        scanned += 1
        if os.path.basename(rel) in MANIFESTS:
            m = scan_manifest(path, rel)
            if m:
                manifests.append(m)
            continue
        res = scan_file(path, rel, args.max_snippet)
        if res:
            files.append(res)

    # Context-only categories are kept only where the file is AI-relevant by itself,
    # or sits in a directory that contains an AI-relevant file (harness code tends to
    # live next to the call site).
    def primary(f):
        return any(h["category"] in PRIMARY for h in f["hits"]) or f["language"] == "prompt-file"

    hot_dirs = {os.path.dirname(f["path"]) for f in files if primary(f)}
    kept = []
    for f in files:
        if primary(f):
            f["relevance"] = "primary"
            kept.append(f)
        elif os.path.dirname(f["path"]) in hot_dirs or any(h["category"] in ("tool_definition", "prompt", "retrieval_memory") for h in f["hits"]):
            f["relevance"] = "context"
            kept.append(f)
    files = kept

    cat_counts = Counter(h["category"] for f in files for h in f["hits"])
    units: dict[str, Counter] = defaultdict(Counter)
    for f in files:
        for h in f["hits"]:
            units[unit_of(f["path"])][h["category"]] += 1

    call_sites = [
        {"file": f["path"], "line": h["line"], "category": h["category"], "label": h["label"], "snippet": h["snippet"]}
        for f in files for h in f["hits"] if h["category"] in CALLS
    ]

    result = {
        "repo": os.path.basename(repo),
        "scope": args.only or ["(whole repo)"],
        "files_walked": scanned,
        "files_with_signals": len(files),
        "category_counts": dict(cat_counts),
        "call_sites": call_sites,
        "units": {u: dict(c) for u, c in sorted(units.items())},
        "manifests": manifests,
        "files": sorted(files, key=lambda f: f["path"]),
    }
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1)

    # ---- printed summary ----------------------------------------------------
    p = print
    p(f"Repo: {result['repo']}   files walked: {scanned}   files with AI signals: {len(files)}")
    if args.only:
        p(f"Scope: only {', '.join(args.only)} (paths below are relative to the repo root)")
    if not files:
        p("\nNo signals found. Before concluding the repo has no LLM code, check: other languages,")
        p("in-house gateway clients, config-driven agents, and dependency manifests.")
    p("\nSignals by category:")
    for c, n in cat_counts.most_common():
        p(f"  {c:18} {n}")
    if manifests:
        p("\nAI dependencies in manifests:")
        for m in manifests:
            p(f"  {m['path']}: {', '.join(m['ai_dependencies'])}")
    p("\nWhere signals cluster (candidate system locations):")
    for u, c in sorted(units.items(), key=lambda kv: -sum(kv[1].values())):
        core = ", ".join(f"{k}={v}" for k, v in c.most_common() if k in (*CALLS, "agent_framework", "tool_definition", "mcp", "prompt", "retrieval_memory"))
        p(f"  {u:40} {core}")
    n_text = sum(cs["category"] == "llm_call" for cs in call_sites)
    p(f"\nCandidate model calls ({len(call_sites)}: {n_text} text generation, {len(call_sites) - n_text} other models). Check each one in the code:")
    for cs in call_sites[:200]:
        p(f"  {cs['file']}:{cs['line']}  [{cs['label']}]  {cs['snippet'][:100]}")
    if len(call_sites) > 200:
        p(f"  ... {len(call_sites) - 200} more in the JSON output")
    called = {cs["file"] for cs in call_sites}
    urls = [f"{f['path']}:{h['line']}" for f in files if f["path"] not in called
            for h in f["hits"] if h["category"] == "provider_url"]
    if urls:
        p(f"\nA provider's address but no call found in the file; check for raw HTTP calls: {', '.join(urls[:20])}")
    p(f"\nTop files by signal count (showing up to {args.top}):")
    ranked = sorted(files, key=lambda f: (f["relevance"] != "primary", -len(f["hits"])))
    for f in ranked[: args.top]:
        cats = Counter(h["category"] for h in f["hits"])
        p(f"  {f['path']} ({f['lines']} lines, {f['relevance']}): " + ", ".join(f"{k}={v}" for k, v in cats.most_common()))
    flagged = [f for f in files if f.get("possible_hardcoded_secret_lines")]
    if flagged:
        p("\nPossible hardcoded secrets (values redacted; report location only, never the value):")
        for f in flagged:
            p(f"  {f['path']}: lines {f['possible_hardcoded_secret_lines']}")
    if args.out:
        p(f"\nFull results: {args.out}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # output piped into head/less and cut off; the JSON file is already written
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
