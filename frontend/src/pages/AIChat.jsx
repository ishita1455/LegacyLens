import { useState, useEffect, useRef } from 'react';
import { FiSend, FiCpu, FiUser, FiZap, FiAlertCircle } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import './AIChat.css';

const AIChat = () => {
  const { selectedRepositoryId } = useRepository();
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content:
        'Hello — I am LegacyLens AI. Ask me about functions, dependencies, architecture, or business logic. Every answer stays grounded in the selected repository.',
    },
  ]);
  const [input, setInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState(null);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const handleSend = async () => {
    if (!input.trim()) return;
    if (isStreaming) return;

    const userMessage = { role: 'user', content: input.trim() };
    const newMessages = [...messages, userMessage];
    setMessages(newMessages);
    setInput('');
    setError(null);
    setIsStreaming(true);

    // Add a placeholder for the assistant's response
    const assistantMessageIndex = newMessages.length;
    setMessages([...newMessages, { role: 'assistant', content: '' }]);

    try {
      const response = await fetch(`${apiClient.defaults.baseURL}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          messages: newMessages.map((m) => ({ role: m.role, content: m.content })),
          repository_id: selectedRepositoryId || null,
          use_rag: !!selectedRepositoryId,
          stream: true,
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Failed to get response from AI');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let assistantContent = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value);
        const lines = chunk.split('\n');

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.substring(6);

            if (data === '[DONE]') {
              setIsStreaming(false);
              break;
            }

            if (data.startsWith('[ERROR:')) {
              throw new Error(data.substring(8, data.length - 1));
            }

            assistantContent += data;

            // Update the assistant message in real-time
            setMessages((prev) => {
              const updated = [...prev];
              updated[assistantMessageIndex] = {
                role: 'assistant',
                content: assistantContent,
              };
              return updated;
            });
          }
        }
      }
    } catch (err) {
      console.error('Chat error:', err);
      setError(err.message || 'Failed to communicate with AI');

      // Remove the empty assistant message on error
      setMessages((prev) => prev.slice(0, -1));
    } finally {
      setIsStreaming(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const suggestedQuestions = selectedRepositoryId
    ? [
        'What are the most complex functions in this codebase?',
        'Explain the architecture and main components',
        'What business logic can you identify?',
        'Show me the key dependencies',
      ]
    : [];

  const lastMessage = messages[messages.length - 1];
  const showTyping =
    isStreaming && lastMessage?.role === 'assistant' && !lastMessage.content;

  return (
    <div className="ai-chat-page">
      <header className="chat-page-head">
        <div className="chat-title-group">
          <span className="chat-title-icon" aria-hidden="true">
            <FiCpu size={19} />
          </span>
          <div>
            <span className="panel-kicker">Grounded assistant</span>
            <h1 className="chat-title">AI chat</h1>
          </div>
        </div>

        <span className={`badge ${selectedRepositoryId ? 'badge-success' : 'badge-warning'}`}>
          <span className="status-dot" aria-hidden="true" />
          {selectedRepositoryId ? 'Repository grounded' : 'Select a repository'}
        </span>
      </header>

      <div className="chat-messages glass" role="log" aria-live="polite" aria-busy={isStreaming} aria-label="Chat messages">
        {messages.map((msg, idx) => {
          if (msg.role === 'assistant' && !msg.content) return null;

          return (
            <div key={idx} className={`message ${msg.role}`}>
              <div className="message-icon" aria-hidden="true">
                {msg.role === 'assistant' ? <FiCpu size={16} /> : <FiUser size={16} />}
              </div>
              <div className="message-content">
                <span className="message-role">{msg.role === 'assistant' ? 'LegacyLens' : 'You'}</span>
                <div className="message-text">{msg.content}</div>
              </div>
            </div>
          );
        })}

        {showTyping && (
          <div className="typing-indicator" aria-label="Assistant is responding">
            <div className="message-icon" aria-hidden="true">
              <FiCpu size={16} />
            </div>
            <div className="typing-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {error && (
        <div className="alert alert-error chat-error" role="alert">
          <FiAlertCircle size={18} />
          <span>
            <strong>Error:</strong> {error}
          </span>
        </div>
      )}

      {suggestedQuestions.length > 0 && (
        <div className="suggested-questions">
          <span className="suggestions-label">
            <FiZap size={12} />
            Suggested
          </span>
          {suggestedQuestions.map((question, idx) => (
            <button
              key={idx}
              type="button"
              className="suggestion-chip"
              onClick={() => setInput(question)}
              disabled={isStreaming}
            >
              {question}
            </button>
          ))}
        </div>
      )}

      <div className="chat-input-container glass">
        <label htmlFor="chat-input" className="sr-only">
          Ask LegacyLens about the selected repository
        </label>
        <input
          id="chat-input"
          type="text"
          className="chat-input"
          placeholder={
            selectedRepositoryId
              ? 'Ask about functions, dependencies, or business logic…'
              : 'Select a repository first…'
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isStreaming || !selectedRepositoryId}
        />
        <button
          type="button"
          className="btn btn-primary send-button"
          onClick={handleSend}
          disabled={isStreaming || !input.trim() || !selectedRepositoryId}
        >
          <FiSend size={16} />
          <span>{isStreaming ? 'Sending' : 'Ask'}</span>
        </button>
      </div>
    </div>
  );
};

export default AIChat;
