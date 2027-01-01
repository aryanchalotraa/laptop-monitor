// 11x11 pixel art, drawn in the same style as the logo.
const ICONS = {
  wifi: ['', '  #######', ' #       #', '#  #####  #', '  #     #', '    ###', '   #   #', '', '     #', '', ''],
  bluetooth: ['     #', '     ##', '  #  # #', '   # #  #', '    ## #', '     ##', '    ## #', '   # #  #', '  #  # #', '     ##', '     #'],
  microphone: ['    ###', '    ###', '    ###', '  # ### #', '  # ### #', '  # ### #', '  #     #', '   #####', '     #', '     #', '   #####'],
  speakers: ['', '    #', '   ##   #', '####  #  #', '####   # #', '####   # #', '####   # #', '####  #  #', '   ##   #', '    #', ''],
}

function Icon({ name }) {
  const path = ICONS[name]
    .flatMap((row, y) => [...row].map((pixel, x) => (pixel === '#' ? `M${x} ${y}h1v1h-1z` : '')))
    .join('')
  return (
    <svg width="33" height="33" viewBox="0 0 11 11" shapeRendering="crispEdges" aria-hidden="true">
      <path d={path} fill="currentColor" />
    </svg>
  )
}

const STATES = {
  on: 'On',
  off: 'Off',
  disabled: 'Disabled',
  muted: 'Muted',
  blocked: 'Blocked',
  missing: 'Not found',
  unknown: 'Unknown',
}

function audioDetail(device) {
  if (device.state === 'missing') return 'No device is connected'
  if (device.state === 'blocked') return 'Turned off in Windows privacy settings'
  // Windows names look like "Microphone (USB Audio)"; the part in brackets is the useful one.
  const name = device.name?.match(/\((.+)\)$/)?.[1] ?? device.name ?? 'default device'
  return `${device.volume}% volume, ${name}`
}

export default function Devices({ devices, wifiConnected }) {
  if (!devices) return null
  const { wifi, bluetooth, microphone, speakers } = devices
  const items = [
    ['wifi', 'WiFi', wifi, wifi.state !== 'on' ? null : wifiConnected ? 'Connected to a network' : 'Not connected to a network'],
    ['bluetooth', 'Bluetooth', bluetooth, null],
    ['microphone', 'Microphone', microphone,
      microphone.used_by.length ? `In use by ${microphone.used_by.join(', ')}` : audioDetail(microphone)],
    ['speakers', 'Speakers', speakers, audioDetail(speakers)],
  ]
  return (
    <section className="card devices" aria-label="Devices">
      {items.map(([id, label, device, detail]) => (
        <div key={id} className={device.state === 'on' ? 'device on' : 'device'}>
          <Icon name={id} />
          <div>
            <h2>{label}<span>{STATES[device.state]}</span></h2>
            {detail && <p title={detail}>{detail}</p>}
          </div>
        </div>
      ))}
    </section>
  )
}
