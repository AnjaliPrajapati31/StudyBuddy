import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BookOpen, LayoutDashboard, Library, MessageCircle, Sparkles, Mic, Plus, Search, UploadCloud, FileText, Headphones, Image, Presentation, X, Send, Volume2, Square, Check, CheckCircle2, Trash2, RotateCcw, LogOut, ChevronRight, ChevronDown, GraduationCap, Clock3, Layers, Lightbulb, Download, LoaderCircle, AudioLines } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import { api, post, download, type User, type Doc, type Source, type Message, type Session, type Quiz, type Result, type Health } from './api'
import './styles.css'

type Page = 'Overview' | 'My library' | 'Study chat' | 'Practice quizzes'
const navigation = [{ name: 'Overview', icon: LayoutDashboard }, { name: 'My library', icon: Library }, { name: 'Study chat', icon: MessageCircle }, { name: 'Practice quizzes', icon: GraduationCap }] as const
const sample = `StudyBuddy sample notes: How memory works\n\nWorking memory temporarily holds information while we use it. Long-term memory stores information over longer periods. Retrieval practice means recalling information without looking at the source. In these notes, retrieval practice and spaced repetition are presented as study strategies. Spaced repetition distributes revision across multiple sessions rather than concentrating it in a single session.\n\nAn LSTM (long short-term memory) is a recurrent neural network architecture. Its cell state carries information across time steps. The forget gate controls how much of the previous cell state is retained. A sigmoid activation produces values between zero and one: zero discards information and one retains it. The input gate controls which new information is added to the cell state. The output gate controls which information is exposed in the hidden state. These gates allow the network to regulate information flow.\n\nRevision prompts: Explain the purpose of the forget gate. Compare working memory and long-term memory. Define retrieval practice. Describe spaced repetition.`

function Logo({ className = "" }: { className?: string }) {
  return <img className={`panda-logo ${className}`} src="/studybuddy-logo.png" alt=""/>
}

function FileIcon({ kind }: { kind: string }) {
  const Icon = ['png', 'jpg', 'jpeg', 'webp'].includes(kind) ? Image : ['mp3', 'wav', 'm4a', 'webm', 'mp4', 'ogg'].includes(kind) ? Headphones : kind === 'pptx' ? Presentation : FileText
  return <span className={`file-icon ${kind === 'pptx' ? 'peach' : Icon === Headphones ? 'purple' : Icon === Image ? 'blue' : ''}`}><Icon size={21}/></span>
}

function App() {
  const [page, setPage] = useState<Page>('Overview')
  const [user, setUser] = useState<User | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [documents, setDocuments] = useState<Doc[]>([])
  const [sessions, setSessions] = useState<Session[]>([])
  const [quizzes, setQuizzes] = useState<Quiz[]>([])
  const [auth, setAuth] = useState(false)
  const [register, setRegister] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('All files')
  const [selected, setSelected] = useState<string[]>([])
  const [messages, setMessages] = useState<Message[]>([])
  const [session, setSession] = useState<string | null>(null)
  const [question, setQuestion] = useState('')
  const [mode, setMode] = useState('simple')
  const [recording, setRecording] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [source, setSource] = useState<Source | null>(null)
  const [quiz, setQuiz] = useState<Quiz | null>(null)
  const [answers, setAnswers] = useState<number[]>([])
  const [quizCount, setQuizCount] = useState(5)
  const [deleting, setDeleting] = useState<Doc | null>(null)
  const [deletingSession, setDeletingSession] = useState<Session | null>(null)
  const currentSession = useRef<string | null>(null)
  const sessionRequests = useRef(0)
  const input = useRef<HTMLInputElement>(null)
  const recorder = useRef<MediaRecorder | null>(null)
  const audioStream = useRef<MediaStream | null>(null)
  const recordTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const bottom = useRef<HTMLDivElement>(null)
  const ready = documents.filter(d => d.status === 'ready')
  const completed = quizzes.filter(q => q.result)
  const avg = completed.length ? Math.round(completed.reduce((sum, q) => sum + q.result!.score / q.result!.total, 0) / completed.length * 100) : null

  function changeSession(id: string | null) { currentSession.current = id; setSession(id) }
  async function refresh() {
    const revision = sessionRequests.current
    const requestedToken = sessionStorage.getItem('studybuddy-token')
    const [docs, chats, tests] = await Promise.all([api<Doc[]>('/documents'), api<Session[]>('/sessions'), api<Quiz[]>('/quizzes')])
    if (requestedToken !== sessionStorage.getItem('studybuddy-token') || revision !== sessionRequests.current) return
    setDocuments(docs); setSessions(chats); setQuizzes(tests)
    if (currentSession.current && !chats.some(c => c.id === currentSession.current)) {
      sessionRequests.current++; changeSession(null); setMessages([]); setDeletingSession(null)
      window.speechSynthesis?.cancel(); setSpeaking(false)
      setNotice('This study session has expired or was deleted. You can start a new one.')
    }
    setSelected(old => old.filter(id => docs.some(d => d.id === id && d.status === 'ready')))
  }
  function logout() {
    sessionRequests.current++; setDeletingSession(null)
    sessionStorage.removeItem('studybuddy-token'); setUser(null); setDocuments([]); setSessions([]); setQuizzes([]); setMessages([]); setSelected([]); setQuiz(null); changeSession(null)
    window.speechSynthesis?.cancel(); setSpeaking(false)
  }
  useEffect(() => {
    api<Health>('/health').then(setHealth).catch(() => setNotice('Backend is offline. Start the FastAPI server to connect your workspace.'))
    if (sessionStorage.getItem('studybuddy-token')) api<User>('/auth/me').then(setUser).catch(logout)
    const expired = () => { logout(); setAuth(true); setError('Your session has expired. Please sign in again.') }
    window.addEventListener('studybuddy-expired', expired)
    return () => { window.removeEventListener('studybuddy-expired', expired); audioStream.current?.getTracks().forEach(t => t.stop()); if (recordTimer.current) clearTimeout(recordTimer.current); window.speechSynthesis?.cancel() }
  }, [])
  useEffect(() => {
    if (!user) return
    refresh().catch(e => setError(e.message))
    const timer = setInterval(() => refresh().catch(e => setError(e.message)), 60000)
    return () => clearInterval(timer)
  }, [user])
  useEffect(() => {
    if (!user || !documents.some(d => ['queued', 'processing'].includes(d.status))) return
    const timer = setInterval(() => refresh().catch(e => setError(e.message)), 2500)
    return () => clearInterval(timer)
  }, [documents, user])
  useEffect(() => {
    if (messages.length || busy) bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    else if (bottom.current?.parentElement) bottom.current.parentElement.scrollTop = 0
  }, [messages, busy])
  useEffect(() => { if (notice) { const timer = setTimeout(() => setNotice(''), 8000); return () => clearTimeout(timer) } }, [notice])
  useEffect(() => {
    if (!auth && !source && !deleting && !deletingSession) return
    const previous = document.activeElement as HTMLElement | null
    const modal = document.querySelector<HTMLElement>('[role="dialog"]')
    const focusable = () => Array.from(modal?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select, textarea, a[href]') || [])
    focusable()[0]?.focus()
    const handle = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) { setAuth(false); setSource(null); setDeleting(null); setDeletingSession(null) }
      if (event.key === 'Tab') {
        const nodes = focusable(); const first = nodes[0]; const last = nodes[nodes.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
      }
    }
    document.addEventListener('keydown', handle)
    return () => { document.removeEventListener('keydown', handle); previous?.focus() }
  }, [auth, source, deleting, deletingSession, busy])
  function requireUser() { if (!user) { setAuth(true); return false } return true }
  function toggle(id: string) { setSelected(old => old.includes(id) ? old.filter(x => x !== id) : [...old, id]) }
  async function upload(files: FileList | File[]) {
    if (!requireUser()) return
    setUploading(true); setError('')
    try {
      for (const file of Array.from(files)) {
        const form = new FormData(); form.append('file', file)
        await api('/documents/upload', { method: 'POST', body: form })
      }
      setNotice('Materials uploaded. You can study them as soon as processing finishes.'); await refresh()
    } catch (e) { setError((e as Error).message); await refresh().catch(() => {}) }
    finally { setUploading(false); if (input.current) input.current.value = '' }
  }
  async function authenticate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('')
    const form = new FormData(event.currentTarget)
    try {
      const result = await post<{ token: string; user: User }>(`/auth/${register ? 'register' : 'login'}`, { name: form.get('name') || 'Student', email: form.get('email'), password: form.get('password') })
      sessionStorage.setItem('studybuddy-token', result.token); setUser(result.user); setAuth(false)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function ask(event?: React.FormEvent) {
    event?.preventDefault()
    if (!requireUser() || !question.trim() || busy) return
    const text = question.trim(); setQuestion(''); setBusy(true); setError('')
    setMessages(old => [...old, { role: 'user', content: text }])
    try {
      const response = await post<{ conversation_id: string; answer: string; sources: Source[] }>('/chat', { question: text, conversation_id: session, document_ids: selected, response_mode: mode })
      sessionRequests.current++; changeSession(response.conversation_id); setMessages(old => [...old, { role: 'assistant', content: response.answer, sources: response.sources }]); await refresh()
    } catch (e) { setError((e as Error).message); setQuestion(text); setMessages(old => old.slice(0, -1)) } finally { setBusy(false) }
  }
  async function openSession(id: string) {
    if (busy) return
    const requestedToken = sessionStorage.getItem('studybuddy-token')
    const request = ++sessionRequests.current
    try { const data = await api<{ messages: Message[] }>(`/sessions/${id}`); if (requestedToken !== sessionStorage.getItem('studybuddy-token') || request !== sessionRequests.current) return; changeSession(id); setMessages(data.messages); setPage('Study chat') } catch (e) { setError((e as Error).message) }
  }
  async function removeSession() {
    if (!deletingSession || busy) return
    const id = deletingSession.id
    setBusy(true); setError(''); sessionRequests.current++
    try {
      await api(`/sessions/${id}`, { method: 'DELETE' })
      sessionRequests.current++
      setSessions(old => old.filter(s => s.id !== id))
      if (currentSession.current === id) {
        changeSession(null); setMessages([]); setQuestion('')
        window.speechSynthesis?.cancel(); setSpeaking(false)
      }
      setNotice('Study session deleted.')
    } catch (e) { setError((e as Error).message) }
    finally { setDeletingSession(null); setBusy(false) }
  }
  function sessionList() {
    return sessions.map(s => <div className={`session-item ${session === s.id ? 'selected' : ''}`} key={s.id}>
      <button className="session-open" disabled={busy} title={s.title} onClick={() => openSession(s.id)}><MessageCircle size={15}/><span>{s.title}</span></button>
      <button className="session-delete" disabled={busy || recording || transcribing} aria-label={`Delete session: ${s.title}`} title="Delete session" onClick={() => setDeletingSession(s)}><Trash2 size={16}/></button>
    </div>)
  }
  async function record() {
    if (recording) { recorder.current?.stop(); return }
    if (!requireUser()) return
    if (!navigator.mediaDevices || !window.MediaRecorder) { setError('Voice recording requires a supported browser on localhost or HTTPS. You can still type your question.'); return }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true }); audioStream.current = stream
      const type = ['audio/webm', 'audio/mp4', 'audio/ogg'].find(t => MediaRecorder.isTypeSupported(t))
      const media = new MediaRecorder(stream, type ? { mimeType: type } : undefined); recorder.current = media
      const chunks: BlobPart[] = []
      media.ondataavailable = event => { if (event.data.size) chunks.push(event.data) }
      media.onstop = async () => {
        if (recordTimer.current) clearTimeout(recordTimer.current)
        stream.getTracks().forEach(t => t.stop()); setRecording(false); setTranscribing(true)
        const mime = media.mimeType; const extension = mime.includes('mp4') ? 'm4a' : mime.includes('ogg') ? 'ogg' : 'webm'
        const form = new FormData(); form.append('file', new Blob(chunks, { type: mime }), `question.${extension}`)
        try { const result = await api<{ text: string }>('/voice/transcribe', { method: 'POST', body: form }); setQuestion(result.text); if (!result.text) setError('No speech detected. Please try again.') } catch (e) { setError((e as Error).message) } finally { setTranscribing(false) }
      }
      media.start(); setRecording(true)
      recordTimer.current = setTimeout(() => { if (media.state === 'recording') media.stop() }, 120000)
    } catch { audioStream.current?.getTracks().forEach(t => t.stop()); setError('Microphone access was unavailable. Allow microphone access in your browser, or type your question.') }
  }
  function speak(text: string) {
    if (!window.speechSynthesis) { setError('Speech playback is not supported in this browser.'); return }
    window.speechSynthesis.cancel()
    if (speaking) { setSpeaking(false); return }
    const utterance = new SpeechSynthesisUtterance(text.replace(/[#*`]|\[\d+\]/g, ''))
    utterance.onend = () => setSpeaking(false); utterance.onerror = () => setSpeaking(false)
    window.speechSynthesis.speak(utterance); setSpeaking(true)
  }
  async function generateQuiz() {
    if (!requireUser()) return
    setBusy(true); setError('')
    try { const next = await post<Quiz>('/quizzes/generate', { document_ids: selected.length ? selected : ready.map(d => d.id), count: quizCount }); setQuiz(next); setAnswers(Array(next.questions.length).fill(-1)); await refresh() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function submitQuiz() {
    if (!quiz) return
    setBusy(true)
    try { const result = await post<Result>(`/quizzes/${quiz.id}/submit`, { answers }); setQuiz({ ...quiz, result }); await refresh() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  function newChat() { if (busy) return; sessionRequests.current++; window.speechSynthesis?.cancel(); setSpeaking(false); setMessages([]); changeSession(null); setQuestion(''); setPage('Study chat') }
  const filtered = documents.filter(d => d.filename.toLowerCase().includes(search.toLowerCase()) && (filter === 'All files' || (filter === 'Documents' ? ['pdf', 'pptx', 'txt', 'md'].includes(d.kind) : filter === 'Images' ? ['png', 'jpg', 'jpeg', 'webp'].includes(d.kind) : ['mp3', 'wav', 'webm', 'ogg', 'm4a', 'mp4'].includes(d.kind))))

  function sourcesPanel() {
    return <aside className="sources-panel"><div className="section-heading"><h3>Your sources</h3><span className="count">{ready.length}</span></div><p className="muted small">Select materials for this session. No selection uses your entire library.</p><button className="outline full" onClick={() => requireUser() && input.current?.click()}><Plus size={16}/> Add materials</button><div className="source-list">{ready.map(d => <label className="source-select" key={d.id}><input type="checkbox" checked={selected.includes(d.id)} onChange={() => toggle(d.id)}/><FileIcon kind={d.kind}/><span>{d.filename}<small>{d.chunks} searchable chunks</small></span></label>)}{!ready.length && <div className="source-placeholder"><Layers size={30}/><p>Your sources will appear here once processed.</p></div>}</div><div className="source-note"><CheckCircle2 size={18}/><span>Answers stay connected to your selected study materials.</span></div></aside>
  }
  function documentTable(limit?: number) {
    const docs = limit ? filtered.slice(0, limit) : filtered
    return docs.length ? <div className="document-table">{docs.map(doc => <div className="document-row" key={doc.id}><FileIcon kind={doc.kind}/><div className="document-name"><button className="text-button" onClick={() => download(doc).catch(e => setError(e.message))}>{doc.filename}</button><small>{doc.kind.toUpperCase()} · {(doc.size / 1024).toFixed(0)} KB {doc.chunks > 0 && `· ${doc.chunks} chunks`}</small>{doc.error && <span className="inline-error">{doc.error}</span>}</div><span className={`status ${doc.status}`}>{doc.status === 'ready' ? <Check size={13}/> : ['queued', 'processing'].includes(doc.status) ? <LoaderCircle size={13} className="spin"/> : null}{doc.status}</span><div className="row-actions">{doc.status === 'failed' && <button className="icon-button" aria-label={`Retry ${doc.filename}`} onClick={() => api(`/documents/${doc.id}/retry`, { method: 'POST' }).then(refresh).catch(e => setError(e.message))}><RotateCcw size={16}/></button>}<button className="icon-button" aria-label={`Delete ${doc.filename}`} disabled={['queued', 'processing'].includes(doc.status)} onClick={() => setDeleting(doc)}><Trash2 size={16}/></button></div></div>)}</div> : <div className="library-empty"><span className="empty-symbol"><Library size={27}/></span><h3>{search || filter !== 'All files' ? 'No matching materials' : 'A home for everything you’re learning'}</h3><p>{search || filter !== 'All files' ? 'Try another search or file type.' : 'Add your first notes, slides, or recording to get started.'}</p>{!search && filter === 'All files' && <button className="text-link" onClick={() => upload([new File([sample], 'StudyBuddy sample notes.txt', { type: 'text/plain' })])}>Try it with sample notes <ChevronRight size={15}/></button>}</div>
  }

  return <div className="app-shell">
    <aside className="sidebar"><a className="brand" aria-label="StudyBuddy home" href="#" onClick={e => { e.preventDefault(); setPage('Overview') }}><Logo className="brand-logo"/>StudyBuddy<span className="brand-dot">.</span></a><div className="workspace-label">YOUR WORKSPACE</div><nav>{navigation.map(item => <button key={item.name} className={`nav-item ${page === item.name ? 'active' : ''}`} onClick={() => setPage(item.name)}><item.icon size={20}/>{item.name}{item.name === 'My library' && documents.length > 0 && <span className="nav-count">{documents.length}</span>}</button>)}</nav><button className="new-chat" onClick={newChat}><Plus size={17}/> New study session</button><div className="recent-label">RECENT SESSIONS</div><div className="recent-sessions">{sessionList()}{!sessions.length && <p>Your next lightbulb moment<br/>starts with a question.</p>}</div><div className="sidebar-bottom"><p className="retention-note">Chats expire 30 days after creation.</p><button className="profile" disabled={busy || uploading || recording || transcribing} onClick={() => user ? logout() : setAuth(true)}><span className="avatar">{user ? user.name.slice(0, 1).toUpperCase() : 'S'}</span><span><strong>{user?.name || 'Your study space'}</strong><small>{user ? 'Sign out' : 'Create a free local account'}</small></span>{user ? <LogOut size={16}/> : <ChevronRight size={16}/>}</button></div></aside>
    <div className="workspace"><header className="topbar"><div className="breadcrumb">Workspace <ChevronRight size={14}/><strong>{page}</strong></div><div className="top-right"><span className="private-badge"><CheckCircle2 size={15}/> Your materials. Your learning.</span>{!user && <button className="outline compact" onClick={() => { setRegister(false); setAuth(true) }}>Sign in</button>}<span className="avatar small-avatar">{user?.name.slice(0, 1).toUpperCase() || 'S'}</span></div></header>
    <main className={page === 'Study chat' ? 'main chat-main' : 'main'}>
      {error && !auth && <div className="alert error" role="alert"><span>{error}</span><button aria-label="Dismiss error" onClick={() => setError('')}><X size={17}/></button></div>}
      {notice && <div className="alert notice" role="status"><span>{notice}</span><button aria-label="Dismiss notification" onClick={() => setNotice('')}><X size={17}/></button></div>}
      {page === 'Overview' && <><div className="page-heading"><div><span className="eyebrow">MAKE ROOM FOR A LITTLE CURIOSITY</span><h1>{user ? `Let’s learn, ${user.name.split(' ')[0]}.` : 'Your next “aha!” starts here.'}</h1><p>Bring your materials. We’ll help you connect the dots.</p></div><button className="primary" onClick={() => requireUser() && input.current?.click()}><Plus size={18}/>Add materials</button></div>
        <section className="hero"><div className="hero-copy"><span className="hero-tag"><Sparkles size={14}/> YOUR PERSONAL LEARNING COMPANION</span><h2>Less searching.<br/>More understanding.</h2><p>Turn your notes, slides, and lectures into a conversation.<br className="desktop-break"/> Ask a question. Explore an idea. Make it click.</p><button className="hero-button" onClick={newChat}><MessageCircle size={18}/>Let’s study together</button><span className="hero-footnote"><BookOpen size={14}/>Grounded in your materials, with sources you can check.</span></div><div className="hero-art" aria-hidden="true"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><span className="art-spark one">✧</span><span className="art-spark two">✧</span><div className="floating-label label-notes"><FileText size={17}/>Your notes</div><div className="floating-label label-ideas"><Lightbulb size={17}/>Clearer ideas</div><div className="book-shape"><div className="book-spine"/><BookOpen size={66} strokeWidth={1.2}/><span>one idea<br/>at a time.</span><div className="book-lines"/></div><div className="audio-pill"><AudioLines size={24}/><span>Let’s talk it through</span></div></div></section>
        <section className="stats"><div><span className="stat-icon"><Library size={19}/></span><span><strong>{documents.length}</strong><small>Study materials</small></span></div><div><span className="stat-icon purple"><MessageCircle size={19}/></span><span><strong>{sessions.length}</strong><small>Conversations started</small></span></div><div><span className="stat-icon peach"><GraduationCap size={20}/></span><span><strong>{completed.length}</strong><small>Quizzes completed</small></span></div><div><span className="stat-icon blue"><Sparkles size={19}/></span><span><strong>{avg === null ? '—' : `${avg}%`}</strong><small>Average quiz score</small></span></div></section>
        <section><div className="section-heading"><h2>How would you like to learn?</h2><span className="muted small">A study style for every moment</span></div><div className="action-grid"><button className="action-card" onClick={newChat}><span className="action-icon"><MessageCircle/></span><h3>Talk to your materials</h3><p>Ask anything. Get clear answers with<br/>the sources to back them up.</p><span className="action-footer">Start a conversation <ChevronRight size={16}/></span></button><button className="action-card" onClick={() => { setPage('Study chat'); setNotice('Tap the microphone to record a question. Review the transcript before sending.') }}><span className="action-icon purple"><Mic/></span><h3>Think out loud</h3><p>Speak your questions and listen<br/>as the ideas come together.</p><span className="action-footer">Try voice learning <ChevronRight size={16}/></span></button><button className="action-card" onClick={() => setPage('Practice quizzes')}><span className="action-icon peach"><GraduationCap/></span><h3>Put it into practice</h3><p>Turn what you’ve learned into<br/>a quiz made from your notes.</p><span className="action-footer">Test your knowledge <ChevronRight size={16}/></span></button></div></section>
        <section className="bottom-grid"><div className="panel"><div className="section-heading"><h2>Your recent materials</h2><button className="text-link" onClick={() => setPage('My library')}>View library <ChevronRight size={15}/></button></div>{documentTable(3)}</div><div className="tip-card"><span className="tip-label"><Lightbulb size={17}/> A BETTER WAY TO STUDY</span><h3>Don’t just reread.<br/>Try recalling.</h3><p>Close your notes and explain an idea in your own words. Then ask StudyBuddy to help you fill in the gaps.</p><button className="text-link" onClick={() => { newChat(); setMode('tutor') }}>Start a revision session <ChevronRight size={15}/></button></div></section><footer>Made for curious minds. <span>Study at your own pace.</span></footer></>}
      {page === 'My library' && <><div className="page-heading"><div><span className="eyebrow">YOUR KNOWLEDGE, CONNECTED</span><h1>My library</h1><p>All your materials, ready for a better conversation.</p></div><button className="primary" disabled={uploading} onClick={() => requireUser() && input.current?.click()}><Plus size={18}/>Add materials</button></div><button className={`dropzone ${uploading ? 'is-loading' : ''}`} disabled={uploading} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); if (!uploading) upload(e.dataTransfer.files) }} onClick={() => requireUser() && input.current?.click()}>{uploading ? <LoaderCircle className="spin" size={32}/> : <UploadCloud size={34}/>}<strong>{uploading ? 'Uploading your materials…' : 'Drop a little knowledge here'}</strong><span>Drag files here, or click to browse</span><small>PDF, PPTX, images, audio, TXT & Markdown · Up to {health?.max_upload_mb || 20} MB per file</small></button><div className="library-toolbar"><div className="tabs">{['All files', 'Documents', 'Images', 'Audio'].map(label => <button className={filter === label ? 'selected' : ''} onClick={() => setFilter(label)} key={label}>{label}</button>)}</div><label className="search"><Search size={17}/><input placeholder="Find a material…" aria-label="Search materials" value={search} onChange={e => setSearch(e.target.value)}/></label></div><div className="panel">{documentTable()}</div><p className="muted small processing-note">Scanned notes need Tesseract OCR or a vision model. Lecture recordings need the configured transcription service.</p></>}
      {page === 'Study chat' && <><div className="page-heading"><div><span className="eyebrow">LET’S CONNECT THE DOTS</span><h1>Study chat</h1><p>A conversation with what you’re learning.</p></div><button className="outline" onClick={newChat} disabled={busy}><Plus size={17}/>New session</button></div><details className="mobile-session-history"><summary>Session history ({sessions.length})</summary><div className="recent-sessions">{sessionList()}{!sessions.length && <p>No saved sessions yet.</p>}</div></details><div className="chat-layout">{sourcesPanel()}<section className="chat-panel"><div className="chat-toolbar"><span><Sparkles size={17}/> StudyBuddy</span><label className="select-wrap"><select aria-label="Answer style" value={mode} onChange={e => setMode(e.target.value)}><option value="simple">Simple explanation</option><option value="exam">Exam answer</option><option value="tutor">Guided revision</option></select><ChevronDown size={14}/></label></div><div className="message-area">{!messages.length && <div className="chat-empty"><Logo className="chat-logo"/><h2>What’s on your mind?</h2><p>A tricky concept? A diagram that doesn’t quite click?<br/>Let’s work through it together.</p><div className="prompt-grid">{['Explain the main ideas in my notes', 'Help me revise one concept at a time', 'What does the forget gate do?', 'Write an exam answer from my materials'].map(prompt => <button key={prompt} onClick={() => setQuestion(prompt)}><MessageCircle size={15}/>{prompt}</button>)}</div>{!ready.length && <p className="empty-hint">Add your first source in My library to start learning.</p>}</div>}{messages.map((message, i) => <article className={`message ${message.role}`} key={message.id || i}><span className="message-avatar">{message.role === 'user' ? user?.name[0] || 'Y' : <Logo className="message-logo"/>}</span><div className="message-body"><strong>{message.role === 'user' ? 'You' : 'StudyBuddy'}</strong><ReactMarkdown components={{ img: () => null }}>{message.content}</ReactMarkdown>{!!message.sources?.length && <div className="citations">{message.sources.map((s, j) => <button onClick={() => setSource(s)} key={j}><FileText size={13}/>[{s.citation}] {s.filename} · {s.location}</button>)}</div>}{message.role === 'assistant' && <button className="read-aloud" onClick={() => speak(message.content)}>{speaking ? <Square size={14}/> : <Volume2 size={14}/>} {speaking ? 'Stop playback' : 'Listen'}</button>}</div></article>)}{busy && <div className="thinking"><LoaderCircle size={17} className="spin"/>Connecting your question to your sources…</div>}<div ref={bottom}/></div><form className="composer" onSubmit={ask}><textarea aria-label="Your question" placeholder={recording ? 'Listening… tap stop when you’re ready.' : transcribing ? 'Transcribing your question…' : 'Ask a question about your materials…'} value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask() } }} disabled={busy || recording || transcribing} rows={2}/><div className="composer-bottom"><span><Layers size={14}/>{selected.length ? `${selected.length} selected sources` : 'All your ready materials'}</span><div><button className={`icon-button mic ${recording ? 'recording' : ''}`} type="button" onClick={record} disabled={busy || transcribing} aria-label={recording ? 'Stop recording' : 'Record a question'}>{recording ? <Square size={19}/> : transcribing ? <LoaderCircle className="spin" size={19}/> : <Mic size={19}/>}</button><button className="send-button" aria-label="Send question" disabled={!question.trim() || busy || recording || transcribing}><Send size={18}/></button></div></div></form><p className="chat-disclaimer">Check the cited sources as you learn. Chats are deleted 30 days after creation.</p></section></div></>}
      {page === 'Practice quizzes' && <><div className="page-heading"><div><span className="eyebrow">MAKE IT STICK</span><h1>Practice quizzes</h1><p>A little practice today. A little more confidence tomorrow.</p></div>{quiz && <button className="outline" onClick={() => setQuiz(null)}>Back to quizzes</button>}</div><div className="quiz-layout">{sourcesPanel()}<section className="panel quiz-panel">{quiz ? <><div className="section-heading"><h2>{quiz.title}</h2><span className="count">{quiz.questions.length} questions</span></div>{quiz.result && <div className="quiz-score"><GraduationCap size={32}/><strong>{quiz.result.score} / {quiz.result.total}</strong><p>Practice complete. Review your answers and keep the ideas growing.</p></div>}{quiz.questions.map((q, i) => <div className="quiz-question" key={i}><h3><span>{i + 1}.</span> {q.question}</h3><div className="quiz-options">{q.options.map((option, j) => <label key={j} className={`${answers[i] === j ? 'chosen' : ''} ${quiz.result?.questions[i].answer === j ? 'correct' : ''}`}><input type="radio" name={`q${i}`} value={j} checked={(quiz.result?.answers[i] ?? answers[i]) === j} disabled={!!quiz.result} onChange={() => setAnswers(old => old.map((v, n) => n === i ? j : v))}/><span>{option}</span>{quiz.result?.questions[i].answer === j && <CheckCircle2 size={17}/>}</label>)}</div>{quiz.result && <div className="quiz-explanation"><p>{quiz.result.questions[i].explanation}</p><button className="text-link" onClick={() => setSource(quiz.result!.questions[i].source)}><FileText size={14}/>View source</button></div>}</div>)}{!quiz.result && <button className="primary" disabled={busy || answers.some(a => a < 0) || answers.length !== quiz.questions.length} onClick={submitQuiz}>{busy ? 'Checking…' : 'Check my answers'}</button>}</> : <><div className="quiz-intro"><span className="action-icon peach"><GraduationCap size={30}/></span><h2>See what you know.</h2><p>Generate a quiz from your selected materials.<br/>Get feedback and source explanations after you finish.</p><label className="quiz-count">Questions <select value={quizCount} onChange={e => setQuizCount(Number(e.target.value))}>{[3, 5, 10].map(n => <option key={n}>{n}</option>)}</select></label><button className="primary" disabled={busy || (user !== null && !ready.length)} onClick={generateQuiz}>{busy ? <LoaderCircle size={18} className="spin"/> : <Sparkles size={18}/>} {busy ? 'Creating your quiz…' : 'Generate a practice quiz'}</button>{!ready.length && <p className="muted small">Upload a source to get started.</p>}</div>{quizzes.length > 0 && <div className="quiz-history"><h3>Your practice history</h3>{quizzes.map(q => <button key={q.id} onClick={() => { setQuiz(q); setAnswers(q.result?.answers || Array(q.questions.length).fill(-1)) }}><GraduationCap size={19}/><span>{q.title}<small>{q.questions.length} questions</small></span><strong>{q.result ? `${q.result.score}/${q.result.total}` : 'Continue'}</strong></button>)}</div>}</>}</section></div></>}
    </main></div>
    <input ref={input} type="file" multiple hidden accept=".pdf,.pptx,.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.mp4,.webm,.ogg,.txt,.md" onChange={e => e.target.files && upload(e.target.files)}/>
    {auth && <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget && !busy) setAuth(false) }}><section className="modal auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title"><button className="modal-close icon-button" aria-label="Close sign in" onClick={() => setAuth(false)} disabled={busy}><X size={21}/></button><Logo className="auth-logo"/><h2 id="auth-title">{register ? 'Make yourself a study space.' : 'Welcome back.'}</h2><p>{register ? 'Your materials, conversations, and little breakthroughs—all together.' : 'Pick up where your curiosity left off.'}</p>{error && <div className="alert error" role="alert">{error}</div>}<form onSubmit={authenticate}>{register && <label>Your name<input name="name" required maxLength={100} autoComplete="name" autoFocus/></label>}<label>Email address<input name="email" type="email" required autoComplete="email" autoFocus={!register}/></label><label>Password<input name="password" type="password" required minLength={8} maxLength={128} autoComplete={register ? 'new-password' : 'current-password'}/><small>At least 8 characters</small></label><button className="primary full" disabled={busy}>{busy ? 'One moment…' : register ? 'Create my workspace' : 'Sign in'}</button></form><button className="auth-switch text-link" onClick={() => { setRegister(!register); setError('') }}>{register ? 'Already have an account? Sign in' : 'New here? Create an account'}</button></section></div>}
    {source && <div className="modal-backdrop" onClick={e => e.target === e.currentTarget && setSource(null)}><section className="modal source-modal" role="dialog" aria-modal="true" aria-labelledby="source-title"><button className="modal-close icon-button" aria-label="Close source" onClick={() => setSource(null)}><X size={21}/></button><span className="eyebrow">FROM YOUR MATERIALS</span><h2 id="source-title">{source.filename}</h2><span className="source-location"><FileText size={16}/>{source.location}</span><blockquote>{source.text}</blockquote><button className="outline" onClick={() => download(source).catch(e => setError(e.message))}><Download size={17}/>Download original</button></section></div>}
    {deletingSession && <div className="modal-backdrop"><section className="modal" role="dialog" aria-modal="true" aria-labelledby="delete-session-title"><h2 id="delete-session-title">Delete this study session?</h2><p>“{deletingSession.title}” and all its messages will be permanently deleted. Your uploaded materials will stay in your library.</p><div className="modal-actions"><button className="outline" disabled={busy} onClick={() => setDeletingSession(null)}>Keep session</button><button className="danger" disabled={busy} onClick={removeSession}><Trash2 size={16}/>{busy ? 'Deleting…' : 'Delete session'}</button></div></section></div>}
    {deleting && <div className="modal-backdrop"><section className="modal" role="dialog" aria-modal="true" aria-labelledby="delete-title"><h2 id="delete-title">Remove this material?</h2><p>{deleting.filename} will be removed from your library and search index. Existing conversations and quiz explanations keep their saved excerpts.</p><div className="modal-actions"><button className="outline" onClick={() => setDeleting(null)}>Keep material</button><button className="danger" disabled={busy} onClick={async () => { setBusy(true); try { await api(`/documents/${deleting.id}`, { method: 'DELETE' }); setDeleting(null); await refresh() } catch (e) { setError((e as Error).message); setDeleting(null) } finally { setBusy(false) } }}>Remove material</button></div></section></div>}
  </div>
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>)
