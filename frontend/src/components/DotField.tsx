import { useEffect, useRef, useState } from 'react'
import { prefersReducedMotion } from '../motion'

/** A quiet background for the home page: visitors flow along as dots, and a few get caught.
    Three.js is loaded only here, after the page is on screen. It stops drawing when paused,
    scrolled away or in a hidden tab, and without WebGL there is simply no background. */
export default function DotField() {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [paused, setPaused] = useState(prefersReducedMotion)
  const pausedRef = useRef(paused)
  const [ready, setReady] = useState(false)
  useEffect(() => { pausedRef.current = paused }, [paused])

  useEffect(() => {
    const el = canvas.current!
    let stopped = false
    let cleanup = () => {}
    void import('three').then((THREE) => {
      if (stopped) return
      let renderer: InstanceType<typeof THREE.WebGLRenderer>
      try {
        renderer = new THREE.WebGLRenderer({ canvas: el, antialias: true, alpha: true })
      } catch {
        return
      }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 100)
      camera.position.set(0, 1.4, 12)
      const count = 700
      const positions = new Float32Array(count * 3)
      const colours = new Float32Array(count * 3)
      const seeds = Array.from({ length: count }, () => ({
        t: Math.random(), a: Math.random() * Math.PI * 2, r: Math.random(),
        stuck: Math.random() < 0.14, v: 0.02 + Math.random() * 0.03,
      }))
      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
      geometry.setAttribute('color', new THREE.BufferAttribute(colours, 3))
      // Points are square unless given a round picture to wear.
      const disc = document.createElement('canvas')
      disc.width = disc.height = 64
      const pen = disc.getContext('2d')!
      pen.fillStyle = '#fff'
      pen.arc(32, 32, 30, 0, Math.PI * 2)
      pen.fill()
      const round = new THREE.CanvasTexture(disc)
      const material = new THREE.PointsMaterial({
        size: 0.14, map: round, vertexColors: true, transparent: true, opacity: 0.8, depthWrite: false,
      })
      const points = new THREE.Points(geometry, material)
      scene.add(points)
      const flowing = new THREE.Color('#5fd3ac')
      const caught = new THREE.Color('#ff8a65')

      let time = 9
      const draw = () => {
        seeds.forEach((s, i) => {
          let t = (s.t + time * s.v) % 1
          const stuck = s.stuck && t > 0.64
          if (stuck) t = 0.64 + Math.sin(time * 2 + s.a * 7) * 0.012
          const wide = stuck ? 0.45 + s.r * 0.4 : (3.4 * (1 - t) ** 1.6 + 0.3) * Math.sqrt(s.r)
          const turn = s.a + time * (stuck ? 0.8 : 0.12)
          positions.set([-9 + t * 18, Math.sin(turn) * wide - 0.6, Math.cos(turn) * wide], i * 3)
          const c = stuck ? caught : flowing
          const light = stuck ? 1 : 0.55 + t * 0.45
          colours.set([c.r * light, c.g * light, c.b * light], i * 3)
        })
        geometry.attributes.position.needsUpdate = true
        geometry.attributes.color.needsUpdate = true
        renderer.render(scene, camera)
      }

      const size = () => {
        const { clientWidth: w, clientHeight: h } = el
        if (!w || !h) return
        renderer.setSize(w, h, false)
        camera.aspect = w / h
        camera.updateProjectionMatrix()
        // On a narrow screen the page is tall: keep the stream up beside the headline.
        points.position.y = w < 860 ? 3 : 0
        draw()
      }
      const resize = new ResizeObserver(size)
      resize.observe(el)
      let visible = true
      const onScreen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting })
      onScreen.observe(el)

      let previous = performance.now()
      let frame = 0
      const loop = (now: number) => {
        if (!pausedRef.current && visible && !document.hidden) {
          time += Math.min((now - previous) / 1000, 0.05)
          draw()
        }
        previous = now
        frame = requestAnimationFrame(loop)
      }
      size()
      frame = requestAnimationFrame(loop)
      setReady(true)
      cleanup = () => {
        cancelAnimationFrame(frame)
        resize.disconnect()
        onScreen.disconnect()
        geometry.dispose()
        material.dispose()
        round.dispose()
        renderer.dispose()
      }
    })
    return () => { stopped = true; cleanup() }
  }, [])

  return (
    <>
      <canvas ref={canvas} aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 h-full w-full" />
      {ready && (
        <button type="button" onClick={() => setPaused((p) => !p)} aria-pressed={paused}
          className="absolute -bottom-6 right-0 rounded-full border border-slate-200 px-3 py-1 text-xs text-slate-500 hover:text-slate-800">
          {paused ? 'Play background' : 'Pause background'}
        </button>
      )}
    </>
  )
}
