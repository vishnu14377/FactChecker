import React, { useState, useRef, useEffect } from 'react';
import { 
  Upload, FileText, CheckCircle, AlertCircle, ExternalLink, 
  Search, BookOpen, Shield, Zap, Star, Award,
  Sparkles, BarChart3, Globe, Copy, Download,
  RefreshCw, X, ChevronDown, ChevronUp
} from 'lucide-react';
import './App.css';

// Uploaded files are read as plain text, so only plain-text formats are accepted.
const SUPPORTED_UPLOAD_EXTENSIONS = /\.(txt|md)$/i;

// Toast notification component
const Toast = ({ message, type, onClose }) => {
  useEffect(() => {
    const timer = setTimeout(onClose, 4000);
    return () => clearTimeout(timer);
  }, [onClose]);

  return (
    <div className={`toast toast-${type}`}>
      <div className="toast-content">
        {type === 'success' ? <CheckCircle className="w-5 h-5" /> : <AlertCircle className="w-5 h-5" />}
        <span>{message}</span>
      </div>
      <button onClick={onClose} className="toast-close">
        <X className="w-4 h-4" />
      </button>
    </div>
  );
};

// Loading component
const LoadingSpinner = ({ size = 'md' }) => {
  const sizeClasses = {
    sm: 'w-4 h-4',
    md: 'w-6 h-6',
    lg: 'w-8 h-8'
  };

  return (
    <div className={`loading-spinner ${sizeClasses[size]}`}>
      <div className="spinner-ring"></div>
    </div>
  );
};

// Confidence meter component
const ConfidenceMeter = ({ confidence, className = '' }) => {
  const getConfidenceColor = (conf) => {
    if (conf >= 0.8) return 'confidence-high';
    if (conf >= 0.6) return 'confidence-medium';
    return 'confidence-low';
  };

  const getConfidenceLabel = (conf) => {
    if (conf >= 0.9) return 'Highly Reliable';
    if (conf >= 0.8) return 'Very Reliable';
    if (conf >= 0.6) return 'Moderately Reliable';
    if (conf >= 0.4) return 'Low Reliability';
    return 'Unreliable';
  };

  return (
    <div className={`confidence-meter ${className}`}>
      <div className="confidence-track">
        <div 
          className={`confidence-fill ${getConfidenceColor(confidence)}`}
          style={{ width: `${confidence * 100}%` }}
        />
      </div>
      <div className="confidence-label">
        <span className="confidence-percentage">{Math.round(confidence * 100)}%</span>
        <span className="confidence-text">{getConfidenceLabel(confidence)}</span>
      </div>
    </div>
  );
};

// Status badge component
const StatusBadge = ({ status, confidence }) => {
  const getStatusConfig = (status) => {
    switch(status) {
      case 'verified':
        return { 
          icon: CheckCircle, 
          className: 'status-verified',
          label: 'Verified'
        };
      case 'inaccurate':
        return { 
          icon: AlertCircle, 
          className: 'status-inaccurate',
          label: 'Inaccurate'
        };
      case 'outdated':
        return { 
          icon: Clock, 
          className: 'status-outdated',
          label: 'Outdated'
        };
      default:
        return { 
          icon: AlertCircle, 
          className: 'status-unverifiable',
          label: 'Unverifiable'
        };
    }
  };

  const config = getStatusConfig(status);
  const Icon = config.icon;

  return (
    <div className={`status-badge ${config.className}`}>
      <Icon className="w-4 h-4" />
      <span>{config.label}</span>
      <span className="status-confidence">{Math.round(confidence * 100)}%</span>
    </div>
  );
};

// Evidence card component
const EvidenceCard = ({ evidence, type = 'supporting' }) => {
  const [isExpanded, setIsExpanded] = useState(false);

  return (
    <div className={`evidence-card ${type}`}>
      <div className="evidence-header">
        <div className="evidence-title">
          <h5>{evidence.title}</h5>
          <span className="evidence-source">{evidence.source}</span>
        </div>
        <div className="evidence-actions">
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="evidence-expand"
          >
            {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
          <a
            href={evidence.url}
            target="_blank"
            rel="noopener noreferrer"
            className="evidence-link"
          >
            <ExternalLink className="w-4 h-4" />
          </a>
        </div>
      </div>
      
      {isExpanded && (
        <div className="evidence-content">
          <p>{evidence.snippet}</p>
          {evidence.date && (
            <span className="evidence-date">{evidence.date}</span>
          )}
        </div>
      )}
    </div>
  );
};

function App() {
  const [inputText, setInputText] = useState('');
  const [title, setTitle] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [expandedFacts, setExpandedFacts] = useState(new Set());
  const [showFullText, setShowFullText] = useState(false);
  const fileInputRef = useRef(null);

  const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || 'http://localhost:8001';

  // Toast management
  const addToast = (message, type = 'info') => {
    const id = Date.now();
    setToasts(prev => [...prev, { id, message, type }]);
  };

  const removeToast = (id) => {
    setToasts(prev => prev.filter(toast => toast.id !== id));
  };

  const handleInputChange = (e) => {
    setInputText(e.target.value);
    setError(null);
  };

  const handleFileUpload = (e) => {
    const file = e.target.files[0];
    // Clear the picker so choosing the same file again (e.g. after a rejection) fires onChange.
    e.target.value = '';
    if (file) {
      if (!SUPPORTED_UPLOAD_EXTENSIONS.test(file.name)) {
        addToast('Only .txt and .md files are supported.', 'error');
        return;
      }

      if (file.size > 1024 * 1024) { // 1MB limit
        addToast('File size too large. Maximum 1MB allowed.', 'error');
        return;
      }

      const reader = new FileReader();
      reader.onload = (event) => {
        const content = event.target.result;
        if (content.length > 10000) {
          addToast('File content too long. Maximum 10,000 characters allowed.', 'error');
          return;
        }
        
        setInputText(content);
        setTitle(file.name.replace(/\.[^/.]+$/, ""));
        addToast('File uploaded successfully!', 'success');
      };

      reader.onerror = () => {
        addToast('Failed to read file. Please try again.', 'error');
      };

      reader.readAsText(file);
    }
  };

  const copyToClipboard = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      addToast('Copied to clipboard!', 'success');
    } catch (err) {
      addToast('Failed to copy to clipboard', 'error');
    }
  };

  const exportResults = () => {
    if (!results) return;

    const exportData = {
      title: results.title || 'Fact Check Results',
      timestamp: new Date().toISOString(),
      originalText: results.original_text,
      overallConfidence: results.overall_confidence,
      factsAnalyzed: results.facts_analyzed,
      sourcesChecked: results.sources_count,
      processingTime: results.processing_time,
      facts: results.facts.map(fact => ({
        sentence: fact.sentence,
        status: fact.status,
        confidence: fact.confidence,
        explanation: fact.explanation,
        evidenceCount: fact.evidence.length,
        contradictoryCount: fact.contradictory_evidence.length
      }))
    };

    const blob = new Blob([JSON.stringify(exportData, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `factcheck-${Date.now()}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);

    addToast('Results exported successfully!', 'success');
  };

  const toggleFactExpansion = (index) => {
    const newExpanded = new Set(expandedFacts);
    if (newExpanded.has(index)) {
      newExpanded.delete(index);
    } else {
      newExpanded.add(index);
    }
    setExpandedFacts(newExpanded);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    
    if (!inputText.trim()) {
      setError('Please enter some text to fact-check');
      return;
    }

    if (inputText.length < 10) {
      setError('Text must be at least 10 characters long');
      return;
    }

    if (inputText.length > 10000) {
      setError('Text is too long. Maximum 10,000 characters allowed.');
      return;
    }

    setIsLoading(true);
    setResults(null);
    setError(null);
    setExpandedFacts(new Set());

    try {
      const response = await fetch(`${BACKEND_URL}/api/fact-check`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          text: inputText,
          title: title
        }),
      });

      if (!response.ok) {
        if (response.status === 429) {
          throw new Error('Rate limit exceeded. Please wait a moment before trying again.');
        } else if (response.status === 422) {
          const errorData = await response.json();
          throw new Error(errorData.detail?.[0]?.msg || 'Invalid input data.');
        } else {
          throw new Error(`Server error: ${response.status}`);
        }
      }

      const data = await response.json();
      setResults(data);
      addToast('Fact-check completed successfully!', 'success');

      // Scroll to results
      setTimeout(() => {
        document.getElementById('results-section')?.scrollIntoView({ 
          behavior: 'smooth',
          block: 'start'
        });
      }, 100);

    } catch (err) {
      console.error('Fact-check failed:', err);
      setError(err.message);
      addToast(err.message, 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const resetForm = () => {
    setInputText('');
    setTitle('');
    setResults(null);
    setError(null);
    setExpandedFacts(new Set());
    addToast('Form reset successfully', 'success');
  };

  return (
    <div className="app">
      {/* Toast notifications */}
      <div className="toast-container">
        {toasts.map(toast => (
          <Toast
            key={toast.id}
            message={toast.message}
            type={toast.type}
            onClose={() => removeToast(toast.id)}
          />
        ))}
      </div>

      {/* Header */}
      <header className="header">
        <div className="container">
          <div className="header-content">
            <div className="brand">
              <div className="brand-icon">
                <Shield className="w-8 h-8" />
                <Sparkles className="brand-sparkle" />
              </div>
              <div className="brand-text">
                <h1>FactProof</h1>
                <p>AI-Powered Fact Verification</p>
              </div>
            </div>
            
            <div className="header-features">
              <div className="feature-badge">
                <Zap className="w-4 h-4" />
                <span>Per-Claim</span>
              </div>
              <div className="feature-badge">
                <Globe className="w-4 h-4" />
                <span>Multi-Source</span>
              </div>
              <div className="feature-badge">
                <Award className="w-4 h-4" />
                <span>AI-Powered</span>
              </div>
            </div>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="hero">
        <div className="container">
          <div className="hero-content">
            <div className="hero-text">
              <h2>
                Fact-Check Your Content
                <span className="gradient-text"> Claim by Claim</span>
              </h2>
              <p>
                Paste an article or script to get each factual claim back with a verdict,
                a confidence score, and links to the sources that were checked.
              </p>
              
              <div className="hero-stats">
                <div className="stat">
                  <Search className="w-6 h-6" />
                  <div>
                    <strong>Claims</strong>
                    <span>Checkable statements pulled from your text</span>
                  </div>
                </div>
                <div className="stat">
                  <Globe className="w-6 h-6" />
                  <div>
                    <strong>Evidence</strong>
                    <span>Supporting and contradicting web sources</span>
                  </div>
                </div>
                <div className="stat">
                  <BarChart3 className="w-6 h-6" />
                  <div>
                    <strong>Verdicts</strong>
                    <span>Status, confidence and explanation per claim</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Main Content */}
      <main className="main">
        <div className="container">
          <div className="main-grid">
            {/* Input Section */}
            <div className="input-section">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <FileText className="w-6 h-6" />
                    <h3>Content Input</h3>
                  </div>
                  <div className="card-actions">
                    <button
                      type="button"
                      onClick={resetForm}
                      className="btn btn-ghost"
                      disabled={isLoading}
                    >
                      <RefreshCw className="w-4 h-4" />
                      Reset
                    </button>
                  </div>
                </div>

                <form onSubmit={handleSubmit} className="input-form">
                  <div className="form-group">
                    <label htmlFor="title" className="form-label">
                      Title <span className="optional">(optional)</span>
                    </label>
                    <input
                      type="text"
                      id="title"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="Enter a title for your content..."
                      className="form-input"
                      maxLength={500}
                      disabled={isLoading}
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="text" className="form-label">
                      Content to Fact-Check
                    </label>
                    <div className="textarea-container">
                      <textarea
                        id="text"
                        value={inputText}
                        onChange={handleInputChange}
                        placeholder="Paste your article, script, or any text content here to fact-check it..."
                        className="form-textarea"
                        maxLength={10000}
                        disabled={isLoading}
                      />
                      <div className="textarea-overlay">
                        <span className="char-count">
                          {inputText.length}/10,000
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="form-actions">
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="btn btn-secondary"
                      disabled={isLoading}
                    >
                      <Upload className="w-4 h-4" />
                      Upload File
                    </button>

                    <button
                      type="submit"
                      disabled={isLoading || !inputText.trim()}
                      className="btn btn-primary"
                    >
                      {isLoading ? (
                        <>
                          <LoadingSpinner size="sm" />
                          Analyzing...
                        </>
                      ) : (
                        <>
                          <Shield className="w-4 h-4" />
                          Verify Facts
                        </>
                      )}
                    </button>
                  </div>

                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".txt,.md,text/plain,text/markdown"
                    onChange={handleFileUpload}
                    className="hidden"
                  />

                  {error && (
                    <div className="error-message">
                      <AlertCircle className="w-5 h-5" />
                      <span>{error}</span>
                    </div>
                  )}
                </form>
              </div>

              {/* How it Works */}
              <div className="card info-card">
                <div className="card-header">
                  <div className="card-title">
                    <BookOpen className="w-6 h-6" />
                    <h3>How FactProof Works</h3>
                  </div>
                </div>
                
                <div className="process-steps">
                  <div className="process-step">
                    <div className="step-number">1</div>
                    <div className="step-content">
                      <h4>Claim Extraction</h4>
                      <p>Pick out sentences with dates, figures, attributions and other checkable details</p>
                    </div>
                  </div>
                  
                  <div className="process-step">
                    <div className="step-number">2</div>
                    <div className="step-content">
                      <h4>Evidence Search</h4>
                      <p>Search SerpAPI and Brave for supporting and contradicting results</p>
                    </div>
                  </div>
                  
                  <div className="process-step">
                    <div className="step-number">3</div>
                    <div className="step-content">
                      <h4>Confidence Scoring</h4>
                      <p>Gemini, or a rule-based fallback, gives a verdict, a confidence value and a short explanation</p>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Results Section */}
            <div className="results-section" id="results-section">
              {results && (
                <>
                  {/* Summary Card */}
                  <div className="card results-summary">
                    <div className="card-header">
                      <div className="card-title">
                        <Star className="w-6 h-6" />
                        <h3>Verification Results</h3>
                      </div>
                      <div className="card-actions">
                        <button
                          onClick={exportResults}
                          className="btn btn-ghost"
                        >
                          <Download className="w-4 h-4" />
                          Export
                        </button>
                      </div>
                    </div>

                    <div className="summary-content">
                      {results.title && (
                        <div className="result-title">
                          <h4>{results.title}</h4>
                        </div>
                      )}

                      <div className="summary-metrics">
                        <div className="metric-card primary">
                          <ConfidenceMeter confidence={results.overall_confidence} />
                        </div>
                        
                        <div className="metrics-grid">
                          <div className="metric">
                            <div className="metric-value">{results.facts_analyzed}</div>
                            <div className="metric-label">Claims Analyzed</div>
                          </div>
                          <div className="metric">
                            <div className="metric-value">{results.sources_count}</div>
                            <div className="metric-label">Sources Checked</div>
                          </div>
                          <div className="metric">
                            <div className="metric-value">{results.processing_time.toFixed(1)}s</div>
                            <div className="metric-label">Processing Time</div>
                          </div>
                        </div>
                      </div>

                      <div className="summary-footer">
                        <div className="summary-timestamp">
                          Analyzed on {new Date(results.timestamp).toLocaleString()}
                        </div>
                        <button
                          onClick={() => copyToClipboard(JSON.stringify(results, null, 2))}
                          className="btn btn-ghost btn-sm"
                        >
                          <Copy className="w-3 h-3" />
                          Copy Results
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Individual Fact Analysis */}
                  <div className="facts-list">
                    {results.facts.map((fact, index) => (
                      <div key={index} className="card fact-card">
                        <div className="fact-header">
                          <div className="fact-content">
                            <div className="fact-sentence">
                              {fact.sentence}
                            </div>
                            <div className="fact-meta">
                              <StatusBadge status={fact.status} confidence={fact.confidence} />
                              <span className="fact-sources">
                                {fact.sources_count} sources
                              </span>
                            </div>
                          </div>
                          <button
                            onClick={() => toggleFactExpansion(index)}
                            className="fact-toggle"
                          >
                            {expandedFacts.has(index) ? 
                              <ChevronUp className="w-5 h-5" /> : 
                              <ChevronDown className="w-5 h-5" />
                            }
                          </button>
                        </div>

                        {fact.explanation && (
                          <div className="fact-explanation">
                            <p>{fact.explanation}</p>
                          </div>
                        )}

                        {expandedFacts.has(index) && (
                          <div className="fact-details">
                            {/* Supporting Evidence */}
                            {fact.evidence && fact.evidence.length > 0 && (
                              <div className="evidence-section">
                                <h5 className="evidence-title supporting">
                                  <CheckCircle className="w-4 h-4" />
                                  Supporting Evidence ({fact.evidence.length})
                                </h5>
                                <div className="evidence-list">
                                  {fact.evidence.map((evidence, idx) =>   (
                                    <EvidenceCard
                                      key={`evidence-${idx}`}
                                      evidence={evidence}
                                      type="supporting"
                                    />
                                  ))}
                                </div>
                              </div>
                            )}

                            {/* Contradictory Evidence */}
                            {fact.contradictory_evidence && fact.contradictory_evidence.length > 0 && (
                              <div className="evidence-section">
                                <h5 className="evidence-title contradictory">
                                  <AlertCircle className="w-4 h-4" />
                                  Contradictory Evidence ({fact.contradictory_evidence.length})
                                </h5>
                                <div className="evidence-list">
                                  {fact.contradictory_evidence.map((evidence, idx) => (
                                    <EvidenceCard
                                      key={`contra-${idx}`}
                                      evidence={evidence}
                                      type="contradictory"
                                    />
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </>
              )}

              {!results && !isLoading && (
                <div className="card empty-state">
                  <div className="empty-content">
                    <div className="empty-icon">
                      <Shield className="w-16 h-16" />
                      <Sparkles className="empty-sparkle" />
                    </div>
                    <h3>Ready for Fact Verification</h3>
                    <p>
                      Enter your content to get started with AI-powered fact-checking. 
                      We'll analyze your text and provide detailed verification results.
                    </p>
                    <div className="empty-features">
                      <div className="empty-feature">
                        <Search className="w-5 h-5" />
                        <span>Multi-source verification</span>
                      </div>
                      <div className="empty-feature">
                        <BarChart3 className="w-5 h-5" />
                        <span>Confidence scoring</span>
                      </div>
                      <div className="empty-feature">
                        <ExternalLink className="w-5 h-5" />
                        <span>Source citations</span>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {isLoading && (
                <div className="card loading-state">
                  <div className="loading-content">
                    <LoadingSpinner size="lg" />
                    <h3>Analyzing Your Content</h3>
                    <p>Our AI is extracting claims and verifying facts across multiple sources...</p>
                    <div className="loading-steps">
                      <div className="loading-step active">
                        <div className="step-dot"></div>
                        <span>Extracting factual claims</span>
                      </div>
                      <div className="loading-step active">
                        <div className="step-dot"></div>
                        <span>Searching evidence sources</span>
                      </div>
                      <div className="loading-step">
                        <div className="step-dot"></div>
                        <span>Analyzing with AI</span>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="footer">
        <div className="container">
          <div className="footer-content">
            <div className="footer-brand">
              <div className="brand-icon">
                <Shield className="w-6 h-6" />
              </div>
              <div>
                <h4>FactProof</h4>
                <p>Claim-by-claim fact checking with linked sources</p>
              </div>
            </div>
            
            <div className="footer-disclaimer">
              <p>
                FactProof combines web search results with an AI model to suggest verdicts.
                Always cross-reference important information with authoritative sources.
              </p>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}

export default App;