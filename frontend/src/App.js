import React, { useState, useRef } from 'react';
import { Upload, FileText, CheckCircle, AlertCircle, Clock, ExternalLink, Search, BookOpen, TrendingUp, Shield } from 'lucide-react';
import './App.css';

function App() {
  const [inputText, setInputText] = useState('');
  const [title, setTitle] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState(null);
  const fileInputRef = useRef(null);

  const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || 'http://localhost:8001';

  const handleTextChange = (e) => {
    setInputText(e.target.value);
    setError(null);
  };

  const handleTitleChange = (e) => {
    setTitle(e.target.value);
  };

  const handleFileUpload = (e) => {
    const file = e.target.files[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (event) => {
        setInputText(event.target.result);
        setTitle(file.name.replace(/\.[^/.]+$/, "")); // Remove file extension
        setError(null);
      };
      reader.readAsText(file);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    
    if (!inputText.trim()) {
      setError('Please enter some text to fact-check');
      return;
    }

    if (inputText.length > 5000) {
      setError('Text is too long. Maximum 5000 characters allowed.');
      return;
    }

    setIsLoading(true);
    setResults(null);
    setError(null);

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
        throw new Error(`Server error: ${response.status}`);
      }

      const data = await response.json();
      setResults(data);
    } catch (err) {
      console.error('Fact-check failed:', err);
      setError(`Failed to fact-check: ${err.message}`);
    } finally {
      setIsLoading(false);
    }
  };

  const getStatusIcon = (status) => {
    switch(status) {
      case 'verified':
        return <CheckCircle className="w-5 h-5 text-green-500" />;
      case 'inaccurate':
        return <AlertCircle className="w-5 h-5 text-red-500" />;
      case 'outdated':
        return <Clock className="w-5 h-5 text-yellow-500" />;
      default:
        return <AlertCircle className="w-5 h-5 text-gray-500" />;
    }
  };

  const getStatusBadge = (status) => {
    const baseClasses = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium gap-1";
    switch(status) {
      case 'verified':
        return `${baseClasses} bg-green-100 text-green-800`;
      case 'inaccurate':
        return `${baseClasses} bg-red-100 text-red-800`;
      case 'outdated':
        return `${baseClasses} bg-yellow-100 text-yellow-800`;
      default:
        return `${baseClasses} bg-gray-100 text-gray-800`;
    }
  };

  const getConfidenceColor = (confidence) => {
    if (confidence >= 0.8) return 'text-green-600';
    if (confidence >= 0.6) return 'text-yellow-600';
    return 'text-red-600';
  };

  const getOverallStatus = (confidence) => {
    if (confidence >= 0.8) return { text: 'Highly Reliable', color: 'text-green-600', bg: 'bg-green-50 border-green-200' };
    if (confidence >= 0.6) return { text: 'Moderately Reliable', color: 'text-yellow-600', bg: 'bg-yellow-50 border-yellow-200' };
    if (confidence >= 0.4) return { text: 'Low Reliability', color: 'text-orange-600', bg: 'bg-orange-50 border-orange-200' };
    return { text: 'Unreliable', color: 'text-red-600', bg: 'bg-red-50 border-red-200' };
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-indigo-50">
      {/* Header */}
      <header className="border-b border-slate-200 bg-white/80 backdrop-blur-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <div className="flex items-center justify-center w-10 h-10 bg-gradient-to-br from-blue-600 to-indigo-600 rounded-lg">
                <Shield className="w-6 h-6 text-white" />
              </div>
              <div>
                <h1 className="text-2xl font-bold text-slate-900">FactProof</h1>
                <p className="text-sm text-slate-600">Real-Time Fact Checker for Content Creators</p>
              </div>
            </div>
            <div className="flex items-center space-x-6 text-sm text-slate-600">
              <div className="flex items-center space-x-2">
                <Search className="w-4 h-4" />
                <span>Multi-Source</span>
              </div>
              <div className="flex items-center space-x-2">
                <BookOpen className="w-4 h-4" />
                <span>AI-Powered</span>
              </div>
              <div className="flex items-center space-x-2">
                <TrendingUp className="w-4 h-4" />
                <span>Real-Time</span>
              </div>
            </div>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Input Section */}
          <div className="space-y-6">
            <div className="bg-white rounded-2xl shadow-lg border border-slate-200 p-6">
              <div className="flex items-center space-x-3 mb-6">
                <FileText className="w-6 h-6 text-blue-600" />
                <h2 className="text-xl font-semibold text-slate-900">Input Content</h2>
              </div>

              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label htmlFor="title" className="block text-sm font-medium text-slate-700 mb-2">
                    Title (optional)
                  </label>
                  <input
                    type="text"
                    id="title"
                    value={title}
                    onChange={handleTitleChange}
                    placeholder="Enter a title for your content..."
                    className="w-full px-4 py-3 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent transition-all duration-200"
                    maxLength={200}
                  />
                </div>

                <div>
                  <label htmlFor="text" className="block text-sm font-medium text-slate-700 mb-2">
                    Content to Fact-Check
                  </label>
                  <textarea
                    id="text"
                    value={inputText}
                    onChange={handleTextChange}
                    placeholder="Paste your script, article, or any text content here for fact-checking..."
                    className="w-full h-64 px-4 py-3 border border-slate-300 rounded-lg resize-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition-all duration-200"
                    maxLength={5000}
                  />
                  <div className="flex justify-between items-center mt-2">
                    <span className="text-sm text-slate-500">
                      {inputText.length}/5000 characters
                    </span>
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="inline-flex items-center space-x-2 text-sm text-blue-600 hover:text-blue-700 transition-colors"
                    >
                      <Upload className="w-4 h-4" />
                      <span>Upload Text File</span>
                    </button>
                  </div>
                </div>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".txt,.md"
                  onChange={handleFileUpload}
                  className="hidden"
                />

                {error && (
                  <div className="flex items-center space-x-2 p-4 bg-red-50 border border-red-200 rounded-lg">
                    <AlertCircle className="w-5 h-5 text-red-500 flex-shrink-0" />
                    <span className="text-red-700">{error}</span>
                  </div>
                )}

                <button
                  type="submit"
                  disabled={isLoading || !inputText.trim()}
                  className="w-full bg-gradient-to-r from-blue-600 to-indigo-600 text-white py-3 px-6 rounded-lg font-medium hover:from-blue-700 hover:to-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed transition-all duration-200 flex items-center justify-center space-x-2"
                >
                  {isLoading ? (
                    <>
                      <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-white"></div>
                      <span>Analyzing...</span>
                    </>
                  ) : (
                    <>
                      <Shield className="w-5 h-5" />
                      <span>Check Facts</span>
                    </>
                  )}
                </button>
              </form>
            </div>

            {/* How it Works */}
            <div className="bg-white rounded-2xl shadow-lg border border-slate-200 p-6">
              <h3 className="text-lg font-semibold text-slate-900 mb-4">How FactProof Works</h3>
              <div className="space-y-3">
                <div className="flex items-start space-x-3">
                  <div className="flex-shrink-0 w-6 h-6 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center text-sm font-medium">1</div>
                  <p className="text-sm text-slate-600">Extract factual claims from your content using AI</p>
                </div>
                <div className="flex items-start space-x-3">
                  <div className="flex-shrink-0 w-6 h-6 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center text-sm font-medium">2</div>
                  <p className="text-sm text-slate-600">Search multiple sources for evidence and contradictions</p>
                </div>
                <div className="flex items-start space-x-3">
                  <div className="flex-shrink-0 w-6 h-6 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center text-sm font-medium">3</div>
                  <p className="text-sm text-slate-600">AI analysis provides confidence scores and explanations</p>
                </div>
              </div>
            </div>
          </div>

          {/* Results Section */}
          <div className="space-y-6">
            {results && (
              <>
                {/* Overall Summary */}
                <div className="bg-white rounded-2xl shadow-lg border border-slate-200 p-6">
                  <div className="flex items-center justify-between mb-6">
                    <h2 className="text-xl font-semibold text-slate-900">Fact-Check Results</h2>
                    <div className="text-sm text-slate-500">
                      {new Date(results.timestamp).toLocaleString()}
                    </div>
                  </div>

                  {results.title && (
                    <div className="mb-4">
                      <h3 className="text-lg font-medium text-slate-800">{results.title}</h3>
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-4 mb-6">
                    <div className={`p-4 rounded-lg border-2 ${getOverallStatus(results.overall_confidence).bg}`}>
                      <div className="text-center">
                        <div className={`text-2xl font-bold ${getOverallStatus(results.overall_confidence).color}`}>
                          {Math.round(results.overall_confidence * 100)}%
                        </div>
                        <div className={`text-sm font-medium ${getOverallStatus(results.overall_confidence).color}`}>
                          {getOverallStatus(results.overall_confidence).text}
                        </div>
                      </div>
                    </div>
                    <div className="p-4 rounded-lg bg-slate-50 border-2 border-slate-200">
                      <div className="text-center">
                        <div className="text-2xl font-bold text-slate-700">{results.facts.length}</div>
                        <div className="text-sm font-medium text-slate-600">Claims Analyzed</div>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-sm text-slate-500">
                    <span>{results.sources_count} sources checked</span>
                    <span>Processed in {results.processing_time.toFixed(2)}s</span>
                  </div>
                </div>

                {/* Individual Facts */}
                <div className="space-y-4">
                  {results.facts.map((fact, index) => (
                    <div key={index} className="bg-white rounded-xl shadow border border-slate-200 p-6">
                      <div className="flex items-start justify-between mb-4">
                        <div className="flex-1">
                          <p className="text-slate-800 font-medium mb-2">{fact.sentence}</p>
                          <div className="flex items-center space-x-3">
                            <span className={getStatusBadge(fact.status)}>
                              {getStatusIcon(fact.status)}
                              {fact.status.charAt(0).toUpperCase() + fact.status.slice(1)}
                            </span>
                            <span className={`text-sm font-medium ${getConfidenceColor(fact.confidence)}`}>
                              {Math.round(fact.confidence * 100)}% confident
                            </span>
                          </div>
                        </div>
                      </div>

                      {fact.explanation && (
                        <div className="mb-4 p-3 bg-slate-50 rounded-lg">
                          <p className="text-sm text-slate-700">{fact.explanation}</p>
                        </div>
                      )}

                      {/* Supporting Evidence */}
                      {fact.evidence && fact.evidence.length > 0 && (
                        <div className="mb-4">
                          <h4 className="text-sm font-medium text-slate-700 mb-2">Supporting Evidence:</h4>
                          <div className="space-y-2">
                            {fact.evidence.map((evidence, idx) => (
                              <div key={idx} className="p-3 bg-green-50 border border-green-200 rounded-lg">
                                <div className="flex items-start justify-between">
                                  <div className="flex-1">
                                    <h5 className="text-sm font-medium text-green-800 mb-1">{evidence.title}</h5>
                                    <p className="text-sm text-green-700">{evidence.snippet}</p>
                                  </div>
                                  <a
                                    href={evidence.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="ml-2 text-green-600 hover:text-green-700"
                                  >
                                    <ExternalLink className="w-4 h-4" />
                                  </a>
                                </div>
                                <div className="text-xs text-green-600 mt-1">Source: {evidence.source}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Contradictory Evidence */}
                      {fact.contradictory_evidence && fact.contradictory_evidence.length > 0 && (
                        <div>
                          <h4 className="text-sm font-medium text-slate-700 mb-2">Contradictory Evidence:</h4>
                          <div className="space-y-2">
                            {fact.contradictory_evidence.map((evidence, idx) => (
                              <div key={idx} className="p-3 bg-red-50 border border-red-200 rounded-lg">
                                <div className="flex items-start justify-between">
                                  <div className="flex-1">
                                    <h5 className="text-sm font-medium text-red-800 mb-1">{evidence.title}</h5>
                                    <p className="text-sm text-red-700">{evidence.snippet}</p>
                                  </div>
                                  <a
                                    href={evidence.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="ml-2 text-red-600 hover:text-red-700"
                                  >
                                    <ExternalLink className="w-4 h-4" />
                                  </a>
                                </div>
                                <div className="text-xs text-red-600 mt-1">Source: {evidence.source}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}

            {!results && !isLoading && (
              <div className="bg-white rounded-2xl shadow-lg border border-slate-200 p-8 text-center">
                <Shield className="w-16 h-16 text-slate-400 mx-auto mb-4" />
                <h3 className="text-lg font-medium text-slate-900 mb-2">Ready to Fact-Check</h3>
                <p className="text-slate-600">
                  Enter your content on the left to get started with AI-powered fact verification.
                </p>
              </div>
            )}
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-200 bg-white/80 backdrop-blur-sm mt-16">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
          <div className="text-center">
            <p className="text-slate-600">
              FactProof uses advanced AI and multiple search sources to verify content accuracy.
            </p>
            <p className="text-sm text-slate-500 mt-2">
              Always verify important information from multiple authoritative sources.
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}

export default App;