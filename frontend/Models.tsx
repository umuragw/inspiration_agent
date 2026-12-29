import { useEffect, useState, useRef } from 'react'
import { RiKey2Line, RiArrowDownSLine, RiShieldKeyholeLine } from '@remixicon/react'
import { Button } from '@/components/base/buttons/button'
import { Input } from '@/components/base/input/input'
import { modelRequest } from './api'

export function Models({
  model,
  select,
  plaintext,
}: {
  model: string
  select: (id: string) => void
  plaintext: boolean
}) {
  const [key, setKey] = useState('')
  const [list, setList] = useState<string[]>([])
  const [expiry, setExpiry] = useState(0)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const seq = useRef(0)
  async function request(action: string) {
    const id = ++seq.current
    setBusy(action)
    setError('')
    try {
      const { models, expires } = await modelRequest(action, action === 'fetch' ? key.trim() : '')
      if (id !== seq.current) return
      setList(models)
      setKey('')
      setExpiry(expires)
      const last = sessionStorage.getItem('ia_model') || ''
      select(action === 'restore' && models.includes(last) ? last : '')
      if (!expires) sessionStorage.removeItem('ia_model')
    } catch (e) {
      if (id === seq.current) setError((e as Error).message)
    } finally {
      if (id === seq.current) setBusy('')
    }
  }
  useEffect(() => {
    request('restore')
    return () => {
      seq.current++
    }
  }, [])
  useEffect(() => {
    if (!expiry) return
    const timer = setTimeout(
      () => {
        setList([])
        select('')
        setExpiry(0)
        setError('密钥已过期，请重新填写。')
      },
      Math.max(0, expiry - Date.now()),
    )
    return () => clearTimeout(timer)
  }, [expiry])
  return (
    <div className="credentials">
      <div className="key-row">
        <Input
          id="apiKey"
          type="password"
          autoComplete="off"
          aria-label="API Key"
          placeholder={expiry ? '已保存 · 输入可替换' : '输入 API Key'}
          value={key}
          leadingIcon={RiKey2Line}
          isDisabled={!!busy}
          onChange={(v) => {
            setKey(v)
            setList([])
            select('')
            setError('')
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              if (key.trim() || expiry) request('fetch')
            }
          }}
        />
        <Button
          id="fetchModels"
          variant="secondary"
          disabled={!!busy || (!key.trim() && !expiry)}
          onClick={() => request('fetch')}
        >
          {busy === 'fetch' ? '获取中…' : '获取模型'}
        </Button>
      </div>
      <label className="select-box">
        <select
          id="model"
          aria-label="解析模型"
          value={model}
          disabled={!list.length || !!busy}
          onChange={(e) => {
            select(e.target.value)
            sessionStorage.setItem('ia_model', e.target.value)
          }}
        >
          <option value="">{busy === 'restore' ? '读取模型中…' : '请选择解析模型'}</option>
          {list.map((id) => (
            <option key={id}>{id}</option>
          ))}
        </select>
        <RiArrowDownSLine />
      </label>
      {error && <p role="alert">{error}</p>}
      <div className="key-note">
        <RiShieldKeyholeLine size={15} />
        {expiry
          ? '有效至 ' +
            new Date(expiry).toLocaleString('zh-CN', {
              month: 'numeric',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            })
          : '专用密钥保留 24 小时'}
        {!!(expiry || error) && (
          <button
            type="button"
            className="text-action"
            onClick={() => request('clear')}
            disabled={!!busy}
          >
            清除密钥
          </button>
        )}
      </div>
      <p className="privacy">
        资料摘录将发送至所选模型，可能产生费用。
        {plaintext && <strong>当前使用明文 HTTP，请勿提交敏感资料或密钥。</strong>}
      </p>
    </div>
  )
}
