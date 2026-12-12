import sys_path

import httpx
from a2a.client.card_resolver import A2ACardResolver
from a2a.client.errors import A2AClientError

from a2a_client import A2AClientAgent, AgentRequest, RequestContext


async def send(client_agent: A2AClientAgent, token: str | None, content: str) -> None:
    """发送一条消息。

    token 通过 header_parameters 传出去，它只是客户端原样携带的字符串；
    服务端校验后得到的可信身份在 RequestContext.auth 里。
    """
    header_parameters = {}
    if token:
        # 用 Authorization（大写 A），与 SDK 的 AuthInterceptor 保持一致。
        #
        # httpx 合并 header 的规则（Client._merge_headers）：
        #   1. 先放 client 级（httpx_client.headers）
        #   2. 再用请求级（header_parameters）覆盖
        # 所以请求级优先级更高，client 级默认 header 会被替换掉。
        #   覆盖按 header 名大小写不敏感匹配，
        #   即 client 用 Authorization、请求级用 authorization 也能正确覆盖。
        #
        # 注意：同一个 dict 里不要同时写大小写两种拼法，
        #   那样不会被合并成一条，而是发出两个 header，服务端只读到第一个。
        header_parameters["Authorization"] = f"Bearer {token}"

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

        # 默认使用 jsonrpc
        client_agent = A2AClientAgent(agent_card=agent_card, httpx_client=client)

        print("--- 1. 不带 token ---")
        await send(client_agent, None, "你好啊")

        print("--- 2. token 无效 ---")
        await send(client_agent, "invalid-token", "你好啊")

        print("--- 3. user_id 不合法 ---")
        await send(client_agent, "guest-token", "你好啊")

        print("--- 4. 正常 token ---")
        await send(client_agent, "alice-token", "你好啊")

        print("--- 5. 另一个正常 token ---")
        await send(client_agent, "bob-token", "你好啊")

        await client_agent.close()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
