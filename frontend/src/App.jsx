import { useEffect, useState } from 'react'
import Devices from './Devices.jsx'
import LineChart from './LineChart.jsx'
// Inlined, so that the offline logo can still be shown once the app has stopped.
import logo from './assets/logo.svg?inline'
import logoOffline from './assets/logo-offline.svg?inline'

const gb = (bytes) => (bytes / 1024 ** 3).toFixed(1)

function uptime(seconds) {
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${days ? `${days}d ` : ''}${hours}h ${minutes}m`
}

function useStatus() {
  const [status, setStatus] = useState(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    let timer
    let cancelled = false
    async function poll() {
      clearTimeout(timer)
      try {
        const response = await fetch('/api/status', { signal: AbortSignal.timeout(5000) })
        if (!response.ok) throw new Error(response.statusText)
        const body = await response.json()
        if (cancelled) return
        setStatus(body)
        setOffline(false)
      } catch {
        if (!cancelled) setOffline(true)
      }
      if (cancelled) return
      clearTimeout(timer)
      // A hidden tab only needs to keep its icon up to date.
      timer = setTimeout(poll, document.hidden ? 15000 : 2000)
    }
    poll()
    document.addEventListener('visibilitychange', poll)
    return () => {
      document.removeEventListener('visibilitychange', poll)
      cancelled = true
      clearTimeout(timer)
    }
  }, [])

  return { status, offline }
}

// Shows in the header and on the browser tab whether the app is running.
function AppStatus({ offline }) {
  useEffect(() => {
    document.querySelector('link[rel="icon"]').href = offline ? logoOffline : logo
    document.title = offline ? 'Stopped · Laptop Monitor' : 'Laptop Monitor'
  }, [offline])

  return (
    <div className={offline ? 'app-status stopped' : 'app-status'} role="status">
      <span className="dot" aria-hidden="true" />
      {offline ? 'App stopped' : 'App running'}
    </div>
  )
}

function Vital({ title, value, unit, detail, warning, data, field, color }) {
  return (
    <section className="card vital">
      <div className="card-head">
        <h2>{title}</h2>
        {warning && <span className="warning">⚠ {warning}</span>}
      </div>
      <div className="vital-value">{value == null ? '–' : Math.round(value)}<small>{unit}</small></div>
      <p>{detail}</p>
      {data.length > 0 && (
        <LineChart title={title} data={data} unit={unit} max={100} series={[{ key: field, label: title, color }]} />
      )}
    </section>
  )
}

function Gauge({ title, percent, detail, warning }) {
  return (
    <section className="card gauge">
      <div className="card-head">
        <h2>{title}</h2>
        {warning && <span className="warning">⚠ {warning}</span>}
        <b>{Math.round(percent)}%</b>
      </div>
      <div className="blocks" role="meter" aria-label={title} aria-valuemin="0" aria-valuemax="100"
        aria-valuenow={Math.round(percent)}>
        <div style={{ width: `${percent}%` }} />
      </div>
      <p>{detail}</p>
    </section>
  )
}

function Vpn({ vpn }) {
  const count = vpn?.connections.filter((c) => c.connected).length
  return (
    <section className="card vpn">
      <div className="card-head"><h2>VPN</h2></div>
      <div className="headline">
        {!vpn ? 'Checking…' : count === 0 ? 'Not connected' : count === 1 ? 'Connected' : `${count} connected`}
      </div>
      {vpn && (
        <>
          <ul>
            {vpn.connections.map((c) => (
              <li key={c.id} title={c.adapter} className={c.connected ? 'on' : ''}>
                <span className="dot" aria-hidden="true" />
                <span>
                  <b>{c.name}</b>
                  {c.connected ? 'Connected' : 'Disconnected'}
                  {c.since && ` at ${new Date(c.since * 1000).toLocaleTimeString()}`}
                </span>
              </li>
            ))}
          </ul>
          <p>
            {!vpn.internet_via ? 'No internet route found.'
              : vpn.routes_internet ? `General internet traffic goes through ${vpn.internet_via}.`
              : count ? `Split tunnel: general internet traffic goes directly over ${vpn.internet_via}.`
              : `Internet traffic goes over ${vpn.internet_via}.`}
          </p>
        </>
      )}
    </section>
  )
}

const TRAFFIC = [
  { key: 'down_mbps', label: 'Receiving', color: 'var(--blue)' },
  { key: 'up_mbps', label: 'Sending', color: 'var(--orange)' },
]

function Network({ history, offline }) {
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  async function run() {
    setRunning(true)
    setError(null)
    setResult(null)
    try {
      const response = await fetch('/api/speedtest', { method: 'POST', headers: { 'X-Laptop-Monitor': '1' } })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail || 'The speed test failed')
      setResult(body)
      if (body.errors.length) setError(body.errors.join('. '))
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(false)
    }
  }

  const figures = [
    ['Download', result?.download_mbps, 'Mbps'],
    ['Upload', result?.upload_mbps, 'Mbps'],
    ['Latency', result?.latency_ms, 'ms'],
  ]
  return (
    <section className="card network">
      <div className="card-head">
        <h2>Internet speed</h2>
        <button onClick={run} disabled={running || offline}>{running ? 'Testing…' : 'Run speed test'}</button>
      </div>
      <dl className="figures">
        {figures.map(([label, value, unit]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd className={value == null ? 'empty' : ''}>{value ?? '–'}<small>{unit}</small></dd>
          </div>
        ))}
      </dl>
      <p role="status" className={error ? 'error' : ''}>
        {error ? error
          : running ? 'Takes about 10 seconds.'
          : result ? `Tested at ${new Date(result.finished_at * 1000).toLocaleTimeString()} via Cloudflare.${
            result.download_server === 'Cloudflare' ? '' :
              ` Download used ${result.download_server} because Cloudflare limits frequent tests, so it may read low.`}`
          : 'Uses real data: a fast connection can transfer several hundred MB.'}
      </p>
      <div className="card-head traffic-head">
        <div>
          <h2>Live traffic</h2>
          <p>Data your laptop is downloading (receiving) and uploading (sending) right now</p>
        </div>
        <div className="legend">
          {TRAFFIC.map((s) => (
            <span key={s.key}>
              <i className="key" style={{ background: s.color }} />
              {s.label} <b>{history.length ? history.at(-1)[s.key].toFixed(1) : '–'} Mbps</b>
            </span>
          ))}
        </div>
      </div>
      <LineChart title="Live traffic" data={history} unit="Mbps" digits={1} series={TRAFFIC} />
    </section>
  )
}

const memorySize = (bytes) => (bytes >= 1024 ** 3 ? `${gb(bytes)} GB` : `${Math.round(bytes / 1024 ** 2)} MB`)

function TopApps({ apps }) {
  const lists = [
    ['Most CPU', apps?.cpu, (app) => `${app.percent.toFixed(1)}%`],
    ['Most memory', apps?.memory, (app) => memorySize(app.bytes)],
  ]
  return (
    <section className="card apps">
      <h2>Top apps</h2>
      <div className="app-lists">
        {lists.map(([title, list, format]) => (
          <table key={title}>
            <caption>{title}</caption>
            <tbody>
              {list ? list.map((app) => (
                <tr key={app.name}><th scope="row">{app.name}</th><td>{format(app)}</td></tr>
              )) : <tr><th scope="row">Checking…</th></tr>}
            </tbody>
          </table>
        ))}
      </div>
    </section>
  )
}

function Activity({ items }) {
  return (
    <section className="card activity">
      <h2>Recent activity</h2>
      {items.length === 0 && <p>VPN and internet changes will be listed here.</p>}
      <ul>
        {items.map((item) => (
          <li key={`${item.time} ${item.text}`}>
            <span className={item.good ? 'dot good' : 'dot bad'} aria-hidden="true" />
            <span>{item.text}</span>
            <time>{new Date(item.time * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</time>
          </li>
        ))}
      </ul>
    </section>
  )
}

// General guide for laptops, whose processors slow themselves down near 100 °C.
function heatWarning(celsius) {
  if (celsius >= 95) return 'Very hot'
  if (celsius >= 80) return 'Hot'
  return null
}

function Dashboard({ status, offline }) {
  const { memory, battery, disks, history, vpn } = status
  const temperatures = history.filter((h) => h.temperature != null)
  const celsius = temperatures.at(-1)?.temperature
  const averageCpu = history.reduce((sum, h) => sum + h.cpu, 0) / (history.length || 1)

  return (
    <div className={offline ? 'grid stale' : 'grid'}>
      <Vital title="CPU" value={history.at(-1)?.cpu} unit="%" data={history} field="cpu" color="var(--blue)"
        detail={`${status.cpu_cores} logical cores, average ${Math.round(averageCpu)}%`} />
      <Vital title="Memory" value={memory.percent} unit="%" data={history} field="memory" color="var(--aqua)"
        detail={`${gb(memory.used)} of ${gb(memory.total)} GB`} warning={memory.percent >= 90 && 'Almost full'} />
      <Vital title="Temperature" value={celsius} unit="°C" data={temperatures} field="temperature" color="var(--orange)"
        warning={heatWarning(celsius)}
        detail={celsius == null ? 'Not reported by this computer'
          : `Peak ${Math.round(Math.max(...temperatures.map((t) => t.temperature)))} °C in the last 2 minutes`} />
      <Network history={history} offline={offline} />
      <Vpn vpn={vpn} />
      <Devices devices={status.devices} wifiConnected={status.wifi_connected} />
      <TopApps apps={status.apps} />
      <Activity items={status.activity} />
      <div className="gauges">
        {disks.map((d) => (
          <Gauge key={d.name} title={`Storage ${d.name}`} percent={d.percent} warning={d.percent >= 90 && 'Almost full'}
            detail={`${gb(d.used)} of ${gb(d.total)} GB used, ${gb(d.total - d.used)} GB free`} />
        ))}
        {battery && (
          <Gauge title="Battery" percent={battery.percent} detail={battery.charging ? 'Plugged in' : 'On battery'}
            warning={battery.percent <= 15 && !battery.charging && 'Low'} />
        )}
      </div>
    </div>
  )
}

export default function App() {
  const { status, offline } = useStatus()
  return (
    <main>
      <header>
        <img src={offline ? logoOffline : logo} alt="" width="48" height="48" />
        <div>
          <h1>Laptop Monitor</h1>
          {status && <p>{status.hostname}, up {uptime(status.uptime_seconds)}</p>}
        </div>
        <AppStatus offline={offline} />
      </header>
      {offline && (
        <p className="notice">
          The app is not running{status && ', so these are the last values it reported'}. To start it, double-click
          Laptop Monitor on your desktop or press Ctrl+Alt+M. This page reconnects by itself.
        </p>
      )}
      {status ? <Dashboard status={status} offline={offline} /> : !offline && <p>Loading…</p>}
    </main>
  )
}
