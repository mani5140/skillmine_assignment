import React, { useState, useEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import './TaskRunner.css';

const API_BASE = '/api';

const AGENT_ICONS = {
  orchestrator: '🎯',
  gatherer: '🔍',
  analyser: '🧠',
  writer: '✍️',
};

const STATUS_ICONS = {
  pending: '⏳',
  running: '⚡',
  completed: '✅',
  failed: '❌',
  skipped: '⏭️',
};

function TaskRunner({ taskId, goal, onComplete, onBack }) {
  const [traceEvents, setTraceEvents] = useState([]);
  const [subTasks, setSubTasks] = useState([]);
  const [status, setStatus] = useState('running');
  const [finalResult, setFinalResult] = useState('');
  const [totalTokens, setTotalTokens] = useState(0);
  const traceEndRef = useRef(null);
  const eventSourceRef = useRef(null);

  useEffect(() => {
    startStreaming();
    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
      }
    };
  }, [taskId]);

  useEffect(() => {
    if (traceEndRef.current) {
      traceEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [traceEvents]);

  const startStreaming = () => {
    const es = new EventSource(`${API_BASE}/tasks/${taskId}/stream`);
    eventSourceRef.current = es;

    es.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);

        if (data.type === 'trace') {
          setTraceEvents((prev) => [...prev, data.event]);
          // Track tokens
          if (data.event.token_usage) {
            setTotalTokens((prev) => prev + data.event.token_usage);
          }
        } else if (data.type === 'complete') {
          const task = data.task;
          setStatus(task.status);
          setSubTasks(task.sub_tasks);
          setFinalResult(task.final_result);
          setTotalTokens(task.total_tokens_used);
          es.close();
          if (onComplete) onComplete();
        }
      } catch (err) {
        console.error('Failed to parse SSE event:', err);
      }
    };

    es.onerror = () => {
      es.close();
      // Try to fetch final state
      fetchTaskState();
    };
  };

  const fetchTaskState = async () => {
    try {
      const res = await fetch(`${API_BASE}/tasks/${taskId}`);
      if (res.ok) {
        const task = await res.json();
        setStatus(task.status);
        setSubTasks(task.sub_tasks);
        setTraceEvents(task.trace);
        setFinalResult(task.final_result);
        setTotalTokens(task.total_tokens_used);
        if (onComplete) onComplete();
      }
    } catch (err) {
      console.error('Failed to fetch task state:', err);
    }
  };

  const handleCancel = async () => {
    try {
      await fetch(`${API_BASE}/tasks/${taskId}/cancel`, { method: 'POST' });
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
      }
      fetchTaskState();
    } catch (err) {
      console.error('Failed to cancel:', err);
    }
  };

  const isRunning = status === 'running' || status === 'pending';
  const completedSubTasks = subTasks.filter((st) => st.status === 'completed').length;
  const progressPercent = subTasks.length > 0
    ? (completedSubTasks / subTasks.length) * 100
    : (isRunning ? 10 : 0);

  return (
    <div className="task-runner">
      {/* Header */}
      <div className="runner-header">
        <div className="runner-header-left">
          <h2>
            <span className={`status-badge ${status}`}>
              {isRunning && <span className="status-spinner"></span>}
              {status}
            </span>
          </h2>
          <p className="runner-goal">{goal}</p>
        </div>
        <div className="runner-actions">
          <button className="action-btn" onClick={onBack}>← Back</button>
          {isRunning && (
            <button className="action-btn cancel" onClick={handleCancel}>
              Cancel
            </button>
          )}
        </div>
      </div>

      {/* Progress bar */}
      <div className="progress-bar">
        <div
          className="progress-fill"
          style={{ width: `${progressPercent}%` }}
        />
      </div>

      {/* Sub-tasks */}
      {subTasks.length > 0 && (
        <div className="subtasks-panel">
          <h3>Sub-Tasks ({completedSubTasks}/{subTasks.length})</h3>
          <div className="subtask-list">
            {subTasks.map((st) => (
              <div key={st.id} className="subtask-item">
                <span className="subtask-icon">{STATUS_ICONS[st.status]}</span>
                <div className="subtask-info">
                  <div className="subtask-description">{st.description}</div>
                  {st.error && (
                    <div className="subtask-meta" style={{ color: '#f87171' }}>
                      Error: {st.error}
                    </div>
                  )}
                  {st.retries > 0 && (
                    <div className="subtask-meta">Retries: {st.retries}</div>
                  )}
                </div>
                <span className="subtask-agent">
                  {AGENT_ICONS[st.assigned_agent]} {st.assigned_agent}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Coordination Trace */}
      <div className="trace-panel">
        <div className="trace-header">
          <h3>Coordination Trace</h3>
          <span className="trace-token-count">
            Tokens used: {totalTokens.toLocaleString()}
          </span>
        </div>
        <div className="trace-timeline">
          {traceEvents.map((event, i) => (
            <div key={i} className="trace-event">
              <div className={`trace-dot ${event.agent}`}></div>
              <div className="trace-content">
                <div className="trace-message">
                  <strong>{AGENT_ICONS[event.agent]} {event.agent}</strong>{' '}
                  <em>[{event.event_type}]</em> {event.message}
                </div>
                <div className="trace-metadata">
                  <span>{new Date(event.timestamp).toLocaleTimeString()}</span>
                  {event.token_usage > 0 && <span>{event.token_usage} tokens</span>}
                </div>
                {event.context_snapshot && (
                  <div className="trace-context-snapshot">
                    {JSON.stringify(event.context_snapshot)}
                  </div>
                )}
              </div>
            </div>
          ))}
          {isRunning && traceEvents.length === 0 && (
            <div className="trace-event">
              <div className="trace-dot orchestrator"></div>
              <div className="trace-content">
                <div className="trace-message">Initializing agents...</div>
              </div>
            </div>
          )}
          <div ref={traceEndRef}></div>
        </div>
      </div>

      {/* Final Result */}
      {finalResult && (
        <div className="result-panel">
          <h3>Final Result</h3>
          <div className="result-content">
            <ReactMarkdown>{finalResult}</ReactMarkdown>
          </div>
        </div>
      )}
    </div>
  );
}

export default TaskRunner;
