import React, { useState } from 'react';
import { OrchestratorIcon, GathererIcon, AnalyserIcon, WriterIcon, ResearchIcon } from './Icons';
import './TaskInput.css';

const EXAMPLES = [
  "Give me a briefing on the current state of quantum computing and its most promising applications",
  "Research the pros and cons of remote work vs hybrid work models for software teams",
  "Summarize recent advances in renewable energy storage technology",
  "What are the key trends in AI regulation across the US, EU, and China?",
];

function TaskInput({ onSubmit }) {
  const [goal, setGoal] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [humanInTheLoop, setHumanInTheLoop] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!goal.trim() || isSubmitting) return;

    setIsSubmitting(true);
    await onSubmit(goal.trim(), humanInTheLoop);
    setIsSubmitting(false);
  };

  return (
    <div className="task-input-container">
      <div className="input-hero">
        <h2>What would you like to research?</h2>
        <p>
          Enter a research goal and our multi-agent system will gather information,
          analyse it, and produce a clear briefing — with full transparency into
          how the agents coordinate.
        </p>
      </div>

      <form className="input-form" onSubmit={handleSubmit}>
        <textarea
          className="goal-input"
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
          placeholder="Describe your research goal..."
          rows={3}
          disabled={isSubmitting}
        />
        <div className="form-row">
          <button
            className="submit-btn"
            type="submit"
            disabled={!goal.trim() || isSubmitting}
          >
            {isSubmitting ? 'Starting...' : 'Start Research'}
          </button>
          <label className="hitl-toggle">
            <input
              type="checkbox"
              checked={humanInTheLoop}
              onChange={(e) => setHumanInTheLoop(e.target.checked)}
            />
            <span className="toggle-label">Approve each step (human-in-the-loop)</span>
          </label>
        </div>
      </form>

      <div className="examples-section">
        <p className="examples-label">Try an example:</p>
        <div className="examples-grid">
          {EXAMPLES.map((ex, i) => (
            <button
              key={i}
              className="example-btn"
              onClick={() => setGoal(ex)}
            >
              {ex}
            </button>
          ))}
        </div>
      </div>

      <div className="architecture-info">
        <h3>How it works</h3>
        <div className="agent-cards">
          <div className="agent-card orchestrator">
            <div className="agent-icon"><OrchestratorIcon size={24} /></div>
            <h4>Orchestrator</h4>
            <p>Decomposes your goal, delegates sub-tasks, manages context, enforces reliability limits</p>
          </div>
          <div className="agent-card gatherer">
            <div className="agent-icon"><GathererIcon size={24} /></div>
            <h4>Gatherer</h4>
            <p>Collects relevant facts, data, and information on the topic</p>
          </div>
          <div className="agent-card analyser">
            <div className="agent-icon"><AnalyserIcon size={24} /></div>
            <h4>Analyser</h4>
            <p>Evaluates findings, identifies patterns, draws conclusions</p>
          </div>
          <div className="agent-card writer">
            <div className="agent-icon"><WriterIcon size={24} /></div>
            <h4>Writer</h4>
            <p>Produces a clear, well-structured final briefing</p>
          </div>
        </div>
      </div>
    </div>
  );
}

export default TaskInput;
