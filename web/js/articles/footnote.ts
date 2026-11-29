import { hintInteraction, onDetach } from '../util/hint-interaction'
import { describeWith } from '../util/description'

const bound = new WeakSet<HTMLElement>()
let dismissActive: (() => void) | undefined

export function makeFootnote(node: HTMLElement) {
  if (bound.has(node)) return
  bound.add(node)
  const controller = new AbortController()
  let close: (() => void) | undefined
  const interaction = hintInteraction(event => {
    const href = node.getAttribute('href')
    const target = href?.startsWith('#') && document.getElementById(href.slice(1))
    if (!target) {
      interaction.dismiss()
      return
    }
    dismissActive?.()
    dismissActive = interaction.dismiss
    const existing = document.getElementById('odialog-hovertips')
    const container = existing || document.createElement('div')
    if (!existing) {
      container.id = 'odialog-hovertips'
      Object.assign(container.style, { position: 'absolute', zIndex: '100', top: '0', width: '100%' })
      document.body.appendChild(container)
    }
    const surface = document.createElement('div')
    surface.className = 'hovertip w-footnote-hovertip'
    surface.role = 'tooltip'
    Object.assign(surface.style, { width: 'auto', backgroundColor: 'white', position: 'fixed', display: 'block', overflowY: 'auto', maxHeight: 'calc(100vh - 16px)' })
    surface.innerHTML =
      '<div class="content"><div class="footnote"><div class="f-heading"></div><div class="f-content"></div><div class="f-footer">(нажмите, чтобы перейти к сноскам)</div></div></div>'
    surface.querySelector('.f-heading')!.textContent = `Сноска ${(node.textContent ?? '').trim()}.`
    const copy = target.cloneNode(true) as HTMLElement
    copy.querySelector('a')?.remove()
    const text = document.createNodeIterator(copy, NodeFilter.SHOW_TEXT).nextNode()
    if (text) text.nodeValue = (text.nodeValue || '').replace(/^\.\s*/, '')
    surface.querySelector('.f-content')!.append(...Array.from(copy.childNodes))
    container.appendChild(surface)
    const undescribe = describeWith(node, surface)

    const position = (pointer?: MouseEvent) => {
      const anchor = node.getBoundingClientRect()
      const x = pointer?.clientX ?? (anchor.left + anchor.width / 2)
      const y = pointer?.clientY ?? anchor.bottom
      const maxWidth = document.getElementById('content-wrap')?.getBoundingClientRect().width ?? window.innerWidth
      surface.style.maxWidth = `min(100vw, ${maxWidth}px)`
      const { width, height } = surface.getBoundingClientRect()
      surface.style.left = `${Math.max(0, Math.min(x - width / 2 + 4, window.innerWidth - width))}px`
      const top = y + height + 8 > window.innerHeight && y - 8 > height ? y - height - 8 : y + 8
      surface.style.top = `${Math.max(0, Math.min(top, window.innerHeight - height))}px`
    }
    position(event instanceof MouseEvent ? event : undefined)
    const visible = new AbortController()
    const { signal } = visible
    interaction.bind(surface, signal)
    node.addEventListener('mousemove', position, { signal })
    window.addEventListener('resize', () => position(), { signal })
    window.addEventListener('scroll', e => {
      if (!(e.target instanceof Node && surface.contains(e.target))) position()
    }, { capture: true, signal })
    close = () => {
      visible.abort()
      undescribe()
      surface.remove()
      if (!existing && !container.childNodes.length) container.remove()
      dismissActive = undefined
    }
  }, () => {
    close?.()
    close = undefined
  })
  interaction.bind(node, controller.signal)
  // Follow the native fragment link; don't leave its preview over the target.
  node.addEventListener('click', interaction.dismiss, { signal: controller.signal })
  const forget = onDetach(node, () => {
    interaction.dismiss()
    forget()
    bound.delete(node)
    controller.abort()
  })
}
