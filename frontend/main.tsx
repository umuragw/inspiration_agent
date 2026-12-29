import { useEffect, useState, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import {
  RiSparkling2Line,
  RiSearchLine,
  RiFileCodeLine,
  RiFileTextLine,
  RiText,
  RiUploadCloud2Line,
  RiRefreshLine,
  RiDatabase2Line,
  RiLayoutGridLine,
  RiListCheck,
  RiArrowDownSLine,
  RiCalendarLine,
  RiBuilding4Line,
  RiArrowLeftSLine,
  RiArrowRightSLine,
  RiTimeLine,
  RiCloseLine,
  RiFilePaper2Line,
  RiGalleryLine,
  RiStackLine,
} from '@remixicon/react'
import { Button } from '@/components/base/buttons/button'
import { Tabs, TabList, Tab } from '@/components/base/tabs/tabs'
import { Switch } from '@/components/base/switch/switch'
import { Input } from '@/components/base/input/input'
import { History, stamp } from './HistoryPanel'
import { identify, readHistory, remember, type Entry } from './history'
import { Models } from './Models'
import { Gallery, formats, venueName } from './Gallery'
import { browse, search, type Stage, type Results } from './api'
import './app.css'

const root = document.getElementById('app')!
const config: {
  total: number
  years: number[]
  venues: string[]
  plaintext: boolean
  demo: string
  revision: string
  service: string
  demoRevision: string
} = JSON.parse(root.dataset.config!)
const years = config.years.map(String)
const emphasis: Record<string, string> = {
  architecture: '网络拓扑、模块功能和特征融合',
  framework: '研究方法、创新机制和阶段协作',
  pipeline: '步骤顺序、分支反馈和数据流向',
}
const formatsForCode = [
  'py',
  'txt',
  'md',
  'tex',
  'yaml',
  'yml',
  'json',
  'cpp',
  'h',
  'cu',
  'js',
  'ts',
]
const sources = { code: '上传代码', document: '上传文档', text: '粘贴文本' }
type Mode = keyof typeof sources
const fileIcons = { code: RiFileCodeLine, document: RiFileTextLine, text: RiText }
const blank = { rows: [], count: 0 }
function Duration({ start, end, server }: { start: number; end: number; server?: number }) {
  const [now, set] = useState(performance.now())
  useEffect(() => {
    if (end) return
    const timer = setInterval(() => set(performance.now()), 100)
    return () => clearInterval(timer)
  }, [start, end])
  return (
    <span
      className="elapsed"
      id="elapsed"
      title={server !== undefined ? '服务端 ' + (server / 1000).toFixed(2) + ' 秒' : undefined}
    >
      <RiTimeLine size={16} />
      {end ? '检索耗时' : '已用时'} {(Math.max(0, (end || now) - start) / 1000).toFixed(2)} 秒
    </span>
  )
}

function App() {
  const [resetVersion, resetModels] = useState(0)
  const [mode, setMode] = useState<Mode>('code'),
    [deep, setDeep] = useState(true),
    [model, setModel] = useState('')
  const [file, setFile] = useState<File | null>(null),
    [drag, setDrag] = useState(false),
    [demo, setDemo] = useState(false)
  const [text, setText] = useState(''),
    [figure, setFigure] = useState(''),
    [problem, issue] = useState('')
  const [pattern, choose] = useState('architecture'),
    [venue, setVenue] = useState(''),
    [period, setPeriod] = useState('all')
  const [year, setYear] = useState(years[0]),
    [from, setFrom] = useState(years[3] || years[0]),
    [to, setTo] = useState(years[0])
  const [list, setList] = useState(false),
    [page, setPage] = useState(0),
    [reload, refresh] = useState(0)
  const [data, show] = useState<Results>(blank),
    [stage, progress] = useState<Stage | null>(null),
    [error, fail] = useState('')
  const [reused, setReused] = useState<Entry | null>(null)
  const [notice, setNotice] = useState('')
  const [times, time] = useState({ start: 0, end: 0 }),
    [loading, load] = useState(true)
  const req = useRef<AbortController | null>(null),
    board = useRef<HTMLElement>(null)
  const busy = !!stage,
    results = !!times.start
  const extensions = mode === 'code' ? formatsForCode : ['pdf', 'doc', 'docx']
  const invalid = period === 'range' && from > to
  const max = Math.ceil((data.count || 0) / 12)
  function filters() {
    const params = new URLSearchParams({ pattern, venue })
    if (period === 'single') params.set('year', year)
    if (period === 'range') {
      params.set('year_from', from)
      params.set('year_to', to)
    }
    return params
  }
  function begin() {
    req.current?.abort()
    req.current = new AbortController()
    setReused(null)
    setNotice('')
    show(blank)
    fail('')
    progress(null)
    load(true)
    return req.current.signal
  }
  useEffect(() => {
    const signal = begin()
    time({ start: 0, end: 0 })
    if (invalid) {
      load(false)
      return
    }
    const params = filters()
    params.set('page', String(page))
    browse(params, signal)
      .then((r) => {
        if (!signal.aborted) show(r)
      })
      .catch((e) => {
        if (!signal.aborted) fail(e.message)
      })
      .finally(() => {
        if (!signal.aborted) load(false)
      })
    return () => req.current?.abort()
  }, [page, pattern, venue, period, year, from, to, reload])
  useEffect(() => {
    if (times.start && window.innerWidth <= 850) board.current?.scrollIntoView({ block: 'start' })
  }, [times.start])
  function gallery() {
    setPage(0)
    refresh((r) => r + 1)
  }
  function changed() {
    issue('')
    if (results) gallery()
  }
  function changeMode(next: Mode) {
    changed()
    setMode(next)
    setFile(null)
    setDemo(false)
    setFigure('')
  }
  function upload(files: FileList | null) {
    if (!files?.length) return
    changed()
    setDemo(false)
    setFile(null)
    const f = files[0]
    if (
      files.length !== 1 ||
      !extensions.some((x) => f.name.toLowerCase().endsWith('.' + x)) ||
      f.size > 24 * 1024 * 1024
    ) {
      issue('请选择一个支持的文件，大小不能超过 24 MB。')
      return
    }
    setFile(f)
  }
  function reset() {
    resetModels((n) => n + 1)
    setModel('')
    changeMode('code')
    setDeep(true)
    setText('')
    choose('architecture')
    setVenue('')
    setPeriod('all')
    setYear(years[0])
    setFrom(years[3] || years[0])
    setTo(years[0])
    gallery()
  }
  function toggle(value: boolean) {
    changed()
    setDeep(value)
    setModel('')
    setDemo(false)
  }
  async function submit(example = false, force = false) {
    if (busy || invalid) return
    const form = new FormData()
    const isDemo = example || demo
    const localSample = 'Transformer 图像分割，多尺度编码器与解码器之间有跳跃连接。'
    if (example) {
      setDeep(false)
      setModel('')
      setDemo(!!config.demo)
      setFile(null)
      setFigure('')
      setMode(config.demo ? 'document' : 'text')
      setText(config.demo ? '' : localSample)
    }
    if (isDemo && config.demo) {
      form.set('example', '1')
      form.set('mode', 'document')
    } else if (example || mode === 'text') {
      if (!example && !text.trim()) return issue('请先粘贴方法段落、模型代码或关键词。')
      form.set('mode', 'text')
      form.set('text', example ? localSample : text)
    } else {
      if (!file)
        return issue(mode === 'code' ? '请先上传代码文件。' : '请先上传 PDF 或 Word 文档。')
      form.set('mode', mode)
      form.set('file', file)
    }
    if (!example && mode !== 'code') form.set('figure', figure.trim())
    if (!isDemo && deep) {
      if (!model) return issue('请获取并选择解析模型，或关闭深度分析。')
      form.set('model', model)
    }
    form.set('deep', deep && !isDemo ? '1' : '0')
    filters().forEach((v, k) => form.set(k, v))
    issue('')
    const signal = begin(),
      start = performance.now()
    time({ start, end: 0 })
    progress({ percent: 1, stage: '检查检索历史' })
    try {
      const input = await identify(form, config).catch(() => null)
      if (signal.aborted) return
      if (input && !force) {
        const previous = readHistory().find((item) => item.id === input.id)
        if (previous) {
          show({ rows: previous.rows })
          setReused(previous)
          return
        }
      }
      progress({ percent: 2, stage: '提交资料' })
      const response = await search(form, signal, (s) => {
        if (!signal.aborted) progress(s)
      })
      if (signal.aborted) return
      show(response)
      if (response.rows.length) {
        try {
          if (!input) throw Error('History unavailable')
          remember(input, response, performance.now() - start)
        } catch {
          setNotice('本次结果未保存到检索历史，请检查浏览器存储权限或可用空间。')
        }
      }
    } catch (e) {
      if (!signal.aborted) fail((e as Error).message)
    } finally {
      if (!signal.aborted) {
        time({ start, end: performance.now() })
        progress(null)
        load(false)
      }
    }
  }
  const options = years.map((y) => (
    <option key={y} value={y}>
      {y} 年
    </option>
  ))
  function turn(n: number) {
    setPage(n)
    board.current?.scrollIntoView({ block: 'start' })
  }
  return (
    <>
      <header>
        <div className="frame top">
          <div className="brand">
            <span className="mark">
              <RiStackLine size={23} />
            </span>
            Inspiration Agent
          </div>
          <span className="divider" />
          <span className="crumb">论文配图检索</span>
          <span className="grow" />
          <span className="library-total">
            <RiDatabase2Line size={17} />
            本地素材库 <b>{config.total.toLocaleString('en-US')}</b>
          </span>
          <History busy={busy} />
        </div>
      </header>
      <main className="frame workspace">
        <aside>
          <form
            id="query"
            onSubmit={(e) => {
              e.preventDefault()
              submit()
            }}
          >
            <div className="row between">
              <h2>检索设置</h2>
              <Button
                size="small"
                variant="ghost"
                leadingIcon={RiRefreshLine}
                disabled={busy}
                onClick={reset}
              >
                重置
              </Button>
            </div>
            <Tabs
              selectedKey={mode}
              onSelectionChange={(k) => changeMode(k as Mode)}
              isDisabled={busy}
            >
              <TabList aria-label="资料来源">
                {(Object.keys(sources) as Mode[]).map((m) => (
                  <Tab key={m} id={m} icon={fileIcons[m]}>
                    {sources[m]}
                  </Tab>
                ))}
              </TabList>
            </Tabs>
            {mode === 'text' ? (
              <textarea
                id="text"
                aria-label="粘贴文本"
                value={text}
                disabled={busy}
                onChange={(e) => {
                  changed()
                  setText(e.target.value)
                }}
                placeholder="粘贴模型代码、论文方法段落或关键词…"
              />
            ) : (
              <label
                id="drop"
                className={drag ? 'drop dragging' : 'drop'}
                onDragOver={(e) => {
                  e.preventDefault()
                  setDrag(true)
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDrag(false)
                  if (!busy) upload(e.dataTransfer.files)
                }}
              >
                <input
                  id="file"
                  type="file"
                  disabled={busy}
                  accept={extensions.map((x) => '.' + x).join(',')}
                  onChange={(e) => {
                    upload(e.target.files)
                    e.target.value = ''
                  }}
                />
                <span className="upload-icon">
                  {file || demo ? <RiFilePaper2Line size={23} /> : <RiUploadCloud2Line size={24} />}
                </span>
                <strong>
                  {file ? (
                    file.name
                  ) : demo ? (
                    config.demo + '.pdf'
                  ) : (
                    <>
                      拖放{mode === 'code' ? '代码' : '文档'}到这里，或<span>选择文件</span>
                    </>
                  )}
                </strong>
                <small>
                  {file || demo
                    ? '点击更换文件'
                    : (mode === 'code' ? 'PY、JS、CPP 等' : 'PDF、DOC、DOCX') + ' · 最大 24 MB'}
                </small>
              </label>
            )}
            {mode !== 'code' && (
              <Input
                aria-label="关注图号"
                placeholder="关注图号（可选），如 2 或 3(b)"
                value={figure}
                isDisabled={busy}
                maxLength={24}
                onChange={(v) => {
                  changed()
                  setFigure(v)
                }}
              />
            )}
            <div className="row between deep">
              <label htmlFor="deep">
                <RiSparkling2Line size={19} />
                深度分析
              </label>
              <Switch
                id="deep"
                isSelected={deep}
                aria-label="深度分析"
                isDisabled={busy}
                onChange={toggle}
              />
            </div>
            {deep ? (
              <fieldset disabled={busy}>
                <Models
                  key={resetVersion}
                  model={model}
                  select={setModel}
                  plaintext={config.plaintext}
                />
              </fieldset>
            ) : (
              <p className="privacy">使用本地分析，资料不会发送给外部模型。</p>
            )}
            {problem && <p role="alert">{problem}</p>}
            <Button id="submit" type="submit" disabled={busy || invalid} leadingIcon={RiSearchLine}>
              {busy ? '检索中…' : '检索参考图'}
            </Button>
            <Button
              id="example"
              onClick={() => submit(true)}
              disabled={busy || invalid}
              variant="ghost"
              size="small"
              leadingIcon={RiFilePaper2Line}
            >
              试用本地示例{config.demo ? ' · ' + config.demo : ''}
            </Button>
          </form>
        </aside>
        <section ref={board} className="board" data-results={results}>
          <div className="row title-line">
            <h1 id="heading">{results ? '检索结果' : '参考图库'}</h1>
            {!loading && !error && !invalid && (
              <span className="count">{results ? data.rows.length : data.count} 张</span>
            )}
            {results && !reused && <Duration {...times} server={data.elapsed_ms} />}
            <span className="grow" />
            {results && !busy && (
              <Button id="browse" variant="secondary" size="small" onClick={gallery}>
                返回图库
              </Button>
            )}
            <div className="view">
              <Button
                iconOnly
                variant="ghost"
                size="small"
                aria-label="网格视图"
                aria-pressed={!list}
                leadingIcon={RiLayoutGridLine}
                onClick={() => setList(false)}
              />
              <Button
                iconOnly
                variant="ghost"
                size="small"
                aria-label="列表视图"
                aria-pressed={list}
                leadingIcon={RiListCheck}
                onClick={() => setList(true)}
              />
            </div>
          </div>
          <div className="filters">
            <Tabs
              selectedKey={pattern}
              isDisabled={busy}
              onSelectionChange={(k) => {
                setPage(0)
                choose(String(k))
              }}
            >
              <TabList aria-label="图类型">
                {Object.entries(formats).map(([k, label]) => (
                  <Tab id={k} key={k}>
                    {label}
                  </Tab>
                ))}
              </TabList>
            </Tabs>
            <div className="filter-tools">
              <div className="selects">
                <label className="select-box">
                  <RiBuilding4Line />
                  <select
                    aria-label="素材来源"
                    id="venue"
                    disabled={busy}
                    value={venue}
                    onChange={(e) => {
                      setPage(0)
                      setVenue(e.target.value)
                    }}
                  >
                    <option value="">全部来源</option>
                    {config.venues.map((v) => (
                      <option key={v} value={v}>
                        {venueName(v)}
                      </option>
                    ))}
                  </select>
                  <RiArrowDownSLine />
                </label>
                <label className="select-box">
                  <RiCalendarLine />
                  <select
                    id="period"
                    aria-label="发表年份"
                    disabled={busy}
                    value={period}
                    onChange={(e) => {
                      setPage(0)
                      setPeriod(e.target.value)
                    }}
                  >
                    <option value="all">不限年份</option>
                    <option value="single">指定年份</option>
                    <option value="range">年份范围</option>
                  </select>
                  <RiArrowDownSLine />
                </label>
              </div>
              {period !== 'all' && (
                <div className="dates">
                  {period === 'single' ? (
                    <select
                      id="year"
                      aria-label="指定年份"
                      disabled={busy}
                      value={year}
                      onChange={(e) => {
                        setPage(0)
                        setYear(e.target.value)
                      }}
                    >
                      {options}
                    </select>
                  ) : (
                    <>
                      <select
                        id="yearFrom"
                        aria-label="起始年份"
                        disabled={busy}
                        value={from}
                        onChange={(e) => {
                          setPage(0)
                          setFrom(e.target.value)
                        }}
                      >
                        {options}
                      </select>
                      至
                      <select
                        id="yearTo"
                        aria-label="结束年份"
                        disabled={busy}
                        value={to}
                        onChange={(e) => {
                          setPage(0)
                          setTo(e.target.value)
                        }}
                      >
                        {options}
                      </select>
                    </>
                  )}
                  <Button
                    variant="ghost"
                    size="small"
                    iconOnly
                    aria-label="清除年份限制"
                    onClick={() => {
                      setPage(0)
                      setPeriod('all')
                    }}
                    disabled={busy}
                    leadingIcon={RiCloseLine}
                  />
                </div>
              )}
            </div>
          </div>
          <div className="rank-hint">
            <RiSearchLine size={16} />
            <span>优先匹配{emphasis[pattern]}</span>
            {data.graph && <span className="analysis-mode">{data.graph.reader}</span>}
          </div>
          <div aria-live="polite">
            {stage && (
              <div className="meter">
                <div className="row between">
                  {stage.stage}
                  <b>{stage.percent}%</b>
                </div>
                <progress max="100" value={stage.percent} />
              </div>
            )}
            {notice && (
              <p className="reader" role="alert">
                {notice}
              </p>
            )}
            {reused && (
              <div className="reuse-banner">
                <div className="grow">
                  <strong>已复用检索历史</strong> · {reused.title}
                  <p>{stamp(reused)}</p>
                </div>
                <Button
                  size="small"
                  variant="secondary"
                  leadingIcon={RiRefreshLine}
                  onClick={() => submit(false, true)}
                >
                  重新检索
                </Button>
              </div>
            )}

            {(invalid || error || (!data.rows.length && !loading)) && (
              <div className="empty">
                <RiGalleryLine size={35} />
                {invalid
                  ? '起始年份不能晚于结束年份。'
                  : error || '没有匹配的配图，请放宽筛选条件或更换关键词。'}
              </div>
            )}
          </div>
          {loading && !stage ? (
            <div className="skeleton" aria-label="加载素材" />
          ) : (
            <Gallery rows={data.rows} list={list} />
          )}
          {!results && max > 1 && (
            <div className="arrows pages">
              <Button
                variant="secondary"
                size="small"
                iconOnly
                id="prev"
                aria-label="上一页"
                disabled={!page}
                leadingIcon={RiArrowLeftSLine}
                onClick={() => turn(page - 1)}
              />
              {page + 1} / {max}
              <Button
                id="next"
                variant="secondary"
                size="small"
                iconOnly
                aria-label="下一页"
                disabled={page + 1 >= max}
                leadingIcon={RiArrowRightSLine}
                onClick={() => turn(page + 1)}
              />
            </div>
          )}
          <footer>论文配图归原作者及出版方所有，使用前请核对来源和许可。</footer>
        </section>
      </main>
    </>
  )
}
createRoot(root).render(<App />)
