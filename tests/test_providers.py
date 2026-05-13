import asyncio
import unittest
from unittest.mock import patch

from subagent_router.normalization import normalize_request
from subagent_router.providers import ProviderCapabilities, ProviderConfig
from subagent_router.providers.openai_compat import OpenAICompatibleProvider


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }


class FakeAsyncClient:
    posted_json = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def post(self, *args, **kwargs):
        FakeAsyncClient.posted_json = kwargs["json"]
        return FakeResponse()


class ProviderTests(unittest.TestCase):
    def test_openai_compatible_forwards_parallel_tool_calls_when_enabled(self):
        payload = {
            "model": "deepseek-chat",
            "parallel_tool_calls": True,
            "input": "use a tool",
            "tools": [
                {
                    "type": "function",
                    "name": "exec_command",
                    "description": "run",
                    "parameters": {"type": "object", "properties": {}},
                }
            ],
        }
        normalized = normalize_request(payload)
        provider = OpenAICompatibleProvider(
            ProviderConfig(
                name="deepseek",
                kind="cloud",
                provider_type="deepseek",
                base_url="http://localhost:9000/v1",
                api_key="sk-test",
                capabilities=ProviderCapabilities(supports_parallel_tool_calls=True),
                send_parallel_tool_calls=True,
            )
        )

        with patch("subagent_router.providers.openai_compat.httpx.AsyncClient", FakeAsyncClient):
            asyncio.run(provider.chat(normalized))

        self.assertTrue(FakeAsyncClient.posted_json["parallel_tool_calls"])


if __name__ == "__main__":
    unittest.main()



class FakeStreamResponse:
    """Mock httpx streaming response that yields SSE lines."""
    def __init__(self, chunks):
        self._chunks = chunks
        self._index = 0

    def raise_for_status(self):
        return None

    async def aiter_lines(self):
        for chunk in self._chunks:
            yield chunk

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None


class FakeStreamingAsyncClient:
    """Mock httpx AsyncClient that supports .stream() context manager and yields SSE lines."""
    posted_json = None
    chunks = [
        'data: {"choices": [{"delta": {"content": "Hello"}, "finish_reason": null}], "model": "test-model"}\n',
        'data: {"choices": [{"delta": {"content": " world"}, "finish_reason": null}], "model": "test-model"}\n',
        'data: {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}}\n',
        'data: [DONE]\n',
    ]

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    def stream(self, method, url, **kwargs):
        FakeStreamingAsyncClient.posted_json = kwargs.get("json")
        return _FakeStreamCM(FakeStreamResponse(self.chunks))


class _FakeStreamCM:
    """Async context manager wrapping a FakeStreamResponse."""
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        return self._response

    async def __aexit__(self, exc_type, exc, tb):
        pass




    async def post(self, *args, **kwargs):
        FakeAsyncClient.posted_json = kwargs["json"]
        return FakeResponse()


class StreamingProviderTests(unittest.TestCase):
    def test_openai_compatible_stream_chat_yields_chunks(self):
        payload = {
            "model": "deepseek-chat",
            "input": "hello",
            "stream": True,
        }
        normalized = normalize_request(payload)
        provider = OpenAICompatibleProvider(
            ProviderConfig(
                name="deepseek",
                kind="cloud",
                provider_type="openai-compatible",
                base_url="http://localhost:9000/v1",
                api_key="sk-test",
            )
        )

        with patch("subagent_router.providers.openai_compat.httpx.AsyncClient", FakeStreamingAsyncClient):
            chunks = []
            async def collect():
                async for chunk in provider.stream_chat(normalized):
                    chunks.append(chunk)
            asyncio.run(collect())

        self.assertEqual(len(chunks), 3)
        self.assertEqual(chunks[0].delta_content, "Hello")
        self.assertEqual(chunks[1].delta_content, " world")
        self.assertEqual(chunks[2].finish_reason, "stop")
        self.assertIsNotNone(chunks[2].usage)
        self.assertEqual(chunks[2].usage.get("total_tokens"), 3)

    def test_stream_chat_includes_stream_true_in_body(self):
        payload = {
            "model": "deepseek-chat",
            "input": "hello",
            "stream": True,
        }
        normalized = normalize_request(payload)
        provider = OpenAICompatibleProvider(
            ProviderConfig(
                name="deepseek",
                kind="cloud",
                provider_type="openai-compatible",
                base_url="http://localhost:9000/v1",
                api_key="sk-test",
            )
        )

        with patch("subagent_router.providers.openai_compat.httpx.AsyncClient", FakeStreamingAsyncClient):
            async def collect():
                async for chunk in provider.stream_chat(normalized):
                    pass
            asyncio.run(collect())

        self.assertTrue(FakeStreamingAsyncClient.posted_json.get("stream"))
        self.assertEqual(FakeStreamingAsyncClient.posted_json.get("model"), "deepseek-chat")

    def test_mock_deepseek_stream_chat_yields_single_chunk(self):
        from subagent_router.providers.deepseek import MockDeepSeekProvider
        from subagent_router.providers import ProviderConfig, StreamChunk

        provider = MockDeepSeekProvider(
            ProviderConfig(
                name="deepseek",
                kind="cloud",
                provider_type="deepseek",
                base_url="http://localhost:9000/v1",
                model="deepseek-chat",
            )
        )
        payload = {
            "model": "deepseek-chat",
            "input": "hello",
            "stream": True,
        }
        normalized = normalize_request(payload)
        chunks = []
        async def collect():
            async for chunk in provider.stream_chat(normalized):
                chunks.append(chunk)
        asyncio.run(collect())

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].finish_reason, "stop")
        self.assertIsNotNone(chunks[0].usage)


if __name__ == "__main__":
    unittest.main()
