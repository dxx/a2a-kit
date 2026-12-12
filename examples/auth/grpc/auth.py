"""gRPC 认证示例的公共定义。

认证在 ServerInterceptor 完成：从 gRPC metadata 的 `a2a-agent-key` 中取出 API key，
校验通过后把可信身份写入 ContextVar（`current_grpc_auth`），
`GRPCStreamingAwareContextBuilder` 会把它搬进 `ServerCallContext.state['auth']`，
业务 Agent 通过 `RequestContext.auth` 拿到该身份。

header_parameters 里的内容是客户端原样传上来的，不能直接当身份用；
两者不要混淆。
"""

import grpc

from a2a_server import AgentRequest, AgentResponse, RequestContext, RunnableAgent
from a2a_server.grpc import current_grpc_auth


TOKENS: dict[str, str] = {
    "alice-token": "alice",
    "bob-token": "bob",
    "guest-token": "guest",
}
"""演示用的 API key 表，值是 key 对应的 user_id。真实场景应换成数据库或密钥服务校验。"""

VALID_USER_IDS: set[str] = {"alice", "bob"}
"""合法的 user_id 列表。"""


def verify_api_key(api_key: str | None) -> str | None:
    """校验 API key，返回 user_id；key 无效返回 None。"""
    if not api_key:
        return None
    return TOKENS.get(api_key)


def _metadata_dict(handler_call_details: grpc.HandlerCallDetails) -> dict[str, str]:
    """把 gRPC metadata 转成小写 key 的 dict。"""
    return {
        key.lower(): value if isinstance(value, str) else value.decode("utf-8")
        for key, value in (handler_call_details.invocation_metadata or ())
    }


def _deny_handler(handler: grpc.RpcMethodHandler, message: str) -> grpc.RpcMethodHandler:
    """构造一个直接以 UNAUTHENTICATED 拒绝请求的 handler。"""

    async def abort_unary_unary(request, context):
        await context.abort(grpc.StatusCode.UNAUTHENTICATED, message)

    async def abort_unary_stream(request, context):
        await context.abort(grpc.StatusCode.UNAUTHENTICATED, message)
        yield  # 让函数成为 async generator

    kwargs = {
        "request_deserializer": handler.request_deserializer,
        "response_serializer": handler.response_serializer,
    }
    if handler.unary_unary:
        return grpc.unary_unary_rpc_method_handler(abort_unary_unary, **kwargs)
    if handler.unary_stream:
        return grpc.unary_stream_rpc_method_handler(abort_unary_stream, **kwargs)
    return handler


class AuthServerInterceptor(grpc.aio.ServerInterceptor):
    """gRPC 认证拦截器。

    校验 metadata 中的 API key（`a2a-agent-key`），并判断 user_id 是否合法。
    不通过直接以 UNAUTHENTICATED 拒绝，请求不会进入业务逻辑。

    校验通过后把身份写入 `current_grpc_auth`（可信身份）。
    """

    def __init__(self, valid_user_ids: set[str] | None = None) -> None:
        self.valid_user_ids = valid_user_ids or VALID_USER_IDS

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)
        if handler is None:
            return None

        metadata = _metadata_dict(handler_call_details)
        user_id = verify_api_key(metadata.get("a2a-agent-key"))

        if user_id is None:
            return _deny_handler(handler, "Unauthorized")
        if user_id not in self.valid_user_ids:
            return _deny_handler(handler, f"Invalid user_id: {user_id}")

        current_grpc_auth.set(user_id)
        return handler


class AuthenticatedAgent(RunnableAgent):
    """在业务执行前读取可信身份的 Agent 包装器。

    认证结果由 AuthServerInterceptor 写入 `current_grpc_auth`，
    再经 builder 搬进 state['auth']，这里通过 RequestContext.auth 拿到已验证的 user_id。
    """

    def __init__(self, inner: RunnableAgent) -> None:
        self._inner = inner

    async def invoke(self, request: AgentRequest, context: RequestContext) -> AgentResponse:
        user_id = self._user_id(context)
        print(f"[auth] 用户 {user_id}")
        return await self._inner.invoke(request, context)

    async def stream(self, request: AgentRequest, context: RequestContext):
        user_id = self._user_id(context)
        print(f"[auth] 用户 {user_id}")
        async for item in self._inner.stream(request, context):
            yield item

    def _user_id(self, context: RequestContext) -> str:
        user_id = context.auth
        if not user_id:
            raise PermissionError("未认证")
        return user_id
