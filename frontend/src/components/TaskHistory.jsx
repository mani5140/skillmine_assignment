import React from 'react';
import { DeleteIcon, RerunIcon } from './Icons';
import './TaskHistory.css';

const STATUS_COLORS = {
  completed: '#34d399',
  failed: '#f87171',
  partial: '#fbbf24',
  running: '#60a5fa',
  pending: '#94a3b8',
};

function TaskHistory({ tasks, onViewTask, onRefresh, onDeleteTask, onRerunTask }) {
  const handleDelete = async (e, taskId) => {
    e.stopPropagation();
    if (!confirm('Delete this task?')) return;
    if (onDeleteTask) await onDeleteTask(taskId);
  };

  const handleRerun = (e, task) => {
    e.stopPropagation();
    if (onRerunTask) onRerunTask(task);
  };

  return (
    <div className="task-history">
      <div className="history-header">
        <h2>Task History</h2>
        <button className="refresh-btn" onClick={onRefresh}>
          Refresh
        </button>
      </div>

      {tasks.length === 0 ? (
        <div className="history-empty">
          No tasks yet. Start a new research task to see it here.
        </div>
      ) : (
        <div className="history-list">
          {tasks.map((task) => (
            <div
              key={task.id}
              className="history-item"
              onClick={() => onViewTask(task)}
            >
              <div className="history-item-left">
                <div className="history-goal">{task.goal}</div>
                <div className="history-meta">
                  <span>
                    {task.created_at
                      ? new Date(task.created_at).toLocaleString()
                      : '—'}
                  </span>
                  <span>{task.total_tokens_used.toLocaleString()} tokens</span>
                  <span>{task.sub_tasks.length} sub-tasks</span>
                </div>
              </div>
              <div className="history-item-right">
                <span
                  className="status-badge-inline"
                  style={{
                    color: STATUS_COLORS[task.status] || '#94a3b8',
                    border: `1px solid ${STATUS_COLORS[task.status] || '#94a3b8'}40`,
                  }}
                >
                  {task.status}
                </span>
                <button
                  className="history-action-btn rerun"
                  onClick={(e) => handleRerun(e, task)}
                  title="Rerun with adjusted goal"
                >
                  <RerunIcon />
                </button>
                <button
                  className="history-action-btn delete"
                  onClick={(e) => handleDelete(e, task.id)}
                  title="Delete from history"
                >
                  <DeleteIcon />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default TaskHistory;
