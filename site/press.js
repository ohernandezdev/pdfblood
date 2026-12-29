// A slow close-up of the typesetting. The two clocks beside it run at
// benchmark speed, independently of the choreography on the sheet.
function createPress(invoice) {
  const c = select('#typesetter').getContext('2d')
  const ledger = select('#ledger').getContext('2d')
  const runs = all('.runs tbody tr').map(row => ({
    name: row.cells[0].textContent,
    invoice: Number(row.dataset.invoice),
    ledger: Number(row.dataset.ledger),
    time: row.cells[1],
    seconds: row.cells[2]
  }))
  // The invoice is the README print, at its original 758 × 1075.
  // Map each line of source to the span of paper it actually sets.
  const source = html.defaultValue.trim().split('\n')
  const rows = [
    [source[13].split('<p>')[0], 0, 192],
    [source[14], 192, 260],
    [source[15], 260, 270],
    [source[16], 270, 316],
    [source[17], 316, 362],
    [source[18], 362, 406],
    [source[19], 406, 451],
    [source[20], 451, 502],
    [source[21], 502, 1075]
  ]
  let last
  function typesetInvoice(t,drops) {
    if (!invoice.naturalWidth) return
    const progress = clamp((t-.55)/4.3)
    const step = progress * (rows.length+1.3)
    if (last === step) return
    last = step
    c.clearRect(0,0,1040,1180)
    const s = .82, left = (1040-758*s)/2, edge = 1075*s
    c.fillStyle = '#fff'
    c.fillRect(left,0,758*s,edge)
    c.font = '30px Plex, monospace'
    const box = c.canvas.getBoundingClientRect()
    const scale = Math.min(box.width/1040,box.height/1180)
    const x0 = box.left + (box.width-1040*scale)/2
    const y0 = box.top + (box.height-1180*scale)/2
    // Tug the two strands up through the bottom of the sheet.
    for (const side of [-1,1]) {
      const flow = Math.sin(Math.PI*progress)
      const x = 520 + side*144
      for (let k=0;k<4 && progress<1;k++) {
        const f = (t*2.7 + k/4)%1
        const wobble = Math.sin(f*5+t*4)*10
        drops.push([x0+(x+wobble)*scale,y0+(edge+68-145*f)*scale,
          (6+21*Math.sin(Math.PI*f)**2)*scale*flow,.13])
      }
    }
    const feed = progress === 1 ? 0 : step
    rows.forEach(([line,top,bottom],i) => {
      const across = ease((step-i-1.08)/.95)
      const height = bottom-top
      if (across > 0) {
        const width = 758*across
        c.drawImage(invoice,0,top,width,height,left,top*s,width*s,height*s)
      }
      const y = 949 + (i-feed)*40
      if (y>1172 || y<828) return
      let tag = false
      for (let j=0;j<line.length;j++) {
        const char = line[j]
        if (char === '<') tag = true
        const f = clamp((feed-i-j/line.length*.56)/.89)
        if (f<1 && char!==' ') {
          const start = 32+j*18
          const throat = 520+(j%2 ? 144 : -144)
          const x = start + (throat-start)*ease(f) + 10*Math.sin(f*7+j)*f
          c.fillStyle = tag || f>.15 ? '#ff6963' : paper
          c.fillText(char,x,y-75*f*f,18*(1-f*f))
        }
        if (char === '>') tag = false
      }
    })
    if (progress === 1) return
    // Unwind the strands into the red rule, table head and rows.
    for (let i=0;i<rows.length;i++) {
      const [line,top,bottom] = rows[i]
      for (let j=0;j<line.length;j++) {
        const f = (step-i-j/line.length*.56-.7)/.94
        if (f<=0 || f>=1 || line[j]===' ') continue
        const side = j%2 ? 1 : -1
        const arc = Math.sin(Math.PI*f)
        const x = 520 + side*144*(1-f) + (j/line.length-.5)*454*f + side*arc*68
        const y = edge + ((top+Math.min(36,bottom-top)*.7)*s-edge)*(1-(1-f)**1.5)
        c.save()
        c.translate(x,y)
        c.rotate(arc*side*(.4+Math.sin(j)))
        c.scale(.54+arc*.58,.56+arc*.6)
        c.fillStyle = red
        c.globalAlpha = clamp((1-f)*3)
        c.fillText(line[j],0,0)
        c.restore()
      }
    }
  }

  function stack(run,i,elapsed) {
    const n = Math.floor(265*clamp(elapsed/run.ledger))
    if (run.count === n) return
    run.count = n
    const x = i*370
    const color = i ? paper : '#ff6963'
    ledger.clearRect(x,0,360,264)
    ledger.fillStyle = paper
    ledger.font = '36px Space, sans-serif'
    ledger.fillText(run.name,x+6,246)
    ledger.fillStyle = color
    ledger.font = '58px Plex, monospace'
    ledger.fillText(n,x+168,141)
    // The thickness grows with the page count. Paint a contrasting
    // edge every five leaves so it remains visible at phone size.
    ledger.save()
    ledger.translate(x+78,161)
    ledger.scale(1,.42)
    ledger.rotate(-Math.PI/4)
    for (let k=0;k<n;k+=5) {
      const offset = k*.45
      ledger.fillStyle = k%10 ? '#75544b' : color
      ledger.fillRect(offset-55,-offset-55,110,110)
    }
    ledger.translate(n*.45,-n*.45)
    ledger.fillStyle = n ? color : '#513333'
    ledger.fillRect(-55,-55,110,110)
    ledger.fillStyle = dark
    if (n) for(let j=0;j<6;j++) ledger.fillRect(-38,-40+j*14,76,j?4:9)
    ledger.restore()
  }

  function race(t) {
    const ms = Math.round(t*1000)-1200
    runs.forEach((run,i) => {
      const time = Math.round(Math.min(run.invoice,Math.max(0,ms))) + ' ms'
      if (run.time.textContent !== time) run.time.textContent = time
      const elapsed = Math.max(0,ms-600)
      run.seconds.classList.toggle('running',elapsed < run.ledger)
      stack(run,i,elapsed)
    })
    const count = Math.floor(36*ease((t-.6)/3.4))
    const score = select('.matches strong')
    if (score.textContent !== String(count)) {
      score.textContent = count
      select('.matches b').textContent = Math.floor(count/2)
    }
  }
  invoice.addEventListener('load', () => typesetInvoice(99,[]))
  document.fonts.ready.then(() => {
    last = undefined
    runs.forEach(run => { run.count = undefined })
    if (still || paused) draw(99,[])
  })
  function draw(t,drops) {
    typesetInvoice(t,drops)
    race(t)
  }
  return draw
}
