import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, SecretStr


PROVIDERS = {
    "groq": ("Groq", "https://api.groq.com/openai/v1/chat/completions"),
    "openai": ("OpenAI", "https://api.openai.com/v1/chat/completions"),
}


class ModelConfig(BaseModel):
    provider: str
    model: str
    api_key: SecretStr


class LLMError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def complete_json(config: ModelConfig, messages: list[dict[str, str]]) -> dict:
    provider = PROVIDERS.get(config.provider)
    if provider is None:
        raise LLMError("Choose a supported AI provider in AI settings.")
    body = json.dumps({
        "model": config.model,
        "messages": messages,
        "response_format": {"type": "json_object"},
        "max_completion_tokens": 4096,
    }).encode()
    request = Request(provider[1], data=body, headers={
        "Authorization": f"Bearer {config.api_key.get_secret_value()}",
        "Content-Type": "application/json",
    })
    try:
        with build_opener(NoRedirect()).open(request, timeout=25) as response:
            completion = json.loads(response.read(256 * 1024))
        result = json.loads(completion["choices"][0]["message"]["content"])
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        return result
    except HTTPError as error:
        status = error.code
        error.close()
        if status in (401, 403):
            raise LLMError("The provider refused access. Check your API key and model permissions.") from None
        if status == 429:
            raise LLMError("The provider rate limit or quota was reached. Try again later.") from None
        raise LLMError("The provider could not complete the request. Check the model ID and its JSON mode support.") from None
    except (URLError, OSError):
        raise LLMError("Could not reach the AI provider. Try again.") from None
    except (ValueError, KeyError, TypeError, IndexError):
        raise LLMError("The model returned an invalid JSON response. Try again.") from None
