import asyncio
import logging
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from pydantic_ai.messages import ModelMessagesTypeAdapter

from app.agents.exception_agent import ExceptionAgent
from app.core.config import settings
from app.db.dao.analysis_conversations import (
    append_event,
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    set_conversation_title,
)
from app.db.dao.historical_anomalies import (
    create_anomaly,
    get_anomaly,
    ignore_anomaly,
    list_anomalies,
    update_anomaly_check,
)
from app.db.dao.repositories import get_repository, list_repositories
from app.models.response import BaseRespModel
from app.models.schemas import AnalyzeRequest

router = APIRouter(prefix="/analysis", tags=["analysis"])
logger = logging.getLogger(__name__)
active_conversations: set[UUID] = set()


async def run_analysis(request: AnalyzeRequest):
    agent = await ExceptionAgent.create(
        settings, request.repository_ids, request.model_id, load_repositories=False
    )
    return await agent.analyze(request)


@router.post("", response_model=BaseRespModel)
async def analyze(request: AnalyzeRequest):
    try:
        return BaseRespModel(data=await run_analysis(request))
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(status_code=502, detail=f"Agent analysis failed: {exc}") from exc


@router.post("/manual", response_model=BaseRespModel)
async def analyze_manual(request: AnalyzeRequest):
    try:
        return BaseRespModel(data=await run_analysis(request))
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(status_code=502, detail=f"Agent analysis failed: {exc}") from exc


@router.get("/historical-anomalies", response_model=BaseRespModel)
async def historical_anomalies():
    return BaseRespModel(data=await list_anomalies())


@router.post("/historical-anomalies/{anomaly_id}/ignore", response_model=BaseRespModel)
async def ignore_historical_anomaly(anomaly_id: UUID):
    if not await ignore_anomaly(anomaly_id):
        raise HTTPException(status_code=404, detail="历史异常不存在")
    return BaseRespModel(data={"status": "ignored"})


@router.post("/historical-anomalies/{anomaly_id}/check", response_model=BaseRespModel)
async def check_historical_anomaly(anomaly_id: UUID):
    anomaly = await get_anomaly(anomaly_id)
    if not anomaly:
        raise HTTPException(status_code=404, detail="历史异常不存在")
    repository_ids = [int(item) for item in anomaly["repository_ids"]]
    agent = await ExceptionAgent.create(settings, repository_ids)
    try:
        result = await agent.check(anomaly["title"], anomaly["description"], anomaly["logs"])
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(status_code=502, detail=f"异常检查失败: {exc}") from exc
    status = "fixed" if result.fixed else "unfixed"
    await update_anomaly_check(anomaly_id, status, result.summary)
    return BaseRespModel(data={"status": status, "summary": result.summary})


@router.post("/conversations", response_model=BaseRespModel[dict[str, UUID]], status_code=201)
async def new_conversation(request: AnalyzeRequest):
    return BaseRespModel(data={"id": await create_conversation(request)})


@router.get("/conversations", response_model=BaseRespModel)
async def conversations():
    return BaseRespModel(data=await list_conversations())


@router.get("/conversations/{conversation_id}", response_model=BaseRespModel)
async def conversation_history(conversation_id: UUID, response: Response):
    conversation = await get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    response.headers["Cache-Control"] = "no-store"
    return BaseRespModel(data={"request": conversation["request"], "events": conversation["events"]})


@router.delete("/conversations/{conversation_id}")
async def remove_conversation(conversation_id: UUID):
    if not await delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="对话不存在")
    return BaseRespModel(data={"deleted": True})


@router.websocket("/ws")
async def analysis_websocket(websocket: WebSocket):
    await websocket.accept()
    events: asyncio.Queue[dict] = asyncio.Queue()
    pending: list[str] = []
    unprocessed: list[str] = []
    processed_count = 0
    model_history = []
    conversation_id: UUID | None = None
    anomaly_reported = False
    agent: ExceptionAgent | None = None
    analysis_task = receive_task = event_task = None

    def report(event: str, message: str) -> None:
        events.put_nowait({"type": "progress", "event": event, "message": message})

    def status(state: str, message: str) -> None:
        events.put_nowait({"type": "status", "status": state, "message": message})

    async def publish(event: dict, history: str | None = None) -> None:
        if conversation_id is not None:
            await append_event(conversation_id, event, history)
        events.put_nowait(event)

    async def run_rounds(request: AnalyzeRequest, supplements: tuple[str, ...] = ()) -> None:
        nonlocal agent, processed_count, anomaly_reported
        while True:
            if conversation_id is not None:
                supplements = tuple(unprocessed)
            status("started", "正在处理补充信息" if supplements else "分析任务已启动")
            try:
                if agent is None:
                    report("prepare", "正在准备输入分析")
                    agent = await ExceptionAgent.create(
                        settings,
                        request.repository_ids,
                        request.model_id,
                        report,
                        load_repositories=False,
                    )
                    agent.message_history = model_history
                previous_history = agent.message_history
                try:
                    result = await agent.analyze(request, supplements)
                    event = {
                        "type": "result",
                        "data": result.model_dump(mode="json"),
                        "usage": agent.last_usage,
                        "anomaly_reported": False,
                    }
                    if not anomaly_reported and result.reportable:
                        try:
                            repositories = (
                                [await get_repository(repository_id) for repository_id in request.repository_ids]
                                if request.repository_ids
                                else await list_repositories()
                            )
                            repository_names = [item["name"] for item in repositories if item]
                            await create_anomaly(
                                title=result.title,
                                description=f"{result.summary}\n\n根因：{result.root_cause}",
                                logs=[entry.model_dump(mode="json") for entry in request.logs],
                                repository_ids=request.repository_ids,
                                repositories=repository_names,
                                conversation_id=conversation_id,
                            )
                            anomaly_reported = True
                            event["anomaly_reported"] = True
                        except Exception:
                            logger.exception("Could not persist historical anomaly")
                    if conversation_id is not None:
                        await set_conversation_title(conversation_id, result.title)
                        event["processed_count"] = processed_count + len(supplements)
                        history = ModelMessagesTypeAdapter.dump_json(agent.message_history).decode()
                        await publish(event, history)
                        processed_count = event["processed_count"]
                        del unprocessed[:len(supplements)]
                    else:
                        events.put_nowait(event)
                except Exception:
                    agent.message_history = previous_history
                    raise
            except Exception:
                logger.exception("WebSocket analysis failed")
                failure = {"type": "error", "message": "本轮分析失败，请检查模型和仓库配置后重试"}
                try:
                    await publish(failure)
                except Exception:
                    logger.exception("Could not persist analysis error")
                    events.put_nowait(failure)

            if not pending:
                status("idle", "可以继续补充信息或追问")
                return
            supplements = tuple(pending)
            pending.clear()

    try:
        try:
            first = await websocket.receive_json()
            if not isinstance(first, dict) or first.get("type") not in ("start", "resume"):
                raise ValueError
            start = first["type"] == "start"
            if "conversation_id" in first:
                requested_id = UUID(str(first["conversation_id"]))
                if requested_id in active_conversations:
                    await websocket.send_json({"type": "error", "message": "此对话正在另一个连接中使用"})
                    await websocket.close(code=1008)
                    return
                active_conversations.add(requested_id)
                conversation_id = requested_id
                saved = await get_conversation(conversation_id)
                if saved is None:
                    raise ValueError
                request = AnalyzeRequest.model_validate(saved["request"])
                model_history = ModelMessagesTypeAdapter.validate_python(saved["model_history"])
                # An anomaly may have committed before an interrupted result write.
                anomaly_reported = saved["anomaly_reported"]
                supplements = []
                for event in saved["events"]:
                    if event["type"] == "user":
                        supplements.append(event["message"])
                    elif event["type"] == "result":
                        processed_count = event["processed_count"]
                unprocessed = supplements[processed_count:]
                start = start and not model_history
            elif start:
                request = AnalyzeRequest.model_validate(first.get("payload"))
            else:
                raise ValueError
        except (ValueError, KeyError):
            await websocket.send_json({"type": "error", "message": "分析请求无效，请检查日志后重试"})
            await websocket.close(code=1008)
            return

        if start:
            analysis_task = asyncio.create_task(run_rounds(request))
        else:
            status("idle", "可以继续补充信息或追问")
        receive_task = asyncio.create_task(websocket.receive_json())
        event_task = asyncio.create_task(events.get())
        while True:
            done, _ = await asyncio.wait({receive_task, event_task}, return_when=asyncio.FIRST_COMPLETED)

            if event_task in done:
                await websocket.send_json(event_task.result())
                event_task = asyncio.create_task(events.get())

            if receive_task in done:
                try:
                    message = receive_task.result()
                except (ValueError, KeyError):
                    message = None
                receive_task = asyncio.create_task(websocket.receive_json())

                if isinstance(message, dict) and message.get("type") == "cancel":
                    if analysis_task is not None:
                        analysis_task.cancel()
                    await websocket.send_json({
                        "type": "status", "status": "cancelled", "message": "分析会话已结束",
                    })
                    await websocket.close()
                    return
                supplement = message.get("message") if isinstance(message, dict) and message.get("type") == "chat" else None
                if not isinstance(supplement, str) or not 0 < len(supplement.strip()) <= 4000:
                    events.put_nowait({"type": "error", "message": "请输入 1 至 4000 字的补充信息"})
                elif len(pending) >= 10:
                    events.put_nowait({"type": "error", "message": "待处理补充信息已满，请稍后重试"})
                else:
                    supplement = supplement.strip()
                    if conversation_id is not None:
                        try:
                            await publish({"type": "user", "message": supplement})
                        except Exception:
                            logger.exception("Could not persist analysis supplement")
                            events.put_nowait({"type": "error", "message": "补充信息保存失败，请重试"})
                            continue
                        unprocessed.append(supplement)
                    if analysis_task is None or analysis_task.done():
                        analysis_task = asyncio.create_task(run_rounds(request, (supplement,)))
                    else:
                        pending.append(supplement)
                        status("queued", "补充信息已加入，本轮结束后继续分析")
    except WebSocketDisconnect:
        pass
    finally:
        tasks = [task for task in (analysis_task, receive_task, event_task) if task is not None]
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)
        if conversation_id is not None:
            active_conversations.discard(conversation_id)
