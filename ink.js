// Each drop contributes an inverse-square potential. A single isosurface
// gives the neck between two drops and its gradient gives the lit normal.
function inkSurface(canvas) {
  const gl = canvas.getContext('webgl', { alpha: true, antialias: false, depth: false })
  if (!gl) return null
  const program = gl.createProgram()
  function shader(kind, source) {
    const part = gl.createShader(kind)
    gl.shaderSource(part, source)
    gl.compileShader(part)
    gl.attachShader(program, part)
  }
  shader(gl.VERTEX_SHADER, `
    attribute vec2 position;
    void main() { gl_Position = vec4(position, 0., 1.); }
  `)
  shader(gl.FRAGMENT_SHADER, `
    precision highp float;
    uniform vec3 balls[16];
    uniform int count;
    uniform vec2 screen;
    void main() {
      vec2 p = vec2(gl_FragCoord.x, screen.y - gl_FragCoord.y) / screen.x;
      float field = 0.;
      vec2 slope = vec2(0.);
      for (int i=0; i<16; i++) {
        if (i>=count) break;
        vec2 d = p - balls[i].xy;
        float w = balls[i].z * balls[i].z / max(.01,dot(d,d));
        field += w;
        slope += d * w * w / balls[i].z;
      }
      float alpha = smoothstep(.91,1.08,field);
      if (alpha == 0.) discard;
      vec3 n = normalize(vec3(slope, sqrt(max(0.,field-1.)) * field));
      float diffuse = max(0.,dot(n,normalize(vec3(-.4,.75,.7))));
      float shine = max(0.,dot(n,normalize(vec3(-.45,-.58,.85))));
      vec3 ink = mix(vec3(.34,.012,.02),vec3(.92,.065,.09),diffuse);
      ink += .12 * pow(shine,6.) + .64 * pow(shine,72.);
      ink += vec3(.24,.026,.014)*pow(1.-n.z,3.);
      gl_FragColor = vec4(ink * alpha,alpha);
    }
  `)
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null
  gl.useProgram(program)
  const position = gl.getAttribLocation(program, 'position')
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 3,-1, -1,3]), gl.STATIC_DRAW)
  gl.enableVertexAttribArray(position)
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0)
  const balls = new Float32Array(16 * 3)
  const field = gl.getUniformLocation(program, 'balls[0]')
  const count = gl.getUniformLocation(program, 'count')
  const screen = gl.getUniformLocation(program, 'screen')
  let scale = 1
  let slow = 0
  let last = 0
  let mouseX = 0
  let mouseY = 0
  let dx = 0
  let dy = 0
  addEventListener('pointermove', e => {
    mouseX = e.clientX / innerWidth - .5
    mouseY = e.clientY / innerHeight - .5
  })
  return function paint(drops, time) {
    slow = time-last > 28 && time-last < 200 ? slow+1 : Math.max(0,slow-1)
    if (slow > 8) scale = .56
    last = time
    const width = Math.round(innerWidth * scale)
    const height = Math.round(innerHeight * scale)
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width
      canvas.height = height
      gl.viewport(0,0,width,height)
      gl.uniform2f(screen, scale, height)
    }
    gl.disable(gl.SCISSOR_TEST)
    gl.clear(gl.COLOR_BUFFER_BIT)
    if (!drops.length) return
    dx += (mouseX-dx)*.06
    dy += (mouseY-dy)*.06
    let l = innerWidth, r = 0, t = innerHeight, b = 0
    drops.forEach(([x,y,radius,follow=1], i) => {
      x += dx*25*follow
      y += dy*14*follow
      balls.set([x,y,Math.max(.1,radius)],i*3)
      l = Math.min(l,x-radius*2)
      r = Math.max(r,x+radius*2)
      t = Math.min(t,y-radius*2)
      b = Math.max(b,y+radius*2)
    })
    gl.enable(gl.SCISSOR_TEST)
    gl.scissor(Math.floor(l*scale),height-Math.ceil(b*scale),Math.ceil((r-l)*scale)+1,Math.ceil((b-t)*scale)+1)
    gl.uniform3fv(field, balls)
    gl.uniform1i(count, drops.length)
    gl.drawArrays(gl.TRIANGLES,0,3)
  }
}
