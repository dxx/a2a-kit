import sys_path

import grpc
import httpx
from a2a.client.card_resolver import A2ACardResolver
from a2a.client.errors import A2AClientError

from a2a_client import A2AClientAgent, AgentRequest, RequestContext
from a2a_common import PROTOCOL_GRPC


async def send(client_agent: A2AClientAgent, api_key: str | None, content: str) -> None:
    """发送一条消息。

    API key 通过 header_parameters 传出去，它只是客户端原样携带的字符串；
    服务端校验后得到的可信身份在 RequestContext.auth 里。

    对 gRPC 客户端，header_parameters 会被 SDK 转成 metadata（key 小写），
    所以这里的 `a2a-agent-key` 最终以同名 metadata 传给拦截器。
    """
    header_parameters = {}
    if api_key:
        header_parameters["a2a-agent-key"] = api_key

    request = AgentRequest(content=content, context_id="user_id")

    request_context = RequestContext(
        header_parameters=header_parameters
    )

    try:
        async for item in client_agent.send_streaming_message(request, request_context):
            if item.content:
                print(f"Agent: {item.content}")
    except A2AClientError as e:
        print(f"请求被拒绝: {e}")
    except ValueError as e:
        print(f"任务失败: {e}")


async def main():
    agent_url = "http://127.0.0.1:8080"

    async with httpx.AsyncClient(timeout=30) as client:
        resolver = A2ACardResolver(client, base_url=agent_url)
        # Agent Card 是公开路径，不需要认证
        agent_card = await resolver.get_agent_card()

        # 使用 gRPC 协议
        client_agent = A2AClientAgent(
            agent_card=agent_card,
            protocol_binding=PROTOCOL_GRPC,
            httpx_client=client,
            grpc_channel_factory=grpc.aio.insecure_channel,
        )

        print("--- 1. 不带 API key ---")
        await send(client_agent, None, "你好啊")

        print("--- 2. API key 无效 ---")
        await send(client_agent, "invalid-key", "你好啊")

        print("--- 3. user_id 不合法 ---")
        await send(client_agent, "guest-token", "你好啊")

        print("--- 4. 正常 API key ---")
        await send(client_agent, "alice-token", "你好啊")

        print("--- 5. 另一个正常 API key ---")
        await send(client_agent, "bob-token", "你好啊")

        await client_agent.close()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
