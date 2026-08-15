"""API routes for task management."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.core.database import save_task, get_task, get_all_tasks, delete_task
from app.models.schemas import TaskCreate, TaskState, TaskStatus

router = APIRouter(prefix="/api")


@router.post("/tasks")
async def create_task(body: TaskCreate):
    if not body.goal.strip():
        raise HTTPException(status_code=400, detail="Goal cannot be empty")
    task = TaskState(goal=body.goal.strip())
    await save_task(task)
    return {"id": task.id, "status": task.status.value}


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    task = await get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"id": task.id, "goal": task.goal, "status": task.status.value, "final_result": task.final_result}


@router.get("/tasks")
async def list_tasks():
    tasks = await get_all_tasks()
    return [{"id": t.id, "goal": t.goal, "status": t.status.value, "created_at": t.created_at.isoformat()} for t in tasks]


@router.delete("/tasks/{task_id}")
async def remove_task(task_id: str):
    deleted = await delete_task(task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "deleted"}
