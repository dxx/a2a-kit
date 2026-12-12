import sys_path

import asyncio

import grpc
import uvicorn
from a2a.types import (
    AgentCard,
    AgentCapabilities,
    AgentSkill,
    AgentInterface,
    APIKeySecurityScheme,
    SecurityRequirement,
    SecurityScheme,
)
from a2a_common import PROTOCOL_GRPC, PROTOCOL_VERSION_1_0, PROTOCOL_VERSION_0_3
from a2a_server import A2AServerAgent
from a2a_server.grpc import init_grpc_server, init_compat_grpc_server
from examples.auth.grpc.auth import AuthServerInterceptor, AuthenticatedAgent
from examples.langgraph_agent.agent import LangGraphAgent
from fastapi import FastAPI


def build_security_schemes() -> dict[str, SecurityScheme]:
    """声明本 Agent 使用的认证方式。

    apiKeyAuth 表示请求 metadata 中携带 `a2a-agent-key: <api_key>`。
    """
    return {
        "apiKeyAuth": SecurityScheme(
            api_key_security_scheme=APIKeySecurityScheme(
                name="a2a-agent-key",
                location="header",
                description="API key 认证",
            )
        )
    }


def build_security_requirements() -> list[SecurityRequirement]:
    """声明调用本 Agent 需要通过 apiKeyAuth 认证。"""
    requirement = SecurityRequirement()
    requirement.schemes["apiKeyAuth"]
    return [requirement]


async def run():
    host = "127.0.0.1"
    port = 8080
    grpc_port = 18080
    compat_grpc_port = 18081

    runnable_agent = AuthenticatedAgent(LangGraphAgent())

    skill = AgentSkill(
        id="test",
        name="技能测试",
        description="测试",
        tags=["你好"],
        examples=["你好", "hello"],
        input_modes=["text/plain", "application/json"],
        output_modes=["text/plain", "application/json"],
    )

    agent_card = AgentCard(
        name="a2a_server_agent",
        description="测试A2A服务",
        # 协议说明
        supported_interfaces=[
            AgentInterface(
                url=f"{host}:{grpc_port}",
                protocol_binding=PROTOCOL_GRPC,
                protocol_version=PROTOCOL_VERSION_1_0,  # 协议版本 1.0
            ),
            AgentInterface(
                url=f"{host}:{compat_grpc_port}",
                protocol_binding=PROTOCOL_GRPC,
                protocol_version=PROTOCOL_VERSION_0_3,  # 兼容 0.3
            ),
        ],
        version="0.0.1",
        default_input_modes=["text/plain", "application/json"],
        default_output_modes=["text/plain", "application/json"],
        capabilities=AgentCapabilities(streaming=True),
        skills=[skill],
        # 认证规范：声明本 Agent 需要 API key 认证，客户端据此放置凭据
        security_schemes=build_security_schemes(),
        security_requirements=build_security_requirements(),
    )

    server_agent = A2AServerAgent(
        agent=runnable_agent,
        agent_card=agent_card,
        enable_http_v0_3_compat=True,  # 开启 0.3 版本兼容
    )

    app = FastAPI()

    server_agent.attach_app_server(app)

    handler = server_agent.request_handler()

    interceptor = AuthServerInterceptor()

    grpc_server = grpc.aio.server(interceptors=[interceptor])
    grpc_server.add_insecure_port(f"{host}:{grpc_port}")
    init_grpc_server(grpc_server, handler)

    # 兼容旧版本的 grpc 服务
    compat_grpc_server = grpc.aio.server(interceptors=[interceptor])
    compat_grpc_server.add_insecure_port(f"{host}:{compat_grpc_port}")
    init_compat_grpc_server(compat_grpc_server, handler)

    config = uvicorn.Config(app, host=host, port=port)
    uvicorn_server = uvicorn.Server(config)

    try:
        await asyncio.gather(
            grpc_server.start(),
            compat_grpc_server.start(),
            uvicorn_server.serve(),  # 阻塞等待服务
        )
    except asyncio.exceptions.CancelledError:
        ...
    finally:
        await grpc_server.stop(None)
        await compat_grpc_server.stop(None)


if __name__ == "__main__":
    asyncio.run(run())
