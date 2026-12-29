"""One private Android conversation backed by a real AstrBot platform adapter."""

import os

os.umask(0o077)
import asyncio
import hashlib
import re
import secrets
import signal
import sqlite3
import time
from pathlib import Path

from aiohttp import web
from astrbot.dashboard.server import AstrBotDashboard

import extensions
from astrbot.core import LogBroker, db_helper
from astrbot.core import astrbot_config as conf
from astrbot.core.core_lifecycle import AstrBotCoreLifecycle
from astrbot.core.message.components import Plain
from astrbot.core.platform import (
    AstrBotMessage,
    MessageMember,
    MessageType,
    Platform,
    PlatformMetadata,
)
from astrbot.core.platform.astr_message_event import AstrMessageEvent

OWNER = "owner"
SID = "fishone:FriendMessage:" + OWNER
PID = os.environ.get("FISH_PERSONA_ID", "fishone")
MODEL = "deepseek/flash"
conf.update(
    admins_id=[OWNER],
    disable_metrics=True,
    disable_builtin_commands=True,
    log_level="WARNING",
    platform=[],
    provider_sources=[
        dict(
            id="deepseek",
            provider="openai",
            enable=True,
            type="openai_chat_completion",
            provider_type="chat_completion",
            key=[os.environ.pop("DEEPSEEK_API_KEY")],
            api_base="https://api.deepseek.com/v1",
            timeout=55,
            proxy="",
            custom_headers={},
        )
    ],
    provider=[
        dict(
            id=MODEL,
            provider_source_id="deepseek",
            model=os.environ.get("FISH_CHAT_MODEL", "deepseek-v4-flash"),
            enable=True,
            model_modalities=["text", "tool_use"],
            custom_extra_body={"thinking": {"type": "disabled"}},
        )
    ],
)
conf["agent"]["config"]["model"].update(provider_id=MODEL, request_max_retries=1)
conf["agent"]["config"]["persona"].update(
    persona_id=PID, tools=["fish_recall_search"], skills=[]
)
conf["provider_settings"].update(
    streaming_response=False,
    computer_use_runtime="none",
    proactive_capability={"add_cron_tools": False},
)
panel_enabled = os.environ.get("FISH_PANEL", "0") == "1"
conf["dashboard"].update(
    enable=panel_enabled,
    host="127.0.0.1",
    port=int(os.environ.get("FISH_PANEL_PORT", "16485")),
)
if not panel_enabled:
    conf["dashboard"]["username"] = "mobile"
if os.getenv("FISH_EMBED_KEY") and os.getenv("FISH_EMBED_URL"):
    conf["provider"].append(
        dict(
            id="fishone-vector",
            type="openai_embedding",
            provider="openai",
            provider_type="embedding",
            enable=True,
            embedding_api_key=os.environ.pop("FISH_EMBED_KEY"),
            embedding_api_base=os.environ["FISH_EMBED_URL"],
            embedding_model=os.getenv(
                "FISH_EMBED_MODEL", "qwen3.7-text-embedding-flash"
            ),
            embedding_dimensions=1024,
            embedding_dimensions_mode="always",
            timeout=20,
            proxy="",
        )
    )
AVAILABLE = ["fish_recall_search", "fish_recall_note", "fish_recall_archive"]
conf["agent"]["config"]["persona"]["tools"] = AVAILABLE
if not re.fullmatch("[a-f0-9]{64}", os.environ.get("FISH_OWNER_HASH", "")):
    raise RuntimeError("Set FISH_OWNER_HASH before starting the service")
db = sqlite3.connect("data/mobile.sqlite")
db.executescript("""
CREATE TABLE IF NOT EXISTS chat(seq INTEGER PRIMARY KEY,uid TEXT,body TEXT,stamp INTEGER,nonce TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS outreach(stamp INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,created INTEGER);
""")
changed = asyncio.Event()


def store(who, body, nonce=None):
    with db:
        db.execute(
            "INSERT INTO chat(uid,body,stamp,nonce) VALUES(?,?,?,?)",
            (who, body, int(time.time()), nonce),
        )
    changed.set()
    return db.execute("select last_insert_rowid()").fetchone()[0]


def deliver(chain):
    text = "".join(c.text for c in chain.chain if isinstance(c, Plain)).strip()
    if text:
        store("bot", text)
    return text


class Event(AstrMessageEvent):
    async def send(self, message):
        if deliver(message):
            await super().send(message)


class Mobile(Platform):
    def meta(self):
        return PlatformMetadata(
            name="fishone",
            description="私人对话",
            id="fishone",
            support_proactive_message=True,
        )

    async def run(self):
        await asyncio.Event().wait()

    async def send_by_session(self, session, message_chain):
        if str(session) == SID:
            last = db.execute(
                "SELECT stamp FROM outreach ORDER BY stamp DESC LIMIT 1"
            ).fetchone()
            gap = extensions.read("tide")["outreach"]["contact_gap"] * 60
            if last and time.time() - last[0] < gap:
                raise RuntimeError("Contact interval")
            if deliver(message_chain):
                with db:
                    db.execute("INSERT INTO outreach VALUES(?)", (int(time.time()),))

    def create_event(self, message):
        return Event(message.message_str, message, self.meta(), message.session_id)

    def accept(self, body, mid):
        msg = AstrBotMessage()
        msg.self_id = "whale"
        msg.sender = MessageMember(OWNER, "你")
        msg.type = MessageType.FRIEND_MESSAGE
        msg.session_id = OWNER
        msg.message_id = mid
        msg.timestamp = int(time.time())
        msg.message = [Plain(body)]
        msg.message_str = body
        msg.raw_message = {}
        event = self.create_event(msg)
        assert event.unified_msg_origin == SID
        self.commit_event(event)


def digest(v):
    return hashlib.sha256(v.encode()).hexdigest()


@web.middleware
async def guard(request, handler):
    if request.path != "/login":
        s = request.headers.get("X-Session", "")
        if (
            not s
            or not db.execute(
                "SELECT 1 FROM sessions WHERE digest=?", (digest(s),)
            ).fetchone()
        ):
            raise web.HTTPUnauthorized()
    response = await handler(request)
    response.headers["Cache-Control"] = "no-store"
    return response


async def login(request):
    code = (await request.text()).strip().replace("-", "").upper()
    if not secrets.compare_digest(digest(code), os.environ["FISH_OWNER_HASH"]):
        raise web.HTTPUnauthorized()
    token = secrets.token_urlsafe(32)
    with db:
        db.execute(
            "INSERT INTO sessions VALUES (?,?)", (digest(token), int(time.time()))
        )
        db.execute(
            "DELETE FROM sessions WHERE rowid NOT IN (SELECT rowid FROM sessions ORDER BY rowid DESC LIMIT 4)"
        )
    return web.json_response({"token": token})


async def logout(request):
    with db:
        db.execute(
            "DELETE FROM sessions WHERE digest=?",
            (digest(request.headers["X-Session"]),),
        )
    return web.json_response({})


async def messages(request):
    def num(key):
        n = request.query.get(key, "0")
        if not re.fullmatch(r"[0-9]{1,15}", n):
            raise web.HTTPBadRequest()
        return int(n)

    after, before = num("After"), num("Before")

    def page():
        fields = "SELECT seq,uid,'',body,stamp FROM chat "
        if before or not after:
            return db.execute(
                fields + "WHERE seq<? ORDER BY seq DESC LIMIT 50", (before or 2**62,)
            ).fetchall()[::-1]
        return db.execute(
            fields + "WHERE seq>? ORDER BY seq LIMIT 50", (after,)
        ).fetchall()

    rows = page()
    if not rows and request.query.get("Wait") == "1":
        changed.clear()
        try:
            await asyncio.wait_for(changed.wait(), 16)
        except TimeoutError:
            pass
        rows = page()
    return web.json_response({"rows": rows, "name": "大肥鱼 · 私聊"})


async def send(request):
    payload = await request.json()
    body, nonce = payload["body"].strip(), payload["nonce"]
    if (
        not 1 <= len(body) <= 2000
        or not re.fullmatch("[a-f0-9]{24,48}", nonce)
        or body.startswith("/")
    ):
        raise web.HTTPBadRequest()
    old = db.execute("SELECT seq,body FROM chat WHERE nonce=?", (nonce,)).fetchone()
    if old:
        if old[1] != body:
            raise web.HTTPConflict()
        return web.json_response({"seq": old[0]})
    if (
        db.execute(
            "SELECT COUNT(*) FROM chat WHERE uid='owner' AND stamp>?",
            (time.time() - 60,),
        ).fetchone()[0]
        >= 18
    ):
        raise web.HTTPTooManyRequests()
    seq = store(OWNER, body, nonce)
    mobile.accept(body, nonce)
    return web.json_response({"seq": seq})


async def info(request):
    tide = extensions.plugin(request.app["core"], "tide")
    recall = extensions.plugin(request.app["core"], "recall")
    state = await tide.shared_state(SID, brief=True)
    return web.json_response(
        {
            "rest": state.get("rest"),
            "mood": {k: state.get(k) for k in ("joy", "stress", "fatigue")},
            "tide": bool(state),
            "recall": recall.owner == SID,
            "count": db.execute("SELECT COUNT(*) FROM chat").fetchone()[0],
        }
    )


async def main():
    global mobile, tide, recall
    core = AstrBotCoreLifecycle(LogBroker(), db_helper)
    await core.initialize()
    try:
        await core.persona_mgr.get_persona(PID)
    except ValueError:
        card = Path(__file__).with_name("persona.md")
        if not card.exists():
            card = card.with_name("persona.example.md")
        await core.persona_mgr.create_persona(
            PID, card.read_text("utf8"), tools=["fish_recall_search"], skills=[]
        )
    if not await core.conversation_manager.get_curr_conversation_id(SID):
        await core.conversation_manager.new_conversation(SID, persona_id=PID)
    mobile = Mobile(
        {"id": "fishone", "type": "fishone", "enable": True}, core.event_queue
    )
    core.platform_manager.get_insts().append(mobile)
    plugins = {
        m.name: m.star_cls for m in core.star_context.get_all_stars() if m.activated
    }
    print("loaded", list(plugins), flush=True)
    tide = plugins["astrbot_plugin_fish_tide"]
    recall = plugins["astrbot_plugin_fish_recall"]
    assert tide.store and recall.owner == SID
    try:
        await recall._current(create=True)
    except Exception as exc:
        print("Recall init", type(exc).__name__, flush=True)
    extensions.JOURNAL.mkdir(parents=True, exist_ok=True)
    if not (extensions.ROOT / "fish-tools-v1").exists():
        persona = await core.persona_mgr.get_persona(PID)
        await core.persona_mgr.update_persona(
            PID, tools=list(dict.fromkeys([*(persona.tools or []), *AVAILABLE]))
        )
        (extensions.ROOT / "fish-tools-v1").touch()
    panels = []
    if panel_enabled:
        dashboard = AstrBotDashboard(
            core,
            db_helper,
            core.dashboard_shutdown_event,
            str(Path("data/dist").resolve()),
        )
        panels.append(asyncio.create_task(dashboard.run()))
    task = asyncio.create_task(core.start())
    await asyncio.sleep(0.5)
    api = web.Application(middlewares=[guard], client_max_size=192 * 1024)
    api.add_routes(
        [
            web.post("/login", login),
            web.post("/logout", logout),
            web.get("/messages", messages),
            web.post("/messages", send),
            web.get("/info", info),
        ]
    )
    daily = extensions.mount(api, core, db)
    runner = web.AppRunner(api, access_log=None)
    await runner.setup()
    await web.TCPSite(
        runner, "127.0.0.1", int(os.environ.get("FISH_PORT", "19451"))
    ).start()
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    print("fishone ready", flush=True)
    await asyncio.wait(
        [task, asyncio.create_task(stop.wait())], return_when=asyncio.FIRST_COMPLETED
    )
    daily.cancel()
    core.dashboard_shutdown_event.set()
    await runner.cleanup()
    await core.stop()
    await asyncio.gather(*panels, daily, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
