"""API routes: task creation, status, history, SSE streaming, human-in-the-loop, rerun."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.gatherer import GathererAgent
from app.agents.analyser import AnalyserAgent
from app.agents.writer import WriterAgent
from app.core.database import save_task, get_task, get_all_tasks, delete_task
from app.core.orchestrator import Orchestrator
from app.models.schemas import (
    AgentRole,
    TaskCreate,
    TaskRerun,
    TaskState,
    TaskStatus,
    TraceEvent,
)

router = APIRouter(prefix="/api")

# Active tasks being processed (for cancellation and approval)
_active_tasks: dict[str, asyncio.Task] = {}
_active_orchestrators: dict[str, Orchestrator] = {}


def _task_to_response(task: TaskState) -> dict:
    """Convert TaskState to a JSON-serializable response dict."""
    return {
        "id": task.id,
        "goal": task.goal,
        "status": task.status.value,
        "sub_tasks": [
            {
                "id": st.id,
                "description": st.description,
                "assigned_agent": st.assigned_agent.value,
                "status": st.status.value,
                "result": st.result,
                "error": st.error,
                "retries": st.retries,
                "started_at": st.started_at.isoformat() if st.started_at else None,
                "completed_at": st.completed_at.isoformat() if st.completed_at else None,
            }
            for st in task.sub_tasks
        ],
        "trace": [
            {
                "timestamp": te.timestamp.isoformat(),
                "agent": te.agent.value,
                "event_type": te.event_type,
                "message": te.message,
                "context_snapshot": te.context_snapshot,
                "token_usage": te.token_usage,
            }
            for te in task.trace
        ],
        "final_result": task.final_result,
        "total_tokens_used": task.total_tokens_used,
        "created_at": task.created_at.isoformat(),
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


@router.post("/tasks")
async def create_task(body: TaskCreate):
    """Create a new research task and return its ID immediately."""
    if not body.goal.strip():
        raise HTTPException(status_code=400, detail="Goal cannot be empty")

    task = TaskState(goal=body.goal.strip())
    await save_task(task)

    return {
        "id": task.id,
        "status": task.status.value,
        "human_in_the_loop": body.human_in_the_loop,
    }


@router.get("/tasks/{task_id}/stream")
async def stream_task(task_id: str, human_in_the_loop: bool = False):
    """
    SSE endpoint: starts task execution and streams trace events in real-time.
    Pass ?human_in_the_loop=true to enable step-by-step approval.
    """
    task = await get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.status not in (TaskStatus.PENDING, TaskStatus.FAILED):
        # Task already running or completed — replay existing trace
        async def _replay():
            for event in task.trace:
                yield f"data: {json.dumps({'type': 'trace', 'event': {'timestamp': event.timestamp.isoformat(), 'agent': event.agent.value, 'event_type': event.event_type, 'message': event.message, 'context_snapshot': event.context_snapshot, 'token_usage': event.token_usage}})}\n\n"
            yield f"data: {json.dumps({'type': 'complete', 'task': _task_to_response(task)})}\n\n"

        return StreamingResponse(
            _replay(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    async def _event_generator() -> AsyncGenerator[str, None]:
        """Run the orchestrator and yield trace events as SSE."""
        event_queue: asyncio.Queue[TraceEvent | None] = asyncio.Queue()

        def emit_event(event: TraceEvent):
            event_queue.put_nowait(event)

        # Set up orchestrator with agents
        orchestrator = Orchestrator()
        orchestrator.human_in_the_loop = human_in_the_loop
        gatherer = GathererAgent()
        analyser = AnalyserAgent()
        writer = WriterAgent()

        orchestrator.register_agent(AgentRole.GATHERER, gatherer.execute)
        orchestrator.register_agent(AgentRole.ANALYSER, analyser.execute)
        orchestrator.register_agent(AgentRole.WRITER, writer.execute)

        # Store orchestrator reference for approval/cancel
        _active_orchestrators[task_id] = orchestrator

        # Run orchestrator in background
        async def _run():
            try:
                result = await orchestrator.run(task, emit=emit_event)
                await save_task(result)
            except asyncio.CancelledError:
                task.status = TaskStatus.FAILED
                task.final_result = "Task was cancelled by the user."
                task.completed_at = datetime.utcnow()
                await save_task(task)
                emit_event(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="cancelled",
                        message="Task cancelled.",
                    )
                )
            except Exception as e:
                task.status = TaskStatus.FAILED
                task.final_result = f"Unexpected system error: {str(e)}"
                task.completed_at = datetime.utcnow()
                emit_event(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="failed",
                        message=f"System error: {str(e)}",
                    )
                )
                await save_task(task)
            finally:
                event_queue.put_nowait(None)  # Signal completion

        runner = asyncio.create_task(_run())
        _active_tasks[task_id] = runner

        try:
            while True:
                event = await asyncio.wait_for(event_queue.get(), timeout=300)
                if event is None:
                    break

                event_data = {
                    "type": "trace",
                    "event": {
                        "timestamp": event.timestamp.isoformat(),
                        "agent": event.agent.value,
                        "event_type": event.event_type,
                        "message": event.message,
                        "context_snapshot": event.context_snapshot,
                        "token_usage": event.token_usage,
                    },
                }
                yield f"data: {json.dumps(event_data)}\n\n"

        except asyncio.TimeoutError:
            task.status = TaskStatus.FAILED
            task.final_result = "Task timed out waiting for response."
            task.completed_at = datetime.utcnow()
            await save_task(task)

        finally:
            _active_tasks.pop(task_id, None)
            _active_orchestrators.pop(task_id, None)

        # Send final complete event
        updated_task = await get_task(task_id)
        if updated_task:
            yield f"data: {json.dumps({'type': 'complete', 'task': _task_to_response(updated_task)})}\n\n"

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    """Get the current status and result of a task."""
    task = await get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return _task_to_response(task)


@router.get("/tasks")
async def list_tasks():
    """List all tasks (history)."""
    tasks = await get_all_tasks()
    return [_task_to_response(t) for t in tasks]


@router.delete("/tasks/{task_id}")
async def remove_task(task_id: str):
    """Delete a task from history."""
    # Cancel if still running
    runner = _active_tasks.get(task_id)
    if runner and not runner.done():
        runner.cancel()
        _active_tasks.pop(task_id, None)
        _active_orchestrators.pop(task_id, None)

    deleted = await delete_task(task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "deleted"}


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    """Cancel a running task."""
    orchestrator = _active_orchestrators.get(task_id)
    if orchestrator:
        orchestrator.cancel()

    runner = _active_tasks.get(task_id)
    if runner and not runner.done():
        runner.cancel()
        # Wait briefly for the task to clean up
        try:
            await asyncio.wait_for(asyncio.shield(runner), timeout=2)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass

        task = await get_task(task_id)
        if task and task.status == TaskStatus.RUNNING:
            task.status = TaskStatus.FAILED
            task.final_result = "Task was cancelled by the user."
            task.completed_at = datetime.utcnow()
            await save_task(task)

        _active_tasks.pop(task_id, None)
        _active_orchestrators.pop(task_id, None)
        return {"status": "cancelled"}

    raise HTTPException(status_code=404, detail="No active task found with this ID")


@router.post("/tasks/{task_id}/approve")
async def approve_step(task_id: str):
    """Approve the pending step in human-in-the-loop mode."""
    orchestrator = _active_orchestrators.get(task_id)
    if not orchestrator:
        raise HTTPException(status_code=404, detail="No active task found")

    orchestrator.approve_step()
    return {"status": "approved"}


@router.post("/tasks/{task_id}/reject")
async def reject_step(task_id: str):
    """Reject (skip) the pending step in human-in-the-loop mode."""
    orchestrator = _active_orchestrators.get(task_id)
    if not orchestrator:
        raise HTTPException(status_code=404, detail="No active task found")

    orchestrator.reject_step()
    return {"status": "rejected"}


@router.post("/tasks/{task_id}/rerun")
async def rerun_task(task_id: str, body: TaskRerun):
    """Rerun a completed/failed task with an optionally adjusted goal."""
    original = await get_task(task_id)
    if not original:
        raise HTTPException(status_code=404, detail="Original task not found")

    new_goal = body.goal.strip() if body.goal.strip() else original.goal
    new_task = TaskState(goal=new_goal)
    await save_task(new_task)

    return {
        "id": new_task.id,
        "status": new_task.status.value,
        "goal": new_task.goal,
        "human_in_the_loop": body.human_in_the_loop,
    }
