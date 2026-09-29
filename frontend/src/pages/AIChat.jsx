import { useState, useEffect, useRef } from 'react';
import { FiSend, FiCode, FiGitBranch } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import './AIChat.css';

const AIChat = () => {
  const { selectedRepositoryId } = useRepository();
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content: 'Hello! I am LegacyLens AI. Select a repository above and ask me anything about your codebase.',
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
          messages: newMessages.map(m => ({ role: m.role, content: m.content })),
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
            setMessages(prev => {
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
      setMessages(prev => prev.slice(0, -1));
    } finally {
      setIsStreaming(false);
    }
  };

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const suggestedQuestions = selectedRepositoryId ? [
    'What are the most complex functions in this codebase?',
    'Explain the architecture and main components',
    'What business logic can you identify?',
    'Show me the key dependencies',
  ] : [
    'Select a repository to start asking questions',
  ];

  return (
    <div className="ai-chat-page">
      <div className="chat-messages">
        {messages.map((msg, idx) => (
          <div key={idx} className={`message ${msg.role}`}>
            <div className="message-icon">
              {msg.role === 'assistant' ? '🤖' : '👤'}
            </div>
            <div className="message-content">
              <div className="message-text">{msg.content}</div>
            </div>
          </div>
        ))}
        {isStreaming && (
          <div className="typing-indicator">
            <div className="message-icon">🤖</div>
            <div className="typing-dots">
              <span>.</span><span>.</span><span>.</span>
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {error && (
        <div className="error-banner">
          <strong>Error:</strong> {error}
        </div>
      )}

      <div className="suggested-questions">
        {suggestedQuestions.map((question, idx) => (
          <button 
            key={idx} 
            className="suggestion-chip" 
            onClick={() => setInput(question)}
            disabled={isStreaming || !selectedRepositoryId}
          >
            {question}
          </button>
        ))}
      </div>

      <div className="chat-input-container">
        <input
          type="text"
          className="chat-input"
          placeholder={
            selectedRepositoryId 
              ? "Ask LegacyLens about functions, dependencies, or business logic..." 
              : "Select a repository first..."
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyPress={handleKeyPress}
          disabled={isStreaming || !selectedRepositoryId}
        />
        <button 
          className="send-button" 
          onClick={handleSend}
          disabled={isStreaming || !input.trim() || !selectedRepositoryId}
        >
          <FiSend size={20} />
          {isStreaming ? 'Sending...' : 'Ask'}
        </button>
      </div>
    </div>
  );
};

export default AIChat;
