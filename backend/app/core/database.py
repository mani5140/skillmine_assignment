"""SQLite persistence layer for task history."""

from __future__ import annotations

import json
import aiosqlite
from datetime import datetime
from typing import Optional

from app.models.schemas import TaskState, TaskStatus, TraceEvent, SubTask

DB_PATH = "tasks.db"


async def init_db():
    """Create tables if they don't exist."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                status TEXT NOT NULL,
                sub_tasks TEXT NOT NULL DEFAULT '[]',
                trace TEXT NOT NULL DEFAULT '[]',
                final_result TEXT NOT NULL DEFAULT '',
                total_tokens_used INTEGER NOT NULL DEFAULT 0,
                steps_taken INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
        """)
        await db.commit()


async def save_task(task: TaskState):
    """Save or update a task in the database."""
    async with aiosqlite.connect(DB_PATH) as db:
        sub_tasks_json = json.dumps(
            [st.model_dump(mode="json") for st in task.sub_tasks], default=str
        )
        trace_json = json.dumps(
            [te.model_dump(mode="json") for te in task.trace], default=str
        )

        await db.execute(
            """
            INSERT OR REPLACE INTO tasks 
            (id, goal, status, sub_tasks, trace, final_result, total_tokens_used, steps_taken, created_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.id,
                task.goal,
                task.status.value,
                sub_tasks_json,
                trace_json,
                task.final_result,
                task.total_tokens_used,
                task.steps_taken,
                task.created_at.isoformat(),
                task.completed_at.isoformat() if task.completed_at else None,
            ),
        )
        await db.commit()


async def get_task(task_id: str) -> Optional[TaskState]:
    """Retrieve a task by ID."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            return _row_to_task(row)


async def get_all_tasks() -> list[TaskState]:
    """Retrieve all tasks, ordered by creation time descending."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM tasks ORDER BY created_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [_row_to_task(row) for row in rows]


async def delete_task(task_id: str) -> bool:
    """Delete a task by ID. Returns True if deleted."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        await db.commit()
        return cursor.rowcount > 0


def _row_to_task(row) -> TaskState:
    """Convert a database row to a TaskState."""
    sub_tasks_data = json.loads(row["sub_tasks"])
    trace_data = json.loads(row["trace"])

    sub_tasks = [SubTask(**st) for st in sub_tasks_data]
    trace = [TraceEvent(**te) for te in trace_data]

    return TaskState(
        id=row["id"],
        goal=row["goal"],
        status=TaskStatus(row["status"]),
        sub_tasks=sub_tasks,
        trace=trace,
        final_result=row["final_result"],
        total_tokens_used=row["total_tokens_used"],
        steps_taken=row["steps_taken"],
        created_at=datetime.fromisoformat(row["created_at"]),
        completed_at=datetime.fromisoformat(row["completed_at"]) if row["completed_at"] else None,
    )
