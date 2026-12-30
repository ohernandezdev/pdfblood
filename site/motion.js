'use strict'

// A clock for the race runs from navigation. The other clocks only run
// while their scenes are on screen. They never move the viewport.
const all = selector => [...document.querySelectorAll(selector)]
const reduced = matchMedia('(prefers-reduced-motion: reduce)')
const motion = select('#motion')
const scenes = all('.scene')
const visible = new Set()
const clocks = new Map()
const clamp = x => Math.min(1, Math.max(0, x))
const ease = x => 1 - (1 - clamp(x)) ** 3
const paper = '#f5f2ea'
const red = '#b80f14'
const bright = '#ed4541'
const dark = '#1a0d0d'
let paused = false
let frame = 0
let lastFrame = 0
let raceStart = 0
let ink
let lost = false
let still = true

// A small sheet with a turned corner, in the coordinates of the canvas.
function sheet(c,x,y,w,h,color,fold = .21) {
  const corner = w * fold
  c.fillStyle = color
  c.beginPath()
  c.moveTo(x,y)
  c.lineTo(x+w-corner,y)
  c.lineTo(x+w,y+corner)
  c.lineTo(x+w,y+h)
  c.lineTo(x,y+h)
  c.closePath()
  c.fill()
  c.fillStyle = 'rgba(25,6,6,.25)'
  c.beginPath()
  c.moveTo(x+w-corner,y)
  c.lineTo(x+w-corner,y+corner)
  c.lineTo(x+w,y+corner)
  c.fill()
}

const lanes = all('.lane').map((lane,i) => ({
  seconds: Number(lane.dataset.seconds),
  finish: lane.dataset.seconds,
  count: lane.querySelector('strong'),
  watch: lane.querySelector('small'),
  rail: all('#rail b')[i],
  clock: all('#rail small')[i],
  row: all('#rail a span')[i],
  c: lane.querySelector('canvas').getContext('2d'),
  painted: -1
}))
function drawRace(elapsed, full) {
  for (const [i,lane] of lanes.entries()) {
    const n = Math.floor(364 * clamp(elapsed / lane.seconds))
    const done = elapsed >= lane.seconds
    // Do not round up to a finish before the last page arrives.
    const stamp = (done ? lane.finish : (Math.floor(elapsed * 100) / 100).toFixed(2)) + ' s'
    if (lane.clock.textContent !== stamp) {
      lane.clock.textContent = stamp
      lane.row.classList.toggle('running', !done)
    }
    if (full && lane.watch.textContent !== stamp) lane.watch.textContent = stamp
    if (lane.rail.textContent !== String(n)) lane.rail.textContent = n
    if (!full || n === lane.painted) continue
    lane.count.textContent = n
    // 52 columns of seven sheets. Repaint only the pages that changed.
    const reset = lane.painted < 0 || lane.painted > n
    for (let j = reset ? 0 : lane.painted; j < (reset ? 364 : n); j++) {
      const x = Math.floor(j/7)*17.7 + 4
      const y = j%7 * 13
      lane.c.clearRect(x-1,y,11,12)
      sheet(lane.c,x,y,8,11,j<n ? (i ? paper : bright) : '#62403b',.32)
    }
    lane.painted = n
  }
  if (!full) return
  const label = select('#elapsed')
  const description = still || paused ? 'Finish times vs pdfblood (1×), before rounding.'
    : elapsed >= 51 ? 'All done. The first PDF was ready after 0.40 s.'
    : 'Real-time replay · ' + Math.floor(elapsed) + ' s. PyMuPDF4LLM is on page ' +
      Math.max(1, lanes[3].painted) + ' of 364.'
  if (label.textContent !== description) label.textContent = description
}
select('#restart').onclick = () => {
  raceStart = performance.now()
  if (paused) motion.click()
}

// Keep the actual sample string intact. Every letter has one destination
// in the typeset output and leaves one of the two liquid streams.
function typeset(container, text) {
  container.replaceChildren()
  const chars = []
  let target = container
  for (const char of text) {
    if (char === '(' && target === container) {
      target = document.createElement('span')
      target.className = 'destination'
      container.append(target)
    }
    if (/\s/.test(char)) { target.append(char); continue }
    const span = document.createElement('span')
    if ('#|[]()'.includes(char)) span.className = 'punct'
    span.textContent = char
    target.append(span)
    chars.push(span)
    if (char === ')') target = container
  }
  return { container, chars, measured: false, resting: false }
}
const intro = select('.art .letters')
const opening = typeset(intro, intro.textContent)
let privatePage
function bleed(copy, seconds, drops) {
  const page = copy.container.previousElementSibling
  const demo = copy === privatePage
  const cycle = demo ? seconds : seconds % 8
  const returning = !demo && cycle>7.23
  const resting = still || paused || (cycle >= 2.85 && !returning)
  // The weight of the ink draws the paper down, then it springs back as
  // the type is released. The wordmark and controls stay put.
  const windup = returning ? 1-ease((8-cycle)/.77) : 1-ease((cycle-.67)/.86)
  const pull = resting ? 0 : windup
  const zoom = 1+pull*(demo ? .12 : .3)
  page.style.transform = pull ? `translateY(${pull*31}%) scale(${zoom})` : ''
  const source = page.getBoundingClientRect()
  const rect = copy.container.getBoundingClientRect()
  const gap = rect.top-source.bottom
  const radius = Math.max(5,source.width*.043)
  for (let i=0; i<2; i++) {
    const x = source.left + source.width * (i ? .717 : .334)
    const y = source.bottom - (demo ? 0 : source.height * (i ? .075 : .04))
    const f = ((seconds + i*.47) % 1.65) / 1.65
    const stretch = .18 + .6 * f
    const r = radius * (i ? .86 : 1)
    // A pendant neck thins as gravity pulls the drop free.
    const fall = Math.pow(f,4)*(42+source.height*.04)
    const load = !resting && !returning ? Math.sin(clamp(cycle/1.49)*Math.PI) : 0
    const length = load*r*(i ? 2 : 3.5)
    drops.push([x,y-r*.5,r*.88,0],[x,y+r*stretch,r*.75,.04])
    drops.push([x,y+r*stretch+fall*.45+length*.45,r*(.57*clamp(3-f*3.35)+load*.74),.12])
    drops.push([x,y+r*stretch+fall+length,r*((.42+.65*f)*clamp((1-f)*12)+load*.98),.28])
  }
  if (copy.resting && resting) return
  if (!copy.measured) {
    copy.chars.forEach(span => { span.style.transform = '' })
    copy.positions = copy.chars.map(span => {
      const point = span.getBoundingClientRect()
      return [point.left-rect.left,point.top-rect.top]
    })
    copy.measured = true
  }
  copy.chars.forEach((span,i) => {
    const order = i/copy.chars.length
    const start = .99 + 1.08*order + .087*Math.sin(i*12.7)
    const f = resting ? 1 : returning ? clamp((7.83-cycle-order*.28)/.31) : clamp((cycle-start)/.66)
    if (f === 1) {
      if (span.style.transform) span.removeAttribute('style')
      return
    }
    const [left,top] = copy.positions[i]
    const dx = source.left-rect.left+source.width*(i%2 ? .717 : .334)-left
    const dy = -gap-top+6
    const arc = Math.sin(f*Math.PI)
    const x = dx*(1-ease(f)) + arc*Math.sin(i*.32)*15
    const y = dy*(1-f*f)*(1-f) + arc*11
    const rotation = (1-f)*Math.sin(i*4.2)*94
    span.style.transform = `translate(${x}px,${y}px) rotate(${rotation}deg) scale(${Math.min(1,f*3)})`
    span.style.color = f < .74 ? bright : ''
  })
  copy.resting = resting
}
document.addEventListener('document-read', ({ detail: data }) => {
  const preview = data.preview
  const canvas = select('#print canvas')
  const c = canvas.getContext('2d')
  canvas.width = preview?.width || 480
  canvas.height = preview?.height || 600
  canvas.style.aspectRatio = canvas.width + ' / ' + canvas.height
  if (preview) {
    c.drawImage(preview,0,0)
    preview.close()
  } else {
    sheet(c,0,0,canvas.width,canvas.height,paper)
    c.font = 'bold 100px serif'
    c.fillStyle = dark
    c.fillText('PDF',100,300)
  }
  c.fillStyle = red
  c.fillRect(0,canvas.height-20,canvas.width,20)
  const text = data.excerpt || 'No text on this page.'
  privatePage = typeset(select('#print .letters'),Array.from(text).slice(0,260).join(''))
  clocks.set('try',0)
  if (still || paused) bleed(privatePage,3,[])
})

// The capacity of a tank is its area, independent of the fill animation.
const tanks = all('.vessel').map(el => ({
  fill: el.querySelector('i span'),
  label: el.querySelector('strong'),
  mb: Number.parseInt(el.querySelector('strong').textContent.replace(',',''))
}))
function memory(t) {
  tanks.forEach(({ fill, label, mb },i) => {
    const p = clamp((t-i*.4)/(1+i*.36))
    const rise = (1-p)**1.55
    fill.style.transform = `translateY(${100*rise}%) skewY(${(1-p)*Math.sin(t*7+i)*16}deg)`
    // The circular segment below the meniscus, not just its height.
    const theta = Math.acos(2*rise - 1)
    const amount = mb*(theta - Math.sin(theta)*Math.cos(theta))/Math.PI
    const text = Math.round(amount).toLocaleString('en-US') + ' MB'
    if (label.textContent !== text) label.textContent = text
  })
}
const walls = all('.wall').map(el => ({
  c: el.querySelector('canvas').getContext('2d'),
  exact: Number(el.dataset.exact),
  painted: -1
}))
function tables(t) {
  for (const wall of walls) {
    const p = Math.min(wall.exact,Math.max(0,(t-.25)*wall.exact/2.9))
    if (wall.painted === p) continue
    wall.painted = p
    const value = wall.c.canvas.parentElement.querySelector('strong')
    const percent = Math.round(Math.floor(p) * 100 / 97) + '%'
    if (value.textContent !== percent) value.textContent = percent
    const c = wall.c
    c.clearRect(0,0,720,420)
    for (let j=0;j<97;j++) {
      const flip = clamp((p-j)*.36)
      const done = p === wall.exact ? j < p : flip > .5
      const width = 40 * (p === wall.exact ? 1 : Math.abs(Math.cos(flip*Math.PI)))
      const x = j%14*52+(40-width)/2
      const y = Math.floor(j/14)*61
      sheet(c,x,y,width,52,done ? bright : paper)
      c.fillStyle = done ? '#870e12' : '#b8a999'
      for (let k=0;k<4;k++) c.fillRect(x+width*.15,y+14+k*7,width*(k===3?.43:.7),3)
    }
  }
}

// The decimal point is the drop. It snaps the digits apart when it lands.
const decimal = select('.size i')
const digits = all('.size span')
function fileDrop(t,drops) {
  const box = decimal.getBoundingClientRect()
  const r = box.height*.078
  const x = box.left + box.width*.56
  const target = box.bottom - box.height*.24
  const f = clamp((t-.3)/1.15)
  const impact = clamp((t-1.45)/1.2)
  const recoil = Math.sin(impact*Math.PI*3)*Math.pow(1-impact,2)
  const y = target - (1-f*f)*box.height*1.15 - Math.max(0,recoil)*r
  const size = r*(1+.47*(1-f)+recoil*.35)
  drops.push([x,y,size,.15])
  if (f<1) drops.push([x,y-r*(1+f),size*.55*(1-f*f),.25])
  digits.forEach((digit,i) => {
    digit.style.transform = 'translateX('+((i?1:-1)*r*recoil*.8)+'px)'
  })
}

// Two small stacks form one block, divide or turn about their centre.
function pages(c,kind,p) {
  const w = c.canvas.width, h = c.canvas.height
  c.clearRect(0,0,w,h)
  c.save()
  c.translate(w*.5,h*.5)
  c.scale(w/300,w/300)
  for (let j=0;j<2;j++) {
    if (kind===2 && !j) continue
    const side = j ? 1 : -1
    const apart = kind===0 ? 1-p : kind===1 ? p : 0
    const lift = Math.sin(p*Math.PI)
    c.save()
    c.translate(side*(apart*58+4),side*(4+lift*9))
    c.rotate(kind===2 ? p*Math.PI/2 : side*(apart*.12+lift*.19))
    for (let leaf=4;leaf>=0;leaf--) {
      c.save()
      c.translate(leaf*1.5,leaf*1.4)
      c.rotate(side*leaf*lift*.055)
      sheet(c,-42,-53,84,108,leaf%2 ? '#967e70' : '#d9cfbb')
      sheet(c,-41,-52,82,106,j ? '#fffefa' : '#f1eadc')
      c.restore()
    }
    c.fillStyle = j ? red : dark
    c.fillRect(-28,-37,38,10)
    for(let i=0;i<5;i++) c.fillRect(-28,-16+i*7,i===4?30:54,2)
    for(let i=0;i<7;i++) c.fillRect(-28+i*8,38-(i%3)*5,6,5+(i%3)*5)
    c.restore()
  }
  c.restore()
}
const edits = all('.edit > div').map((el,i) => ({
  c: el.querySelector('canvas').getContext('2d'),
  seconds: Number(el.dataset.ms)/1000,
  label: el.querySelector('b'),
  kind: Math.floor(i/2)
}))
function editRace(t) {
  const turn = paused ? 1.5 : t % 9
  const slow = turn >= 2.4
  const elapsed = (turn - (slow ? 3 : .65)) / (slow ? 10 : 1)
  for (const item of edits) {
    const p = still ? 1 : clamp(elapsed/item.seconds)
    if (item.done === p) continue
    item.done = p
    pages(item.c,item.kind,p)
    item.label.textContent = Math.round(1000*item.seconds*p) + ' ms'
  }
  const label = still || paused ? 'Time for each edit.' : slow ? 'Ten times slower' : 'Real time'
  if (select('#speed').textContent !== label) select('#speed').textContent = label
}
select('#editReplay').onclick = () => {
  clocks.set('edits',0)
  if (paused) motion.click()
}

const commands = all('#choices button')
const panels = all('#panes > div')
const action = select('#action').getContext('2d')
const invoice = select('.stage img')
const lines = panels.map(el => el.querySelector('code').textContent)
let chosen = -1
let showing = -1
function command(index,t) {
  if (showing !== index) {
    invoice.hidden = index !== 10
    action.canvas.hidden = !invoice.hidden
    showing = index
    panels.forEach((pane,i) => {
      pane.hidden = i !== index
      commands[i].setAttribute('aria-pressed', i === index)
    })
  }
  const panel = panels[index]
  const code = panel.querySelector('code')
  const typed = lines[index].slice(0,Math.floor(t*28))
  if (typed !== code.textContent) code.textContent = typed
  const p = ease((t-lines[index].length/28)/.6)
  code.classList.toggle('typing',typed.length < lines[index].length)
  panel.lastElementChild.style.visibility = p === 1 ? '' : 'hidden'
  if (!invoice.hidden) {
    invoice.style.clipPath = 'inset(0 0 ' + (1-p)*100 + '%)'
    return
  }
  if (index>=2 && index<=4) return pages(action,index-2,p)
  const c = action
  c.clearRect(0,0,570,450)
  c.save()
  c.translate(285,225)
  if (index === 5) {
    sheet(c,-175+210*p,-100,140,200,paper)
    sheet(c,35-210*p,-100,140,200,bright)
  } else {
    sheet(c,-130,-170,260,340,paper)
    c.fillStyle = dark
    c.font = 'bold 32px sans-serif'
    c.fillText(index===8?'Ink':'Print order',-100,-100)
    for (let j=0;j<6;j++) {
      c.fillStyle = (index===0 && j<t*3 || j===4 && index===7 && p) ? red : '#ae9f8b'
      c.fillRect(-100,-68+j*22,j===5?105:200,6)
    }
    if (index===1) {
      c.strokeStyle = red
      c.lineWidth = 3
      for(let j=0;j<=3;j++) c.strokeRect(-108+j*54,-80,54,p*134)
    } else if (index===6) {
      c.fillStyle = red
      c.fillRect(20+p*50,70-p*45,84+p*75,70+p*55)
    } else if(index===8){
      c.fillStyle = red
      c.fillText('Red'.slice(0,Math.round(p*3)),-100,122)
    } else if(index===9){
      c.fillStyle = red
      c.fillRect(-152,-160+p*308,304,6)
    }
  }
  c.restore()
}
commands.forEach((button,index) => {
  button.onclick = () => {
    chosen = index
    select('#panes').setAttribute('aria-live','polite')
    command(index,10)
  }
})
// Keep the panel stable while someone reads, selects or scrolls its output.
function takeOver() {
  chosen = Math.max(0,showing)
  command(chosen,10)
}
select('#panes').addEventListener('focusin',takeOver)
select('#panes').addEventListener('pointerdown',takeOver)

const render = {
  opening: (t,drops) => bleed(opening,t,drops),
  memory,
  accuracy: tables,
  binary: fileDrop,
  edits: editRace,
  make: createPress(invoice),
  commands: t => {
    if (chosen >= 0) return
    const fixed = still || paused
    command(fixed ? Math.max(0,showing) : Math.floor(t/5)%commands.length, fixed ? 10 : t%5)
  },
  try: (t,drops) => { if (privatePage && !select('#reader').hidden) bleed(privatePage,t,drops) }
}
// The meniscus moves between the actual data marks in the viewport.
// The route is measured again after reflow, including when a file opens.
const route = [
  ['.art .origin', .72, .92],
  ['#tools .pick', 1, .5],
  ['.lane canvas', 1, .5],
  ['.vessel i', .5, .5],
  ['.wall canvas', 0, 0],
  ['.size i', .56, .76],
  ['.edit canvas', .5, .5],
  ['#typesetter', .5, .72],
  ['#action', .5, .5],
  ['#directions', .5, .5],
  ['footer img', .35, .9]
].map(([selector,x,y]) => ({ el: select(selector), x, y }))
let stream = []
let routeDirty = true
let lastScroll = 0
addEventListener('scroll', () => { lastScroll = performance.now() }, { passive: true })
new ResizeObserver(() => { routeDirty = true }).observe(document.body)
function trace(drops,time,delta) {
  if (!stream.length && time-lastScroll>650) return
  if (routeDirty) {
    for (const point of route) {
      const box = point.el.getBoundingClientRect()
      point.left = box.left + box.width*point.x
      point.top = box.top + scrollY + box.height*point.y
    }
    routeDirty = false
  }
  const position = scrollY+innerHeight*.54
  let next = route.findIndex(point=>point.top>position)
  if (next<0) next=route.length-1
  if (next===0) next=1
  const from = route[next-1], to = route[next]
  const p = clamp((position-from.top)/Math.max(1,to.top-from.top))
  const f = p*p*(3-2*p)
  const mix = (a,b) => a+(b-a)*f
  const arc = Math.sin(Math.PI*p)
  const x = mix(from.left,to.left) + (innerWidth*.94-mix(from.left,to.left))*arc
  const y = mix(from.top,to.top)-scrollY
  const r = Math.min(20,innerWidth*.022)*arc*arc*clamp(1-(time-lastScroll)/650)
  if (r<1 || y>innerHeight || y<0 || scrollY<10) {
    stream=[]
    return
  }
  const previous = stream[0] || {x,y}
  const rate = 1-Math.exp(-delta*19)
  stream.unshift({x:previous.x+(x-previous.x)*rate,y:previous.y+(y-previous.y)*rate})
  stream.length = Math.min(5,stream.length)
  stream.forEach((point,i) => {
    const radius = r*(1-i*.17)
    drops.push([point.x,point.y-i*radius*.75+Math.sin(time/460)*2,radius,.52])
  })
}
function tick(time) {
  const delta = lastFrame ? (time-lastFrame)/1000 : 0
  lastFrame = time
  const drops = []
  drawRace(Math.max(0,time-raceStart)/1000,visible.has('proof'))
  for (const id of visible) {
    const t = (clocks.get(id) || 0)+delta
    clocks.set(id,t)
    if (render[id]) render[id](t,drops)
  }
  trace(drops,time,delta)
  ink(drops.slice(0,16),time)
  frame = requestAnimationFrame(tick)
}
const observer = new IntersectionObserver(entries => {
  for (const entry of entries) {
    const id = entry.target.id
    if (entry.isIntersecting && entry.intersectionRatio >= .18) visible.add(id)
    else {
      visible.delete(id)
      if (!entry.isIntersecting && id !== 'try') clocks.delete(id)
    }
  }
  playback()
}, { threshold: [0,.18] })
scenes.forEach(scene => observer.observe(scene))
function playback() {
  const running = !still && !paused && !document.hidden && visible.size
  select('.art').classList.toggle('running',Boolean(running && visible.has('opening')))
  if (running && !frame) {
    lastFrame = 0
    frame = requestAnimationFrame(tick)
  } else if (!running && frame) {
    cancelAnimationFrame(frame)
    frame = 0
  }
}
function preferences() {
  if (!reduced.matches && !ink && !lost) ink = inkSurface(select('#liquid'))
  still = reduced.matches || !ink
  document.body.classList.toggle('live',!still && !paused)
  motion.hidden = select('#restart').hidden = select('#editReplay').hidden = select('#reprint').hidden = still
  select('#liquid').hidden = still || paused
  if (still || paused) {
    drawRace(51,true)
    for (const draw of Object.values(render)) draw(99,[])
    select('#proof details').open = true
  }
  playback()
}
motion.onclick = () => {
  paused = !paused
  if (paused) {
    for (const draw of Object.values(render)) draw(99,[])
    drawRace(51,true)
  }
  select('#liquid').hidden = paused
  document.body.classList.toggle('live', !paused && !still)
  motion.classList.toggle('play',paused)
  motion.setAttribute('aria-label',paused?'Play animation':'Pause animation')
  playback()
}
function measure() {
  routeDirty = true
  opening.measured = false
  if (privatePage) privatePage.measured = false
}
addEventListener('resize',measure)
document.addEventListener('direction-change',measure)
document.fonts.ready.then(measure)
document.addEventListener('visibilitychange',playback)
reduced.addEventListener('change',preferences)
select('#liquid').addEventListener('webglcontextlost', () => {
  ink = null
  lost = true
  preferences()
})
preferences()
document.addEventListener('clear-document', () => {
  privatePage = null
  select('#print .letters').replaceChildren()
  select('#print canvas').width = 0
})
select('#reprint').onclick = () => {
  clocks.set('make',0)
  if (paused) motion.click()
}
select('#editInvoice').onclick = () => select('[aria-controls="writer"]').click()
