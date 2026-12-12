"""JSON-RPC 认证示例的公共定义。

认证在中间件完成：校验请求头里的 Bearer token，得到 user_id，
再判断 user_id 是否合法。校验通过后把身份写入 scope['auth']，
SDK 的 DefaultServerCallContextBuilder 会把它搬到 ServerCallContext.state['auth']，
业务 Agent 通过 RequestContext.auth 拿到该身份。

header_parameters 里的内容是客户端原样传上来的，不能直接当身份用；
两者不要混淆。
"""

from a2a_server import AgentRequest, AgentResponse, RequestContext, RunnableAgent
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp


AGENT_CARD_PATH = "/.well-known/agent-card.json"
"""公开的 Agent Card 路径，不需要认证。"""


TOKENS: dict[str, str] = {
    "alice-token": "alice",
    "bob-token": "bob",
    "guest-token": "guest",
}
"""演示用的 token 表，值是 token 对应的 user_id。真实场景应换成 JWT 校验或 introspection 接口。"""

VALID_USER_IDS: set[str] = {"alice", "bob"}
"""合法的 user_id 列表。"""


def verify_token(token: str | None) -> str | None:
    """校验 Bearer token，返回 user_id；token 无效返回 None。"""
    if not token:
        return None
    return TOKENS.get(token)


def extract_bearer_token(request: Request) -> str | None:
    """从请求头中取出 Bearer token。

    Starlette 的 Headers 大小写不敏感，Authorization / authorization 都能取到。
    客户端同时发了两个同名 header 时，这里只会读到第一个。
    """
    value = request.headers.get("authorization")
    if not value:
        return None
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


class AuthMiddleware(BaseHTTPMiddleware):
    """认证中间件。

    校验 Bearer token，并判断 user_id 是否合法。
    不通过直接返回 401，请求不会进入业务逻辑。

    校验通过后写入 scope['auth']（可信身份）。
    """

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self.public_paths = {AGENT_CARD_PATH}
        self.valid_user_ids = VALID_USER_IDS

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self.public_paths:
            return await call_next(request)

        user_id = verify_token(extract_bearer_token(request))
        if user_id is None:
            return JSONResponse({"error": "Unauthorized"}, status_code=401)

        if user_id not in self.valid_user_ids:
            return JSONResponse(
                {"error": f"Invalid user_id: {user_id}"}, status_code=401
            )

        request.scope["auth"] = user_id
        return await call_next(request)


class AuthenticatedAgent(RunnableAgent):
    """在业务执行前读取可信身份的 Agent 包装器。

    认证结果由 AuthMiddleware 写入 state['auth']，这里通过
    RequestContext.auth 拿到已验证的 user_id。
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
