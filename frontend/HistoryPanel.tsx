import { useRef, useState } from 'react'
import {
  RiArrowLeftLine,
  RiCloseLine,
  RiDeleteBinLine,
  RiHistoryLine,
  RiSearchLine,
} from '@remixicon/react'
import { Button } from '@/components/base/buttons/button'
import { Input } from '@/components/base/input/input'
import { Gallery, formats, venueName } from './Gallery'
import { readHistory, removeHistory, type Entry } from './history'

function describe(item: Entry) {
  return [
    formats[item.pattern],
    item.figure && '图 ' + item.figure,
    item.venue && venueName(item.venue),
    item.years || '不限年份',
    item.model || '本地分析',
  ]
    .filter(Boolean)
    .join(' · ')
}

export function stamp(item: Entry) {
  return (
    new Date(item.saved).toLocaleString('zh-CN', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }) +
    ' · ' +
    item.rows.length +
    ' 张 · 原耗时 ' +
    (item.duration / 1000).toFixed(2) +
    '秒'
  )
}

export function History({ busy }: { busy: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [entries, setEntries] = useState<Entry[]>([])
  const [query, setQuery] = useState('')
  const [current, setCurrent] = useState<Entry | null>(null)
  const [problem, setProblem] = useState('')
  function open() {
    setEntries(readHistory())
    setCurrent(null)
    setQuery('')
    setProblem('')
    dialog.current?.showModal()
  }
  function remove(item?: Entry) {
    if (
      !window.confirm(
        item ? '确定删除这条检索历史吗？' : '确定清空此浏览器中的全部检索历史吗？此操作无法撤销。',
      )
    )
      return
    try {
      removeHistory(item?.id)
      setEntries(readHistory())
      setProblem('')
    } catch {
      setProblem('浏览器无法删除记录，请检查网站存储权限。')
    }
  }
  const found = entries.filter((e) =>
    [e.title, describe(e), ...e.rows.map((r) => r.title)]
      .join(' ')
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  )
  return (
    <>
      <Button
        variant="secondary"
        size="small"
        id="history"
        disabled={busy}
        leadingIcon={RiHistoryLine}
        onClick={open}
      >
        检索历史
      </Button>
      <dialog
        className={'viewer history' + (current ? ' detail' : '')}
        ref={dialog}
        aria-label="检索历史"
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close()
        }}
        onClose={() => {
          setCurrent(null)
          setEntries([])
        }}
      >
        <div className="history-wrap">
          <div className="viewer-tools">
            {current ? (
              <Button
                size="small"
                variant="secondary"
                leadingIcon={RiArrowLeftLine}
                onClick={() => setCurrent(null)}
              >
                返回历史
              </Button>
            ) : (
              <h2>检索历史</h2>
            )}
            <span className="grow" />
            {!current && entries.length > 0 && (
              <button type="button" className="clear-log" onClick={() => remove()}>
                清空历史
              </button>
            )}
            <Button
              size="small"
              variant="ghost"
              iconOnly
              aria-label="关闭历史"
              leadingIcon={RiCloseLine}
              onClick={() => dialog.current?.close()}
            />
          </div>
          {current ? (
            <div className="history-body" key={current.id}>
              <h2>{current.title}</h2>
              <p>{describe(current)}</p>
              <p>{stamp(current)}</p>
              <Gallery history rows={current.rows} list={false} />
            </div>
          ) : (
            <>
              <div className="history-info">
                <Input
                  aria-label="搜索历史"
                  placeholder="搜索文件名、论文标题、图类型或模型"
                  value={query}
                  onChange={setQuery}
                  leadingIcon={RiSearchLine}
                />
                <p>仅在当前浏览器保留最近 50 条结果，不保存原文件。点击记录直接查看候选图。</p>
                {problem && <p role="alert">{problem}</p>}
              </div>
              <div className="history-body" key="list">
                {found.map((item) => (
                  <div key={item.id} className="history-row">
                    <button type="button" className="open-log" onClick={() => setCurrent(item)}>
                      <img
                        alt=""
                        loading="lazy"
                        src={'/thumb/' + encodeURIComponent(item.rows[0].id)}
                      />
                      <span className="grow">
                        <strong>{item.title}</strong>
                        <span>{describe(item)}</span>
                        <span>{stamp(item)}</span>
                      </span>
                    </button>
                    <Button
                      size="small"
                      iconOnly
                      variant="ghost"
                      leadingIcon={RiDeleteBinLine}
                      aria-label={'删除 ' + item.title}
                      onClick={() => remove(item)}
                    />
                  </div>
                ))}
                {!found.length && (
                  <div className="history-empty">
                    <RiHistoryLine size={32} />
                    {entries.length
                      ? '没有符合条件的记录'
                      : '暂无检索历史，检索到候选图后会自动保存。'}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </dialog>
    </>
  )
}
