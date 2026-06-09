import React, { useState, useEffect, useRef } from 'react';
import { 
  Mic, MicOff, Upload, Settings, RefreshCw, FileText, 
  HelpCircle, Monitor, Play, Square, ExternalLink, Sliders,
  CreditCard, Check, ShieldCheck, Sparkles, User as UserIcon, LogOut
} from 'lucide-react';

import GoogleAuthModal from './components/universal/GoogleAuthModal';
import BillingModal from './components/universal/BillingModal';
import AIChatbot from './components/universal/AIChatbot';
import GoogleSheetsSync from './components/universal/GoogleSheetsSync';
import SocialShare from './components/universal/SocialShare';

// Safe Tauri imports fallback for browser previews
let invoke = async (cmd: string, args?: any): Promise<any> => {
  console.log("[Tauri Mock Invoke]", cmd, args);
  if (cmd === "is_audio_active") return false;
  if (cmd === "capture_screen") return "mock_base64_png_data";
  return null;
};
let appWindow: any = null;
let listen: any = async () => () => {};
let openBrowser = async (url: string) => {
  console.log("[Mock Open Browser]", url);
  window.open(url, '_blank');
};

try {
  // @ts-ignore
  if (window.__TAURI_METADATA__) {
    // @ts-ignore
    const tauriApi = await import('@tauri-apps/api');
    invoke = tauriApi.invoke;
    appWindow = tauriApi.window.appWindow;
    // @ts-ignore
    const eventApi = await import('@tauri-apps/api/event');
    listen = eventApi.listen;
    // @ts-ignore
    const shellApi = await import('@tauri-apps/api/shell');
    openBrowser = shellApi.open;
  }
} catch (e) {
  console.log("Not running inside Tauri container, utilizing mock integrations.");
}

export default function App() {
  const [windowLabel, setWindowLabel] = useState<string>('main');
  const [activeView, setActiveView] = useState<'dashboard' | 'billing'>('dashboard');

  // Universal Authentication & Billing States
  const [currentUser, setCurrentUser] = useState<{ email: string; name: string; photo?: string } | null>(() => {
    const saved = localStorage.getItem("google_user");
    return saved ? JSON.parse(saved) : null;
  });
  const [isBillingOpen, setIsBillingOpen] = useState(false);
  const [paymentCompleted, setPaymentCompleted] = useState(() => {
    const savedUser = localStorage.getItem("google_user");
    if (savedUser) {
      const user = JSON.parse(savedUser);
      if (user.email.trim().toLowerCase() === 'pranu21m@gmail.com') return true;
    }
    return localStorage.getItem("payment_completed") === "true";
  });

  // Keep userPlan and local state synced
  useEffect(() => {
    if (currentUser) {
      setUserPlan(prev => ({
        ...prev,
        email: currentUser.email,
        is_active_subscriber: paymentCompleted,
      }));
    }
  }, [currentUser, paymentCompleted]);
  
  // Session details
  const [sessionActive, setSessionActive] = useState<boolean>(false);
  const [audioActive, setAudioActive] = useState<boolean>(false);
  const [sessionId, setSessionId] = useState<string>('session_interview_01');
  const [selectedModel, setSelectedModel] = useState<string>('gpt-4o');
  
  // Statuses
  const [healthStatus, setHealthStatus] = useState<string>('Checking backend...');
  const [resumeUploaded, setResumeUploaded] = useState<boolean>(false);
  const [resumeName, setResumeName] = useState<string>('');
  
  // Payments / Subscriptions State
  const [userPlan, setUserPlan] = useState<{
    user_id: string;
    email: string;
    credits: number;
    is_active_subscriber: boolean;
    plan_id: string | null;
  }>({
    user_id: 'usr_test_default',
    email: 'candidate@example.com',
    credits: 0,
    is_active_subscriber: false,
    plan_id: null
  });
  const [paymentPending, setPaymentPending] = useState<boolean>(false);

  // Data streams
  const [transcriptLogs, setTranscriptLogs] = useState<{text: string; speaker: string}[]>([]);
  const [ocrText, setOcrText] = useState<string>('');
  const [copilotAnswer, setCopilotAnswer] = useState<string>('');
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  
  // WS reference
  const wsRef = useRef<WebSocket | null>(null);
  const logsEndRef = useRef<HTMLDivElement>(null);

  // 1. Detect which window we are rendering
  useEffect(() => {
    if (appWindow) {
      setWindowLabel(appWindow.label);
    } else {
      const params = new URLSearchParams(window.location.search);
      const label = params.get('window') || 'main';
      setWindowLabel(label);
    }
  }, []);

  // 2. Poll Health & Billing Status
  const fetchBillingStatus = async () => {
    try {
      const res = await fetch(`http://localhost:8000/api/payments/user-plan/${userPlan.user_id}`);
      const data = await res.json();
      setUserPlan(data);
    } catch (e) {
      console.error("Failed to load user plan status:", e);
    }
  };

  useEffect(() => {
    if (windowLabel === 'main') {
      const checkHealth = async () => {
        try {
          const res = await fetch('http://localhost:8000/api/health');
          const data = await res.json();
          if (data.status === 'healthy') {
            setHealthStatus('Connected (Backend Online)');
          } else {
            setHealthStatus('Backend Error: ' + JSON.stringify(data.qdrant_status));
          }
        } catch (e) {
          setHealthStatus('Backend Offline (Run docker-compose & FastAPI backend)');
        }
      };
      
      checkHealth();
      fetchBillingStatus();
      
      const interval = setInterval(() => {
        checkHealth();
        fetchBillingStatus();
      }, 5000);
      
      return () => clearInterval(interval);
    }
  }, [windowLabel]);

  // 3. Connect WebSocket for state streaming
  useEffect(() => {
    if (!sessionActive) {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      return;
    }

    const wsUrl = `ws://localhost:8000/ws/session/${sessionId}`;
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        switch (data.type) {
          case 'transcript_update':
            setTranscriptLogs(prev => [...prev, { text: data.text, speaker: data.speaker }]);
            break;
          case 'ocr_update':
            setOcrText(data.text);
            break;
          case 'llm_start':
            setCopilotAnswer('');
            setIsGenerating(true);
            break;
          case 'llm_chunk':
            setCopilotAnswer(prev => prev + data.chunk);
            break;
          case 'llm_end':
            setCopilotAnswer(data.full_response);
            setIsGenerating(false);
            break;
          case 'llm_error':
            setCopilotAnswer(prev => prev + `\n[Error: ${data.message}]`);
            setIsGenerating(false);
            break;
        }
      } catch (e) {
        console.error("Error processing WebSocket message:", e);
      }
    };

    return () => {
      if (wsRef.current) wsRef.current.close();
    };
  }, [sessionActive, sessionId]);

  // 4. Auto scroll transcript logs
  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [transcriptLogs]);

  // 5. Listen to global shortcuts via Tauri events
  useEffect(() => {
    let unlistenShortcut: any = null;
    const registerShortcutListener = async () => {
      unlistenShortcut = await listen('trigger-shortcut-ocr', () => {
        handleOcrCapture();
      });
    };
    registerShortcutListener();
    return () => {
      if (unlistenShortcut) unlistenShortcut();
    };
  }, [sessionActive]);

  // Actions
  const handleResumeUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    const file = e.target.files[0];
    const formData = new FormData();
    formData.append('file', file);

    try {
      setResumeName(file.name);
      setHealthStatus('Uploading resume...');
      const response = await fetch('http://localhost:8000/api/ingest-resume', {
        method: 'POST',
        body: formData,
      });
      const data = await response.json();
      if (data.status === 'success') {
        setResumeUploaded(true);
        setHealthStatus('Resume Ingested Successfully');
      } else {
        alert("Upload failed: " + data.detail);
      }
    } catch (err) {
      console.error(err);
      alert("Error uploading resume. Check backend connection.");
    }
  };

  const toggleSession = () => {
    if (sessionActive) {
      stopAudio();
      setSessionActive(false);
      setTranscriptLogs([]);
      setCopilotAnswer('');
    } else {
      setSessionActive(true);
    }
  };

  const startAudio = async () => {
    try {
      await invoke('start_audio_capture', { sessionId });
      setAudioActive(true);
    } catch (e) {
      console.error(e);
      alert("Failed to start native audio capture.");
    }
  };

  const stopAudio = async () => {
    try {
      await invoke('stop_audio_capture');
      setAudioActive(false);
    } catch (e) {
      console.error(e);
    }
  };

  const handleOcrCapture = async () => {
    try {
      setOcrText("Capturing screen screenshot...");
      const base64Img = await invoke('capture_screen');
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({
          type: 'ocr',
          base64: base64Img
        }));
        setOcrText("Screenshot sent to backend for OCR extraction...");
      }
    } catch (e) {
      console.error(e);
      setOcrText("Failed screen capture. Only available inside compiled Tauri.");
    }
  };

  const triggerManualLlm = () => {
    const customPrompt = prompt("Enter a manual query/question for the copilot:");
    if (customPrompt && wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({
        type: 'trigger_llm',
        text: customPrompt
      }));
    }
  };

  const toggleOverlayWindow = async () => {
    try {
      // @ts-ignore
      const { WebviewWindow } = await import('@tauri-apps/api/window');
      const overlay = WebviewWindow.getByLabel('overlay');
      if (overlay) {
        const isVisible = await overlay.isVisible();
        if (isVisible) {
          await overlay.hide();
        } else {
          await overlay.show();
        }
      }
    } catch (e) {
      alert("Tauri window controls only available in compiled desktop app.");
    }
  };

  // Payment Triggers
  const handleBuyCredits = async (amount: number) => {
    setPaymentPending(true);
    try {
      const res = await fetch('http://localhost:8000/api/payments/create-order', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userPlan.user_id, amount })
      });
      const data = await res.json();
      if (data.payment_link) {
        openBrowser(data.payment_link);
      }
    } catch (e) {
      alert("Failed to initiate payment: " + e);
    } finally {
      setPaymentPending(false);
    }
  };

  const handleSubscribePlan = async (planId: string) => {
    setPaymentPending(true);
    try {
      const res = await fetch('http://localhost:8000/api/payments/create-subscription', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userPlan.user_id, plan_id: planId })
      });
      const data = await res.json();
      if (data.payment_link) {
        openBrowser(data.payment_link);
      }
    } catch (e) {
      alert("Failed to initiate UPI mandate subscription: " + e);
    } finally {
      setPaymentPending(false);
    }
  };

  // Rendering Layouts
  if (windowLabel === 'overlay') {
    return (
      <div className="overlay-container">
        <div className="overlay-card">
          <div className="overlay-header">
            <span>Parakeet Stealth Copilot</span>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              {isGenerating && <span className="speech-pulse"></span>}
              <div className="overlay-drag"></div>
            </div>
          </div>
          <div className="overlay-content">
            {copilotAnswer ? (
              <div style={{ whiteSpace: 'pre-wrap' }}>{copilotAnswer}</div>
            ) : (
              <span style={{ color: 'var(--color-text-muted)', fontSize: '0.8rem' }}>
                Awaiting interviewer speech or screen OCR trigger...
              </span>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="app-container">
      {/* Sidebar */}
      <div className="sidebar">
        <div className="logo-container">
          <img src="https://www.gsgroups.net/gslogo.png" alt="GS" className="logo-img" style={{ width: '24px', height: '24px', objectFit: 'contain' }} />
          <div className="logo-text" style={{ fontWeight: 700, letterSpacing: '0.05em' }}>GSQODER Parakeet</div>
        </div>

        <div className="nav-menu">
          <div 
            className={`nav-item ${activeView === 'dashboard' ? 'active' : ''}`}
            onClick={() => setActiveView('dashboard')}
          >
            <Sliders size={18} />
            <span>Dashboard</span>
          </div>
          
          <div 
            className={`nav-item ${activeView === 'billing' ? 'active' : ''}`}
            onClick={() => setActiveView('billing')}
          >
            <CreditCard size={18} />
            <span>Billing & UPI Autopay</span>
          </div>
          
          <div className="nav-item" onClick={toggleOverlayWindow}>
            <ExternalLink size={18} />
            <span>Stealth Overlay</span>
          </div>
        </div>

        <div style={{ borderTop: '1px solid var(--border-glass)', paddingTop: '16px' }}>
          <span style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', display: 'block', marginBottom: '8px' }}>
            BACKEND STATUS
          </span>
          <div style={{ fontSize: '0.8rem', color: healthStatus.includes('Connected') ? 'var(--accent-green)' : 'var(--accent-red)', fontWeight: 500 }}>
            {healthStatus}
          </div>
        </div>

        {currentUser && (
          <div style={{ borderTop: '1px solid var(--border-glass)', paddingTop: '16px', marginTop: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <img src={currentUser.photo || "https://www.gsgroups.net/gslogo.png"} alt="User" style={{ width: '20px', height: '20px', borderRadius: '50%', objectFit: 'contain' }} />
              <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'white', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{currentUser.name}</span>
            </div>
            <button
              onClick={() => {
                localStorage.removeItem("google_user");
                localStorage.removeItem("payment_completed");
                window.location.reload();
              }}
              style={{ background: 'none', border: 'none', padding: 0, color: '#ff5f56', fontSize: '0.75rem', textAlign: 'left', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '4px' }}
            >
              <LogOut size={12} /> Sign Out
            </button>
          </div>
        )}
      </div>

      {/* Main Panel View Routing */}
      {activeView === 'dashboard' ? (
        <div className="main-content">
          <div className="dashboard-header">
            <div className="header-title">
              <h1>Copilot Controls</h1>
              <p>Setup context and monitor real-time suggestions</p>
            </div>
            
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <SocialShare 
                shareUrl={window.location.href} 
                title="GSQODER Parakeet Copilot Session" 
              />
              <GoogleSheetsSync 
                sheetTitle={`GSQODER_Parakeet_Session`} 
                getData={() => [
                  { metric: "transcriptLogsCount", value: transcriptLogs.length },
                  { metric: "copilotAnswerLength", value: copilotAnswer.length }
                ]} 
              />
              <button 
                onClick={toggleSession} 
                className={`btn-primary`} 
                style={{ 
                  background: sessionActive ? 'var(--accent-red)' : 'linear-gradient(135deg, var(--primary), var(--primary-hover))',
                  boxShadow: sessionActive ? '0 4px 14px rgba(239, 68, 68, 0.4)' : '0 4px 14px var(--primary-glow)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px'
                }}
              >
                {sessionActive ? (
                  <>
                    <Square size={16} />
                    <span>End Session</span>
                  </>
                ) : (
                  <>
                    <Play size={16} />
                    <span>Start Session</span>
                  </>
                )}
              </button>
            </div>
          </div>

          <div className="status-grid">
            <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <h3 style={{ fontSize: '1rem', fontWeight: 600 }}>1. Resume Sync (RAG)</h3>
              <label className="dropzone">
                <Upload className="dropzone-icon" size={24} style={{ margin: '0 auto 8px' }} />
                <div style={{ fontSize: '0.85rem', fontWeight: 500 }}>
                  {resumeUploaded ? resumeName : "Click to upload Resume PDF"}
                </div>
                <input type="file" accept=".pdf" onChange={handleResumeUpload} style={{ display: 'none' }} />
              </label>
            </div>

            <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <h3 style={{ fontSize: '1rem', fontWeight: 600 }}>2. LLM Model Router</h3>
              <div>
                <select 
                  value={selectedModel} 
                  onChange={(e) => setSelectedModel(e.target.value)}
                  style={{
                    width: '100%', 
                    background: 'rgba(0, 0, 0, 0.2)', 
                    border: '1px solid var(--border-glass)',
                    padding: '10px',
                    borderRadius: '8px',
                    color: 'white',
                    outline: 'none'
                  }}
                >
                  <option value="gpt-4o">GPT-4o (Default)</option>
                  <option value="claude-3-5-sonnet-20241022">Claude 3.5 Sonnet</option>
                  <option value="llama3-groq-70b">Groq Llama 3 (Fast)</option>
                </select>
              </div>
              
              <button className="btn-secondary" onClick={toggleOverlayWindow}>
                Toggle Stealth Overlay
              </button>
            </div>

            <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: '14px', justifyContent: 'space-between' }}>
              <div>
                <h3 style={{ fontSize: '1rem', fontWeight: 600 }}>3. Audio Tap Engine</h3>
                <p style={{ fontSize: '0.8rem', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                  System loopback tap status: <strong>{audioActive ? "Active" : "Disabled"}</strong>.
                </p>
              </div>

              <div style={{ display: 'flex', gap: '10px', marginTop: '10px' }}>
                <button 
                  onClick={startAudio} 
                  disabled={!sessionActive || audioActive} 
                  className="btn-primary" 
                  style={{ flexGrow: 1, padding: '10px', fontSize: '0.85rem', background: audioActive ? 'var(--accent-green)' : 'var(--primary)' }}
                >
                  <Mic size={14} />
                  <span>Tap Audio</span>
                </button>
                <button onClick={stopAudio} disabled={!audioActive} className="btn-secondary" style={{ padding: '10px' }}>
                  <MicOff size={14} />
                </button>
              </div>
            </div>
          </div>

          <div className="console-layout">
            <div className="console-pane">
              <div className="pane-header">
                <span>Speech-To-Text Transcripts</span>
                {audioActive && <div className="speech-pulse"></div>}
              </div>
              <div className="pane-body">
                {transcriptLogs.length > 0 ? (
                  transcriptLogs.map((log, idx) => (
                    <div key={idx} style={{ marginBottom: '8px' }}>
                      <strong style={{ color: 'var(--accent-cyan)' }}>Interviewer:</strong> {log.text}
                    </div>
                  ))
                ) : (
                  <div style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>
                    Awaiting system audio stream. Speak to view transcript.
                  </div>
                )}
                <div ref={logsEndRef}></div>
              </div>
            </div>

            <div className="console-pane">
              <div className="pane-header">
                <span>Stealth Copilot Suggestions</span>
                <div style={{ display: 'flex', gap: '8px' }}>
                  <button onClick={handleOcrCapture} disabled={!sessionActive} style={{ background: 'transparent', border: 'none', color: 'var(--accent-cyan)', cursor: 'pointer', fontSize: '0.75rem', fontWeight: 600 }}>
                    OCR Screen
                  </button>
                  <button onClick={triggerManualLlm} disabled={!sessionActive} style={{ background: 'transparent', border: 'none', color: 'var(--primary)', cursor: 'pointer', fontSize: '0.75rem', fontWeight: 600 }}>
                    Manual Query
                  </button>
                </div>
              </div>
              <div className="pane-body" style={{ borderColor: isGenerating ? 'var(--border-glass-active)' : 'var(--border-glass)' }}>
                {copilotAnswer ? (
                  <div style={{ whiteSpace: 'pre-wrap' }}>{copilotAnswer}</div>
                ) : (
                  <div style={{ color: 'var(--color-text-muted)', fontSize: '0.85rem' }}>
                    AI suggestions will stream here.
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      ) : (
        /* Billing & UPI Autopay Mandates View */
        <div className="main-content">
          <div className="dashboard-header">
            <div className="header-title">
              <h1>Billing & UPI Subscriptions</h1>
              <p>Manage subscription plans and authorization mandates via Cashfree Payments</p>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 2fr', gap: '24px' }}>
            {/* Left Column: Account Profile details */}
            <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
                <div style={{ width: '48px', height: '48px', background: 'rgba(255,255,255,0.05)', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  <UserIcon size={24} style={{ color: 'var(--primary)' }} />
                </div>
                <div>
                  <h3 style={{ fontSize: '1rem', fontWeight: 600 }}>{userPlan.email.split('@')[0]}</h3>
                  <span style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)' }}>Default Test Profile</span>
                </div>
              </div>

              <div style={{ borderTop: '1px solid var(--border-glass)', paddingTop: '16px' }}>
                <span style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', display: 'block', marginBottom: '4px' }}>
                  SUBSCRIPTION PLAN
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '6px' }}>
                  <ShieldCheck size={18} style={{ color: userPlan.is_active_subscriber ? 'var(--accent-green)' : 'var(--color-text-muted)' }} />
                  <span style={{ fontWeight: 600, fontSize: '0.95rem' }}>
                    {userPlan.is_active_subscriber ? "Monthly Pro (Autopay Active)" : "Free Trial"}
                  </span>
                </div>
              </div>

              <div>
                <span style={{ fontSize: '0.75rem', color: 'var(--color-text-muted)', display: 'block', marginBottom: '4px' }}>
                  COPILOT CREDITS BALANCE
                </span>
                <div style={{ fontSize: '1.75rem', fontWeight: 700, color: 'white', marginTop: '4px' }}>
                  {userPlan.is_active_subscriber ? "∞ Unlimited" : `${userPlan.credits.toFixed(1)} Minutes`}
                </div>
              </div>
              
              <button 
                className="btn-secondary" 
                onClick={fetchBillingStatus}
                style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px' }}
              >
                <RefreshCw size={14} />
                <span>Sync Balance</span>
              </button>
            </div>

            {/* Right Column: Pricing Options */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
              
              {/* Subscription Option Card */}
              <div className="glass-card" style={{ borderColor: 'var(--border-glass-active)', background: 'linear-gradient(135deg, rgba(99, 102, 241, 0.08), rgba(25, 28, 41, 0.45))', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <Sparkles size={16} style={{ color: 'var(--accent-cyan)' }} />
                    <span style={{ fontSize: '0.8rem', color: 'var(--accent-cyan)', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                      Recommended Plan
                    </span>
                  </div>
                  <h2 style={{ fontSize: '1.4rem', fontWeight: 700, color: 'white', marginTop: '4px' }}>Monthly Autopay Pro</h2>
                  <p style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)', maxWidth: '400px', lineHeight: '1.4' }}>
                    Unlocks unlimited copilot transcribes and AI answers. Sets up a recurring UPI autopay mandate. Cancel anytime.
                  </p>
                  <div style={{ fontSize: '1.5rem', fontWeight: 700, color: 'white', marginTop: '10px' }}>
                    ₹2,999<span style={{ fontSize: '0.85rem', color: 'var(--color-text-muted)' }}> / month</span>
                  </div>
                </div>
                
                <button 
                  disabled={paymentPending || userPlan.is_active_subscriber}
                  onClick={() => setIsBillingOpen(true)}
                  className="btn-primary"
                  style={{ padding: '14px 28px' }}
                >
                  {userPlan.is_active_subscriber ? (
                    <>
                      <Check size={16} />
                      <span>Subscribed</span>
                    </>
                  ) : (
                    <span>Subscribe Mandate</span>
                  )}
                </button>
              </div>

              {/* One-Time Top Up Options */}
              <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <h3 style={{ fontSize: '1rem', fontWeight: 600 }}>One-Time Credit Top-Ups</h3>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
                  
                  <div style={{ border: '1px solid var(--border-glass)', padding: '16px', borderRadius: '12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div>
                      <h4 style={{ fontSize: '1.1rem', fontWeight: 700 }}>₹299</h4>
                      <p style={{ fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>+300 Session Minutes</p>
                    </div>
                    <button 
                      disabled={paymentPending || userPlan.is_active_subscriber}
                      onClick={() => setIsBillingOpen(true)}
                      className="btn-secondary"
                      style={{ padding: '8px 16px', fontSize: '0.85rem' }}
                    >
                      Top Up
                    </button>
                  </div>

                  <div style={{ border: '1px solid var(--border-glass)', padding: '16px', borderRadius: '12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div>
                      <h4 style={{ fontSize: '1.1rem', fontWeight: 700 }}>₹499</h4>
                      <p style={{ fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>+600 Session Minutes</p>
                    </div>
                    <button 
                      disabled={paymentPending || userPlan.is_active_subscriber}
                      onClick={() => setIsBillingOpen(true)}
                      className="btn-secondary"
                      style={{ padding: '8px 16px', fontSize: '0.85rem' }}
                    >
                      Top Up
                    </button>
                  </div>

                </div>
              </div>

            </div>
          </div>
        </div>
      )}

      {/* Universal Integrations */}
      <GoogleAuthModal />

      <BillingModal 
        isOpen={isBillingOpen} 
        onClose={() => setIsBillingOpen(false)} 
        userEmail={currentUser?.email || "candidate@example.com"} 
      />

      <AIChatbot 
        projectName="GSQODER Parakeet Copilot" 
        contextPrompt="This project is GSQODER Parakeet Copilot, an interviewer helper assisting with audio capturing, transcription, OCR, and AI-suggested answers." 
      />

    </div>
  );
}
