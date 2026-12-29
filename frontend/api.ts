export interface Figure {
  id: string
  title: string
  pattern: string
  venue: string
  year: string | number
  paper: string
  source: string
  reasons?: string[]
}
export interface Results {
  rows: Figure[]
  count?: number
  elapsed_ms?: number
  graph?: { reader: string }
}
export interface Stage {
  percent: number
  stage: string
}

export async function modelRequest(action: string, apiKey: string) {
  const res = await fetch('/models', {
    method: 'POST',
    body: new URLSearchParams({ action, api_key: apiKey }),
  })
  const data = await res.json()
  if (!res.ok) throw Error(data.error || '无法获取模型列表')
  return {
    models: data.models as string[],
    expires: Number(res.headers.get('X-Key-Expires')) * 1000,
  }
}

export async function browse(params: URLSearchParams, signal: AbortSignal): Promise<Results> {
  const res = await fetch('/browse?' + params, { signal })
  const data = await res.json()
  if (!res.ok) throw Error(data.error || '素材库暂时不可用')
  return data
}

export async function search(
  body: FormData,
  signal: AbortSignal,
  report: (s: Stage) => void,
): Promise<Results> {
  const res = await fetch('/search', {
    method: 'POST',
    body,
    signal,
    headers: { Accept: 'application/x-ndjson' },
  })
  if (!res.ok) throw Error((await res.json()).error || '检索失败')
  if (!res.body) throw Error('没有收到检索数据')
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let pending = ''
  try {
    for (;;) {
      const { value, done } = await reader.read()
      const lines = (pending + (value ?? '')).split('\n')
      pending = done ? '' : lines.pop()!
      for (const line of lines) {
        if (!line.trim()) continue
        const event = JSON.parse(line)
        if (event.error) throw Error(event.error)
        if (event.result) return event.result
        report(event)
      }
      if (done) throw Error('检索连接中断，请重试。')
    }
  } finally {
    reader.releaseLock()
  }
}
