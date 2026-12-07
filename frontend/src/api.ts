export type User = { id: string; name: string; email: string }
export type Doc = { id: string; filename: string; kind: string; size: number; status: string; error?: string; chunks: number; created_at: string }
export type Source = { document_id: string; filename: string; location: string; text: string; citation?: number }
export type Message = { id?: string; role: string; content: string; sources?: Source[] }
export type Session = { id: string; title: string }
export type Quiz = { id: string; title: string; questions: { question: string; options: string[] }[]; result?: Result }
export type Result = { score: number; total: number; answers: number[]; questions: { question: string; options: string[]; answer: number; explanation: string; source: Source }[] }
export type Health = { ai_configured: boolean; vision_configured: boolean; database: string; max_upload_mb: number }

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = sessionStorage.getItem('studybuddy-token')
  const response = await fetch('/api' + path, { ...init, headers: { ...(init.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...init.headers } })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    if (response.status === 401 && !path.includes('/auth/')) window.dispatchEvent(new Event('studybuddy-expired'))
    const detail = data.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((e: { msg: string }) => e.msg).join('. ') : 'Something went wrong. Please try again.')
  }
  return response.status === 204 ? undefined as T : response.json()
}

export const post = <T,>(path: string, data: unknown) => api<T>(path, { method: 'POST', body: JSON.stringify(data) })

export async function download(source: Source | Doc) {
  const id = 'document_id' in source ? source.document_id : source.id
  const response = await fetch(`/api/documents/${id}/file`, { headers: { Authorization: `Bearer ${sessionStorage.getItem('studybuddy-token')}` } })
  if (!response.ok) throw new Error('This source is no longer available.')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a'); anchor.href = url; anchor.download = source.filename; anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
