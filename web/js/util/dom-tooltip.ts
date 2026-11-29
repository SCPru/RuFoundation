import { hintInteraction, onDetach } from './hint-interaction'
import { describeWith } from './description'
import { placeTooltip, trackPosition } from './tooltip-position'

interface Binding {
  update(text: string): void
  dispose(): void
}
const bindings = new WeakMap<HTMLElement, Binding>()
const selector = '[data-tooltip], [title]'

// An empty attribute suppresses the browser bubble but still lets authors
// remove the title or write title="" to clear it. Observe only converted
// titles, starting AFTER our own write so it cannot be mistaken for a reset.
const titles = new WeakMap<HTMLElement, { text: string; observer: MutationObserver }>()
function forgetTitle(node: HTMLElement) {
  titles.get(node)?.observer.disconnect()
  titles.delete(node)
}
function readTitle(node: HTMLElement) {
  const saved = titles.get(node)
  if (saved?.observer.takeRecords().length) forgetTitle(node)
  return titles.get(node)?.text ?? node.title
}
function suppressTitle(node: HTMLElement) {
  if (!node.title) return
  const text = node.title
  forgetTitle(node)
  node.title = ''
  const observer = new MutationObserver(() => {
    forgetTitle(node)
    syncTooltip(node)
  })
  titles.set(node, { text, observer })
  observer.observe(node, { attributeFilter: ['title'] })
}

function bind(node: HTMLElement): Binding {
  const listeners = new AbortController()
  let surface: HTMLElement | undefined
  let surfaceListeners: AbortController | undefined
  let stopPosition: (() => void) | undefined
  let stopDescription: (() => void) | undefined
  let label: string | null = null
  let addedTabIndex = false
  let text = ''
  const interaction = hintInteraction(() => {
    surface = document.createElement('div')
    surface.className = 'w-tooltip'
    surface.role = 'tooltip'
    surface.textContent = text
    if (node.getAttribute('aria-label') !== text) stopDescription = describeWith(node, surface)
    document.body.appendChild(surface)
    surfaceListeners = new AbortController()
    interaction.bind(surface, surfaceListeners.signal)
    stopPosition = trackPosition(node, surface)
  }, () => {
    stopPosition?.()
    stopPosition = undefined
    stopDescription?.()
    stopDescription = undefined
    surfaceListeners?.abort()
    surface?.remove()
    surface = undefined
  })
  interaction.bind(node, listeners.signal)
  const binding: Binding = {
    update(value) {
      text = value
      if (label !== null && node.getAttribute('aria-label') !== label) label = null
      if (label !== null || !node.hasAttribute('aria-label')) {
        label = value
        if (node.getAttribute('aria-label') !== value) node.setAttribute('aria-label', value)
      }
      if (!node.matches('a[href],button,input,select,textarea,[tabindex],[contenteditable="true"]')) {
        node.tabIndex = 0
        addedTabIndex = true
      }
      if (surface && surface.textContent !== value) {
        surface.textContent = value
        placeTooltip(node, surface)
      }
    },
    dispose() {
      forget()
      interaction.dismiss()
      listeners.abort()
      if (label !== null && node.getAttribute('aria-label') === label) node.removeAttribute('aria-label')
      if (addedTabIndex && node.getAttribute('tabindex') === '0') node.removeAttribute('tabindex')
      const title = readTitle(node)
      forgetTitle(node)
      if (title && node.title !== title) node.title = title
      bindings.delete(node)
    },
  }
  const forget = onDetach(node, binding.dispose)
  bindings.set(node, binding)
  return binding
}

export function syncTooltip(node: HTMLElement) {
  const existing = bindings.get(node)
  const title = readTitle(node)
  const text = node.dataset.tooltip || title
  if (!node.isConnected || node.hasAttribute('data-tooltip-ignore') || !text.trim()) {
    existing?.dispose()
    return
  }
  const binding = existing || bind(node)
  suppressTitle(node)
  binding.update(text)
}

export function makeCustomTooltips(root: ParentNode = document.body) {
  if (root instanceof HTMLElement) syncTooltip(root)
  root.querySelectorAll(selector).forEach(node => {
    if (node instanceof HTMLElement) syncTooltip(node)
  })
}
