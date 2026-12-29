import { useEffect, useRef, useState } from 'react'
import {
  RiArrowLeftSLine,
  RiArrowRightSLine,
  RiCloseLine,
  RiArrowRightUpLine,
  RiFullscreenLine,
  RiZoomInLine,
  RiZoomOutLine,
} from '@remixicon/react'
import { Button } from '@/components/base/buttons/button'
import type { Figure } from './api'

export const formats: Record<string, string> = {
  architecture: '模型结构图',
  framework: '方法框架图',
  pipeline: '流程图',
}
export const venueName = (id: string) => (id === 'neurips' ? 'NeurIPS' : id.toUpperCase())
const imagePath = (row: Figure, thumb = false) =>
  (thumb ? '/thumb/' : '/image/') + encodeURIComponent(row.id)

function Source({ row }: { row: Figure }) {
  if (!/^https?:\/\//i.test(row.paper)) return null
  return (
    <a href={row.paper} target="_blank" rel="noopener noreferrer" className="source">
      {row.source === 'template' ? '模板来源' : '原论文'}
      <RiArrowRightUpLine size={15} />
    </a>
  )
}

function Viewer({
  rows,
  index,
  set,
  close,
}: {
  rows: Figure[]
  index: number
  set: (n: number) => void
  close: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [large, zoom] = useState(false)
  const row = rows[index]
  const step = (dir: number) => {
    zoom(false)
    set((index + dir + rows.length) % rows.length)
  }
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      id="zoom"
      className="viewer"
      ref={ref}
      onCancel={close}
      aria-label="原图预览"
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
      onKeyDown={(e) => {
        if (e.key === 'ArrowLeft') step(-1)
        if (e.key === 'ArrowRight') step(1)
      }}
    >
      <div className="viewer-content">
        <div className="viewer-tools">
          <span className="venue" data-venue={row.venue}>
            {venueName(row.venue)} {row.year}
          </span>
          <span className="grow">{formats[row.pattern]}</span>
          <Button
            variant="ghost"
            iconOnly
            aria-label={large ? '适应窗口' : '放大图片'}
            leadingIcon={large ? RiZoomOutLine : RiZoomInLine}
            onClick={() => zoom(!large)}
          />
          <Button
            variant="ghost"
            id="close"
            iconOnly
            aria-label="关闭"
            leadingIcon={RiCloseLine}
            onClick={close}
          />
        </div>
        <div className={'stage' + (large ? ' large' : '')} key={row.id}>
          <img id="big" src={imagePath(row)} alt={row.title} onClick={() => zoom(!large)} />
        </div>
        <div className="viewer-footer">
          <div className="grow">
            <h3>{row.title}</h3>
            {row.reasons?.length ? (
              <p className="preview-reasons">{row.reasons.join(' · ')}</p>
            ) : null}
            <Source row={row} />
          </div>
          <div className="arrows">
            <Button
              variant="secondary"
              iconOnly
              aria-label="上一张"
              leadingIcon={RiArrowLeftSLine}
              onClick={() => step(-1)}
              disabled={rows.length < 2}
            />
            {index + 1} / {rows.length}
            <Button
              variant="secondary"
              iconOnly
              aria-label="下一张"
              leadingIcon={RiArrowRightSLine}
              onClick={() => step(1)}
              disabled={rows.length < 2}
            />
          </div>
        </div>
      </div>
    </dialog>
  )
}

export function Gallery({
  rows,
  list,
  history = false,
}: {
  rows: Figure[]
  list: boolean
  history?: boolean
}) {
  const [active, set] = useState<number | null>(null)
  return (
    <>
      <div
        id={history ? 'history-cards' : 'cards'}
        className={list ? 'gallery-cards list' : 'gallery-cards'}
      >
        {rows.map((row, i) => (
          <article key={row.id}>
            <button
              className="picture"
              type="button"
              onClick={() => set(i)}
              aria-label={'查看原图 ' + row.title}
            >
              <img src={imagePath(row, true)} loading={i < 6 ? 'eager' : 'lazy'} alt={row.title} />
              <span>
                <RiFullscreenLine size={17} />
              </span>
            </button>
            <div className="details">
              <div className="meta">
                <span className="venue" data-venue={row.venue}>
                  {venueName(row.venue)} {row.year}
                </span>
                <Source row={row} />
              </div>
              <h3>
                <button type="button" title={row.title} onClick={() => set(i)}>
                  {row.title}
                </button>
              </h3>
              {row.reasons?.length ? (
                <ul className="reasons">
                  {row.reasons.map((reason, index) => (
                    <li key={index} title={reason}>
                      {reason}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          </article>
        ))}
      </div>
      {active !== null && rows[active] && (
        <Viewer rows={rows} index={active} set={set} close={() => set(null)} />
      )}
    </>
  )
}
