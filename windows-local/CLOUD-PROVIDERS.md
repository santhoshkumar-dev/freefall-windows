# Cloud providers

The accounts and individual models below still require live validation. Model listings are informational and may include models that do not support the generation endpoint.

| Provider | API and setup |
|---|---|
| OpenAI | [Responses and Models](https://developers.openai.com/api/reference/responses/overview) |
| Anthropic Claude | [Messages](https://platform.claude.com/docs/en/api/messages/create) and [Models](https://platform.claude.com/docs/en/api/models/list) |
| Google Gemini | [GenerateContent](https://aistudio.google.com/api-reference/generate-content) and [Models](https://aistudio.google.com/api-reference/models) |
| xAI Grok | [Chat Completions and model catalog](https://docs.grok.com/developers/rest-api-reference/inference/chat) |
| OpenRouter | Chat Completions, key check and [model metadata](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties). OpenRouter selects a host for the chosen model. |
| DeepSeek, Mistral, Groq and Together | Compatible chat and catalog. [DeepSeek](https://api-docs.deepseek.com/api/list-models/) · [Mistral](https://docs.mistral.ai/) · [Groq](https://console.groq.com/docs/models) · [Together](https://docs.together.ai/docs/inference/sdk-integrations) |
| Fireworks, Cerebras and Cohere | Serverless Fireworks catalog, Cerebras Models, and Cohere native Chat with catalog. [Fireworks](https://docs.fireworks.ai/tools-sdks/openai-compatibility) · [Cerebras](https://inference-docs.cerebras.ai/api-reference/models/list-models) · [Cohere](https://docs.cohere.com/v2/reference/chat) |
| Kimi, Z.ai and Alibaba | Compatible chat. Use manual model IDs if catalog access is unavailable. Use an international Kimi key or the configured Model Studio workspace endpoint. [Kimi](https://www.kimi.ai/resources/model-api) · [Z.ai](https://docs.z.ai/api-reference/llm/chat-completion) · [Alibaba](https://www.alibabacloud.com/help/en/model-studio/error-code) |
| Azure OpenAI | Resource key and HTTPS resource base URL ending in /openai/v1. Use a deployment ID for inference. [Azure v1 API](https://learn.microsoft.com/en-us/azure/foundry/openai/api-version-lifecycle?tabs=key) |
| Vertex AI | Express mode API key and manual publisher model ID. [Express mode REST](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/express-mode/api-reference) |
| Amazon Bedrock | Bedrock API key, regional Runtime HTTPS URL ending in /openai/v1 and a compatible model ID. [Bedrock Chat Completions](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-chat-completions.html) |
| Perplexity | Native [Agent API](https://docs.perplexity.ai/docs/agent-api/quickstart) with a manual model ID and no web tools |
| Custom | HTTPS Chat Completions base URL. Use a manual model ID if the service has no model-list endpoint. |

## Suggested text defaults

These picks were checked against provider documentation for interactive assistant use. The account catalog remains authoritative for availability, and Freefall does not silently switch if the selected model disappears.

| Provider | Suggested model |
|---|---|
| Gemini | Gemini Helium with low thinking for everyday requests. [Google choosing guide](https://aistudio.google.com/docs/choosing-a-model) |
| OpenAI | GPT-6.1 Terra, described by OpenAI as suited to precise computer use. Not yet tested live in Freefall. [OpenAI models](https://developers.openai.com/api/docs/models) |
| Claude | Haiku 5.5 for interactive latency and routing. [Claude models](https://platform.claude.com/docs/en/models/overview) |
| xAI | Grok 4.7, xAI's current chat recommendation. [Grok models](https://docs.grok.com/developers/models) |
| OpenRouter | Gemini Helium using the explicit Google model ID. [OpenRouter model](https://openrouter.ai/google/gemini-helium) |
| DeepSeek | DeepSeek Flash using the stable alias. [DeepSeek updates](https://api-docs.deepseek.com/updates/) |
| Mistral | Small 4 using the Small alias. [Mistral Small 4](https://docs.mistral.ai/models/mistral-small-4-0-26-03/) |
| Groq and Cerebras | Qwen 3.8 27B on Groq (image input, Drive clicking not yet reliable) and GPT OSS 120B on Cerebras (text only). [Groq](https://console.groq.com/docs/models) · [Cerebras](https://inference-docs.cerebras.ai/models/choose-a-model) |
| Together and Fireworks | DeepSeek V4.1 Flash 1017 using provider-specific IDs. [Together](https://docs.together.ai/docs/serverless/models) · [Fireworks](https://docs.fireworks.ai/guides/recommended-models) |
| Cohere | Command A+. [Cohere](https://docs.cohere.com/v2/changelog/command-a-plus-05-2026) |
| Moonshot, Z.ai and Alibaba | Kimi K3.1 Pro, GLM 5.4 and Qwen Flash, respectively. [Kimi](https://www.kimi.ai/resources/model-api) · [Z.ai](https://docs.z.ai/guides/overview/quick-start) · [Alibaba](https://www.alibabacloud.com/help/en/model-studio/text-generation-model) |
| Perplexity | GPT-6 Luna through the Agent API. [Perplexity pricing](https://docs.perplexity.ai/docs/getting-started/pricing) |

Azure, Bedrock, Vertex Express and custom endpoints use a model or deployment ID confirmed for the configured account or endpoint. Voice works with Gemini, OpenAI and the Foundry testing option below. Gemini Live does the listening. [Google Live model guide](https://aistudio.google.com/docs/models/gemini-live-1)

## Microsoft Foundry, for temporary testing

Tick **Temporary testing: use Microsoft Foundry (Luna)** in Settings → Models and choose a project `.env` file that holds `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT_LUNA`. Freefall remembers the path, reads the file when it signs in, and keeps the short-lived token in memory. It never copies or logs the secret. Untick the box to return to the previous provider.

Gemini Live turns speech into text with the saved Gemini key, and Foundry plans the task. If Gemini Live fails, Freefall says so and sends each phrase to a deployment named `whisper` on the same Azure resource, at most 3 a minute.
