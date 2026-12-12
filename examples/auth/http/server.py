import sys_path

import uvicorn
from a2a.types import (
    AgentCard,
    AgentCapabilities,
    AgentSkill,
    AgentInterface,
    HTTPAuthSecurityScheme,
    SecurityRequirement,
    SecurityScheme,
)
from a2a_common import PROTOCOL_JSON_RPC, PROTOCOL_VERSION_1_0, PROTOCOL_VERSION_0_3
from a2a_server import A2AServerAgent
from examples.auth.http.auth import AuthMiddleware, AuthenticatedAgent
from examples.langgraph_agent.agent import LangGraphAgent
from fastapi import FastAPI


def build_security_schemes() -> dict[str, SecurityScheme]:
    """声明本 Agent 使用的认证方式。

    bearerAuth 表示请求头 Authorization: Bearer <token>。
    客户端可以据此知道该往哪个 header 里放凭据，
    SDK 的 AuthInterceptor 也是按这里声明的 scheme 自动附加凭据。
    """
    return {
        "bearerAuth": SecurityScheme(
            http_auth_security_scheme=HTTPAuthSecurityScheme(
                scheme="bearer",
                description="Bearer token 认证",
            )
        )
    }


def build_security_requirements() -> list[SecurityRequirement]:
    """声明调用本 Agent 需要通过 bearerAuth 认证。

    schemes 的 value 是该 scheme 要求的 scope 列表，
    这里不细分 scope，留空即可。
    """
    requirement = SecurityRequirement()
    requirement.schemes["bearerAuth"]
    return [requirement]


def run():
    host = "127.0.0.1"
    port = 8080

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
                # A2AServerAgent 处理请求的 url path
                url=f"http://{host}:{port}/a2a/jsonrpc",
                # JSONRPC, HTTP+JSON 或 GRPC
                protocol_binding=PROTOCOL_JSON_RPC, 
                protocol_version=PROTOCOL_VERSION_1_0 # 协议版本 1.0
            ),
            AgentInterface(
                url=f"http://{host}:{port}/a2a/jsonrpc",
                protocol_binding=PROTOCOL_JSON_RPC,
                protocol_version=PROTOCOL_VERSION_0_3 # 兼容 0.3
            )
        ],
        version="0.0.1",
        default_input_modes=["text/plain", "application/json"],
        default_output_modes=["text/plain", "application/json"],
        capabilities=AgentCapabilities(streaming=True),
        skills=[skill],
        # 认证规范：声明本 Agent 需要 bearer 认证，客户端据此放置凭据
        security_schemes=build_security_schemes(),
        security_requirements=build_security_requirements(),
    )

    server_agent = A2AServerAgent(
        agent=runnable_agent,
        agent_card=agent_card,
        enable_http_v0_3_compat=True # 开启 0.3 版本兼容
    )

    app = FastAPI()

    server_agent.attach_app_server(app)

    # 认证在中间件完成：校验 Bearer token，失败直接返回 401。
    # 校验通过后身份写入 scope['auth']，SDK 会搬进 state['auth']，
    # 业务侧通过 RequestContext.auth 读取。
    app.add_middleware(AuthMiddleware)

    uvicorn.run(
        app,
        host=host,
        port=port,
    )


if __name__ == "__main__":
    run()
