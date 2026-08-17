import React, { useState, useEffect } from 'react';
import TaskInput from './components/TaskInput';
import TaskRunner from './components/TaskRunner';
import TaskHistory from './components/TaskHistory';
import { ResearchIcon } from './components/Icons';
import './App.css';

const API_BASE = '/api';

function App() {
  const [currentTask, setCurrentTask] = useState(null);
  const [history, setHistory] = useState([]);
  const [view, setView] = useState('new'); // 'new' | 'running' | 'history'

  useEffect(() => {
    fetchHistory();
  }, []);

  const fetchHistory = async () => {
    try {
      const res = await fetch(`${API_BASE}/tasks`);
      if (res.ok) {
        const data = await res.json();
        setHistory(data);
      }
    } catch (err) {
      console.error('Failed to fetch history:', err);
    }
  };

  const handleSubmit = async (goal, humanInTheLoop = false) => {
    try {
      const res = await fetch(`${API_BASE}/tasks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ goal, human_in_the_loop: humanInTheLoop }),
      });

      if (!res.ok) {
        throw new Error('Failed to create task');
      }

      const data = await res.json();
      setCurrentTask({ id: data.id, goal, humanInTheLoop });
      setView('running');
    } catch (err) {
      alert('Error creating task: ' + err.message);
    }
  };

  const handleRerun = async (taskId, originalGoal) => {
    const newGoal = prompt('Adjust the goal (or leave unchanged):', originalGoal);
    if (newGoal === null) return; // cancelled

    try {
      const res = await fetch(`${API_BASE}/tasks/${taskId}/rerun`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ goal: newGoal || originalGoal, human_in_the_loop: false }),
      });

      if (!res.ok) throw new Error('Failed to rerun');

      const data = await res.json();
      setCurrentTask({ id: data.id, goal: data.goal, humanInTheLoop: data.human_in_the_loop });
      setView('running');
    } catch (err) {
      alert('Error rerunning task: ' + err.message);
    }
  };

  const handleTaskComplete = () => {
    fetchHistory();
  };

  const handleViewTask = (task) => {
    setCurrentTask({ id: task.id, goal: task.goal, humanInTheLoop: false });
    setView('running');
  };

  const handleNewTask = () => {
    setCurrentTask(null);
    setView('new');
  };

  return (
    <div className="app">
      <header className="app-header">
        <div className="header-left">
          <h1 className="app-title">
            <span className="title-icon"><ResearchIcon size={28} /></span>
            Multi-Agent Research Assistant
          </h1>
          <p className="app-subtitle">Orchestrated AI agents working together reliably</p>
        </div>
        <nav className="header-nav">
          <button
            className={`nav-btn ${view === 'new' ? 'active' : ''}`}
            onClick={handleNewTask}
          >
            New Task
          </button>
          <button
            className={`nav-btn ${view === 'history' ? 'active' : ''}`}
            onClick={() => { setView('history'); fetchHistory(); }}
          >
            History ({history.length})
          </button>
        </nav>
      </header>

      <main className="app-main">
        {view === 'new' && <TaskInput onSubmit={handleSubmit} />}
        {view === 'running' && currentTask && (
          <TaskRunner
            taskId={currentTask.id}
            goal={currentTask.goal}
            humanInTheLoop={currentTask.humanInTheLoop}
            onComplete={handleTaskComplete}
            onBack={handleNewTask}
            onRerun={handleRerun}
          />
        )}
        {view === 'history' && (
          <TaskHistory
            tasks={history}
            onViewTask={handleViewTask}
            onRefresh={fetchHistory}
            onDeleteTask={async (taskId) => {
              await fetch(`${API_BASE}/tasks/${taskId}`, { method: 'DELETE' });
              fetchHistory();
            }}
            onRerunTask={(task) => handleRerun(task.id, task.goal)}
          />
        )}
      </main>
    </div>
  );
}

export default App;
