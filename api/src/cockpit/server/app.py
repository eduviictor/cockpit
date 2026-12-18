import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import datetime
from enum import IntEnum
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator

from cockpit.app.answer_questions import AnswerQuestions
from cockpit.app.archive_session import ArchiveSession
from cockpit.app.background_command import BackgroundCommand
from cockpit.app.cancel_queued_message import CancelQueuedMessage
from cockpit.app.change_effort import ChangeEffort
from cockpit.app.change_model import ChangeModel
from cockpit.app.change_permission_mode import ChangePermissionMode
from cockpit.app.create_session import CreateSession
from cockpit.app.delete_session import DeleteSession
from cockpit.app.get_agent import GetAgent
from cockpit.app.get_agent_settings import AgentSettings, GetAgentSettings
from cockpit.app.get_changes import GetChanges
from cockpit.app.get_conversation import GetConversation
from cockpit.app.get_plan_usage import GetPlanUsage
from cockpit.app.interrupt_session import InterruptSession
from cockpit.app.list_agents import ListAgents
from cockpit.app.list_folders import ListFolders
from cockpit.app.list_mcp_servers import ListMcpServers
from cockpit.app.list_sessions import ListSessions
from cockpit.app.pause_session import PauseSession
from cockpit.app.pin_session import PinSession
from cockpit.app.read_artifact import ReadArtifact
from cockpit.app.read_queue_now import ReadQueueNow
from cockpit.app.registry import SessionRegistry, TextEvent
from cockpit.app.rename_session import RenameSession
from cockpit.app.resolve_permission import ResolvePermission
from cockpit.app.restart_session import RestartSession
from cockpit.app.resume_session import ResumeSession
from cockpit.app.run_command import RunCommand
from cockpit.app.save_agent_rules import SaveAgentRules
from cockpit.app.save_agent_settings import SaveAgentSettings
from cockpit.app.see_session import SeeSession
from cockpit.app.send_message import SendMessage
from cockpit.app.stop_command import StopCommand
from cockpit.app.subscribe_push import SubscribePush
from cockpit.app.unsubscribe_push import UnsubscribePush
from cockpit.core.errors import (
    AgentNotFoundError,
    ArtifactNotFoundError,
    AttachmentsUnavailableError,
    CockpitError,
    DangerConfirmationRequiredError,
    InvalidFolderError,
    InvalidStateError,
    LiveInTerminalError,
    NotARepoError,
    NotSupervisedError,
    RulesNotSupportedError,
    SessionNotFoundError,
    SettingsNotSupportedError,
    SettingUnavailableError,
    StalePermissionError,
    UnknownAccountError,
    UpdateInProgressError,
    WorktreeUnavailableError,
)
from cockpit.core.models import (
    Account,
    Agent,
    AgentDetail,
    Changes,
    ChatEntry,
    Effort,
    FolderListing,
    Image,
    McpServer,
    ModelChoice,
    PermissionMode,
    PlanUsage,
    PushSubscription,
    Session,
    Upload,
)
from cockpit.core.ports import PushSubscriptions, SessionCatalog, UsageSource, Workspace
from cockpit.server.release import Releases, Version

logger = logging.getLogger(__name__)

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
ALLOWED_ORIGINS = {"http://127.0.0.1:3000", "http://localhost:3000"}
_FORWARDED_HOST = "x-forwarded-host"
_TAILSCALE_LOGIN = "tailscale-user-login"
_STATUS = {
    SessionNotFoundError: 404,
    ArtifactNotFoundError: 404,
    AgentNotFoundError: 404,
    RulesNotSupportedError: 409,
    SettingsNotSupportedError: 409,
    InvalidFolderError: 400,
    NotARepoError: 400,
    WorktreeUnavailableError: 409,
    AttachmentsUnavailableError: 409,
    InvalidStateError: 409,
    StalePermissionError: 409,
    LiveInTerminalError: 409,
    NotSupervisedError: 404,
    UpdateInProgressError: 409,
    SettingUnavailableError: 409,
    DangerConfirmationRequiredError: 428,
}
_KEEPALIVE_SECONDS = 15
_ARTIFACT_HEADERS = {
    "Content-Security-Policy": "sandbox allow-scripts",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


_ATTACHMENTS_LIMIT = 5


class _Attaching(BaseModel):
    images: list[Image] = Field(default=[], max_length=_ATTACHMENTS_LIMIT)
    files: list[Upload] = Field(default=[], max_length=_ATTACHMENTS_LIMIT)

    @model_validator(mode="after")
    def _few_enough(self) -> "_Attaching":
        if len(self.images) + len(self.files) > _ATTACHMENTS_LIMIT:
            raise ValueError(f"at most {_ATTACHMENTS_LIMIT} attachments")
        return self


class NewSession(_Attaching):
    cwd: str
    account: Account
    prompt: str
    title: str | None = None
    isolated: bool = False
    # Kept across retries of one submission: a repeat returns the session it already made.
    request_id: str | None = Field(default=None, min_length=1, max_length=64)


class PushKey(BaseModel):
    key: str


class Unsubscribe(BaseModel):
    endpoint: str


class NewMode(BaseModel):
    mode: PermissionMode


class NewTitle(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class Archived(BaseModel):
    archived: bool


class Pinned(BaseModel):
    pinned: bool


class NewModel(BaseModel):
    model: ModelChoice | None


class NewEffort(BaseModel):
    effort: Effort | None


class NewCommand(BaseModel):
    command: str = Field(min_length=1, max_length=10_000)


class NewMessage(_Attaching):
    text: str
    # Cut the running turn and read this one right away (Ctrl+Enter).
    now: bool = False


class QuestionAnswers(BaseModel):
    request_id: str
    answers: dict[str, str]


class PermissionAnswer(BaseModel):
    request_id: str
    allow: bool
    confirm_dangerous: bool = False
    remember: bool = False


class _Days(IntEnum):
    DAY = 1
    WEEK = 7


class NewRules(BaseModel):
    text: str


class NewSettings(BaseModel):
    values: dict[str, Any]


class Remote(BaseModel):
    host: str
    origin: str
    login: str


def _host_names(request: Request) -> list[str]:
    hosts = [request.headers.get("host", "")]
    forwarded = request.headers.get(_FORWARDED_HOST)
    if forwarded is not None:
        hosts.append(forwarded)
    return [h.rsplit(":", 1)[0] for h in hosts]


def _is_local(names: list[str], origin: str | None) -> bool:
    return all(n in ALLOWED_HOSTS for n in names) and origin in ({None} | ALLOWED_ORIGINS)


def _is_owner_via_tailscale(
    request: Request, names: list[str], origin: str | None, remote: Remote | None
) -> bool:
    # Only `tailscale serve` reaches the Next proxy from outside, and it sets the login header.
    return (
        remote is not None
        and len(names) == 2
        and names[0] in ALLOWED_HOSTS
        and names[1] == remote.host
        and request.headers.get(_TAILSCALE_LOGIN) == remote.login
        and origin in (None, remote.origin)
    )


def _forbidden() -> Response:
    return JSONResponse({"error": "forbidden"}, status_code=403)


DISCOVER_SECONDS = 10


async def _discover_forever(discover: Callable[[], Awaitable[object]], every: float) -> None:
    while True:
        try:
            await discover()
        except Exception:
            logger.exception("session discovery failed")
        await asyncio.sleep(every)


def create_app(
    registry: SessionRegistry,
    discover: Callable[[], Awaitable[object]] | None = None,
    every: float = DISCOVER_SECONDS,
    remote: Callable[[], Remote | None] | None = None,
    update: Callable[[], None] | None = None,
    releases: Releases | None = None,
    push_key: str | None = None,
    subscriptions: PushSubscriptions | None = None,
    usage: UsageSource | None = None,
    workspace: Workspace | None = None,
    catalog: SessionCatalog | None = None,
    home: Path | None = None,
    accounts: Sequence[Account] = tuple(Account),
    agents_dir: Path | None = None,
) -> FastAPI:
    descriptors = agents_dir or (home or Path.home()) / ".config" / "agents"

    def local_now() -> datetime:
        return datetime.now().astimezone()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Before serving: a pause arriving mid-reattach would miss the CLI and leave it running.
        await registry.reattach()
        task = asyncio.create_task(_discover_forever(discover, every)) if discover else None
        yield
        if task is not None:
            task.cancel()

    app = FastAPI(
        # No schema means no /docs or /redoc either.
        title="cockpit",
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Any page in the browser can reach 127.0.0.1: block DNS rebinding, foreign origins
        # and the form posts that skip the CORS preflight.
        # The Next proxy rewrites Host to this server and keeps the browser's in x-forwarded-host.
        names = _host_names(request)
        origin = request.headers.get("origin")
        if not _is_local(names, origin):
            # In a thread: the Tailscale CLI must not stall the streams of everyone else.
            me = await asyncio.to_thread(remote) if remote else None
            if not _is_owner_via_tailscale(request, names, origin, me):
                return _forbidden()
        is_json = (request.headers.get("content-type") or "").startswith("application/json")
        if request.method == "POST" and not is_json:
            return _forbidden()
        return await call_next(request)

    @app.exception_handler(CockpitError)
    async def cockpit_error(_request: Request, exc: CockpitError) -> Response:
        return JSONResponse(exc.body(), status_code=_STATUS.get(type(exc), 400))

    @app.get("/api/version")
    async def version() -> Version | None:
        # None outside the service (make dev): the app then shows no version at all.
        if releases is None:
            return None
        return await asyncio.to_thread(releases.version)

    @app.post("/api/update", status_code=202)
    async def update_server() -> dict[str, bool]:
        if update is None:
            raise NotSupervisedError
        if releases is not None and (await asyncio.to_thread(releases.version)).updating:
            raise UpdateInProgressError
        # Let the response reach the phone before the process goes away.
        asyncio.get_running_loop().call_later(0.5, update)
        return {"ok": True}

    @app.get("/api/sessions")
    async def list_sessions() -> list[Session]:
        return await ListSessions(registry)()

    @app.get("/api/accounts")
    async def list_accounts() -> list[Account]:
        return list(accounts)

    @app.post("/api/sessions")
    async def create_session(body: NewSession) -> Session:
        if body.account not in accounts:
            raise UnknownAccountError
        return await CreateSession(registry, workspace)(
            body.cwd,
            body.account,
            body.prompt,
            body.title,
            body.isolated,
            images=body.images,
            files=body.files,
            request_id=body.request_id,
        )

    @app.get("/api/sessions/{session_id}/conversation")
    async def conversation(session_id: str) -> list[ChatEntry]:
        return await GetConversation(registry)(session_id)

    @app.post("/api/sessions/{session_id}/messages")
    async def send_message(session_id: str, body: NewMessage) -> Session:
        return await SendMessage(registry)(session_id, body.text, body.images, body.now, body.files)

    @app.post("/api/sessions/{session_id}/commands")
    async def run_command(session_id: str, body: NewCommand) -> Session:
        return await RunCommand(registry)(session_id, body.command)

    @app.post("/api/sessions/{session_id}/commands/{run_id}/stop")
    async def stop_command(session_id: str, run_id: str) -> Session:
        return await StopCommand(registry)(session_id, run_id)

    @app.post("/api/sessions/{session_id}/permission")
    async def permission(session_id: str, body: PermissionAnswer) -> Session:
        return await ResolvePermission(registry)(
            session_id, body.request_id, body.allow, body.confirm_dangerous, body.remember
        )

    @app.post("/api/sessions/{session_id}/answers")
    async def answers(session_id: str, body: QuestionAnswers) -> Session:
        return await AnswerQuestions(registry)(session_id, body.request_id, body.answers)

    @app.get("/api/sessions/{session_id}/changes")
    async def changes(session_id: str) -> Changes:
        if workspace is None:
            return Changes(repo=False)
        return await GetChanges(registry, workspace)(session_id)

    @app.get("/api/sessions/{session_id}/artifact")
    async def artifact(session_id: str, path: str) -> Response:
        page = await asyncio.to_thread(ReadArtifact(registry), session_id, path)
        # The page runs in a sandbox with no origin: it can neither read the cockpit nor call the API.
        return Response(page, media_type="text/html; charset=utf-8", headers=_ARTIFACT_HEADERS)

    @app.post("/api/sessions/{session_id}/interrupt")
    async def interrupt(session_id: str) -> Session:
        return await InterruptSession(registry)(session_id)

    @app.post("/api/sessions/{session_id}/queue/read")
    async def read_queue(session_id: str) -> Session:
        return await ReadQueueNow(registry)(session_id)

    @app.post("/api/sessions/{session_id}/queue/{message_id}/cancel")
    async def cancel_queued(session_id: str, message_id: str) -> Session:
        return await CancelQueuedMessage(registry)(session_id, message_id)

    @app.post("/api/sessions/{session_id}/background")
    async def background(session_id: str) -> Session:
        return await BackgroundCommand(registry)(session_id)

    @app.post("/api/sessions/{session_id}/mode")
    async def change_mode(session_id: str, body: NewMode) -> Session:
        return await ChangePermissionMode(registry)(session_id, body.mode)

    @app.post("/api/sessions/{session_id}/model")
    async def change_model(session_id: str, body: NewModel) -> Session:
        return await ChangeModel(registry)(session_id, body.model)

    @app.post("/api/sessions/{session_id}/effort")
    async def change_effort(session_id: str, body: NewEffort) -> Session:
        return await ChangeEffort(registry)(session_id, body.effort)

    @app.post("/api/sessions/{session_id}/pause")
    async def pause(session_id: str) -> Session:
        return await PauseSession(registry)(session_id)

    @app.post("/api/sessions/{session_id}/archive")
    async def archive(session_id: str, body: Archived) -> Session:
        return await ArchiveSession(registry)(session_id, body.archived)

    @app.post("/api/sessions/{session_id}/seen")
    async def see(session_id: str) -> Session:
        return SeeSession(registry)(session_id)

    @app.delete("/api/sessions/{session_id}", status_code=204)
    async def delete(session_id: str) -> None:
        if catalog is None:
            raise NotSupervisedError
        await DeleteSession(registry, catalog)(session_id)

    @app.post("/api/sessions/{session_id}/pin")
    async def pin(session_id: str, body: Pinned) -> Session:
        return PinSession(registry)(session_id, body.pinned)

    @app.post("/api/sessions/{session_id}/title")
    async def rename(session_id: str, body: NewTitle) -> Session:
        return RenameSession(registry)(session_id, body.title)

    @app.post("/api/sessions/{session_id}/resume")
    async def resume(session_id: str) -> Session:
        return await ResumeSession(registry)(session_id)

    @app.post("/api/sessions/{session_id}/restart")
    async def restart(session_id: str) -> Session:
        return await RestartSession(registry)(session_id)

    @app.get("/api/sessions/{session_id}/mcp")
    async def mcp_servers(session_id: str) -> list[McpServer]:
        return await ListMcpServers(registry)(session_id)

    @app.get("/api/folders")
    async def folders(path: str | None = None) -> FolderListing:
        return await asyncio.to_thread(ListFolders(home or Path.home()), path)

    @app.get("/api/usage")
    async def plan_usage() -> list[PlanUsage]:
        # None outside the service: the panel then hides the strip.
        return await GetPlanUsage(usage)() if usage else []

    @app.get("/api/agents")
    async def list_agents() -> list[Agent]:
        return await asyncio.to_thread(ListAgents(descriptors, local_now))

    @app.get("/api/agents/{agent_id}")
    async def get_agent(agent_id: str, days: _Days = _Days.DAY) -> AgentDetail:
        return await asyncio.to_thread(GetAgent(descriptors, local_now), agent_id, int(days))

    @app.post("/api/agents/{agent_id}/rules", status_code=204)
    async def save_agent_rules(agent_id: str, body: NewRules) -> None:
        await asyncio.to_thread(SaveAgentRules(descriptors), agent_id, body.text)

    @app.get("/api/agents/{agent_id}/settings")
    async def get_agent_settings(agent_id: str) -> AgentSettings:
        return await asyncio.to_thread(GetAgentSettings(descriptors), agent_id)

    @app.post("/api/agents/{agent_id}/settings", status_code=204)
    async def save_agent_settings(agent_id: str, body: NewSettings) -> None:
        await asyncio.to_thread(SaveAgentSettings(descriptors), agent_id, body.values)

    @app.get("/api/push/key")
    async def get_push_key() -> PushKey | None:
        # None outside a push setup: the app then hides the switch.
        return PushKey(key=push_key) if push_key and subscriptions else None

    @app.post("/api/push/subscribe", status_code=204)
    async def push_subscribe(body: PushSubscription) -> None:
        if subscriptions is None:
            raise NotSupervisedError
        SubscribePush(subscriptions)(body)

    @app.post("/api/push/unsubscribe", status_code=204)
    async def push_unsubscribe(body: Unsubscribe) -> None:
        if subscriptions is None:
            raise NotSupervisedError
        UnsubscribePush(subscriptions)(body.endpoint)

    @app.get("/api/events")
    async def events() -> StreamingResponse:
        queue = registry.subscribe()

        async def stream() -> AsyncIterator[str]:
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), _KEEPALIVE_SECONDS)
                    except TimeoutError:
                        # A named event, not a comment: the page sees it and knows the stream is alive.
                        yield "event: ping\ndata: {}\n\n"
                        continue
                    if isinstance(event, TextEvent):
                        yield f"event: text\ndata: {event.model_dump_json()}\n\n"
                        continue
                    yield f"data: {json.dumps(event.model_dump(mode='json'))}\n\n"
            finally:
                registry.unsubscribe(queue)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform"},
        )

    return app
