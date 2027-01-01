import { useEffect, useRef, useState } from 'react'

const PAD = { top: 8, right: 4, bottom: 20, left: 32 }

function niceMax(value) {
  const power = 10 ** Math.floor(Math.log10(value))
  return [1, 2, 5, 10].find((step) => step * power >= value) * power
}

// series: [{ key, label, color }]; max: fixed top of the axis, or omitted to fit the data
export default function LineChart({ title, data, series, unit, max, digits = 0, height = 130 }) {
  const ref = useRef(null)
  const [width, setWidth] = useState(300)
  const [hover, setHover] = useState(null)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])

  const top = max ?? niceMax(Math.max(1, ...data.flatMap((d) => series.map((s) => d[s.key]))))
  const plotWidth = Math.max(1, width - PAD.left - PAD.right)
  const plotHeight = height - PAD.top - PAD.bottom
  const x = (i) => PAD.left + (data.length > 1 ? (i / (data.length - 1)) * plotWidth : plotWidth)
  const y = (v) => PAD.top + plotHeight * (1 - Math.min(v, top) / top)

  const index = hover === null || !data.length ? null : Math.min(hover, data.length - 1)
  const point = index === null ? null : data[index]
  const span = data.length ? Math.round(data.at(-1).time - data[0].time) : 0

  function onMove(event) {
    const left = event.clientX - ref.current.getBoundingClientRect().left
    const i = Math.round(((left - PAD.left) / plotWidth) * (data.length - 1))
    setHover(Math.max(0, Math.min(data.length - 1, i)))
  }

  return (
    <div className="chart" ref={ref} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
      <svg width={width} height={height} role="img" aria-label={`${title}, last ${span} seconds`}>
        {[0, top / 2, top].map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)}
              className={tick === 0 ? 'baseline' : 'gridline'} />
            <text x={PAD.left - 8} y={y(tick) + 4} textAnchor="end">{tick}</text>
          </g>
        ))}
        <text x={PAD.left} y={height - 3}>{span}s ago</text>
        <text x={width - PAD.right} y={height - 3} textAnchor="end">now</text>
        {data.length > 1 && series.map((s) => {
          const line = data.map((d, i) => `${x(i)},${y(d[s.key])}`).join(' ')
          return (
            <g key={s.key}>
              {series.length === 1 && (
                <polygon points={`${x(0)},${y(0)} ${line} ${x(data.length - 1)},${y(0)}`} fill={s.color} opacity="0.14" />
              )}
              <polyline points={line} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" />
            </g>
          )
        })}
        {point && <line x1={x(index)} x2={x(index)} y1={PAD.top} y2={y(0)} className="crosshair" />}
        {point && series.map((s) => (
          <circle key={s.key} cx={x(index)} cy={y(point[s.key])} r="4" fill={s.color} className="marker" />
        ))}
      </svg>
      {point && (
        <div className="tooltip"
          style={x(index) > width / 2 ? { right: width - x(index) + 10 } : { left: x(index) + 10 }}>
          <div>{new Date(point.time * 1000).toLocaleTimeString()}</div>
          {series.map((s) => (
            <div key={s.key}>
              <i className="key" style={{ background: s.color }} />
              {s.label} <b>{point[s.key].toFixed(digits)} {unit}</b>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
