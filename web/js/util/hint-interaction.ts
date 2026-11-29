// The page observer also sees removals outside React (pagination, innerHTML).
const cleanups = new WeakMap<Element, Set<() => void>>()

export function onDetach(node: Element, cleanup: () => void) {
  let callbacks = cleanups.get(node)
  if (!callbacks) cleanups.set(node, (callbacks = new Set()))
  callbacks.add(cleanup)
  return () => callbacks.delete(cleanup)
}

export function cleanupDetachedTree(node: Element) {
  if (node.isConnected) return // a move, not a removal
  cleanups.get(node)?.forEach(cleanup => cleanup())
  node.querySelectorAll('*').forEach(child => cleanups.get(child)?.forEach(cleanup => cleanup()))
}

// A pointer may cross the placement gap. Focus and touch are independent
// reasons to keep the hint open; expiry of one never cancels another.
export function hintInteraction(show: (event: Event) => void, hide: () => void) {
  let open = false
  const hovered = new Set<EventTarget>()
  const focused = new Set<EventTarget>()
  const targets = new Set<HTMLElement>()
  let anchor: HTMLElement | undefined
  let leaveTimer: number | undefined
  let touchTimer: number | undefined
  let forgetAnchor: (() => void) | undefined

  function dismiss() {
    window.clearTimeout(leaveTimer)
    window.clearTimeout(touchTimer)
    leaveTimer = touchTimer = undefined
    hovered.clear()
    focused.clear()
    anchor = undefined
    forgetAnchor?.()
    forgetAnchor = undefined
    document.removeEventListener('keydown', escape, true)
    if (open) {
      open = false
      hide()
    }
  }
  function escape(event: KeyboardEvent) {
    if (event.key === 'Escape') dismiss()
  }
  function maybeClose() {
    if (!hovered.size && !focused.size && touchTimer === undefined && leaveTimer === undefined) dismiss()
  }
  function start(node: HTMLElement, event: Event) {
    if (open) return
    open = true
    anchor = node
    forgetAnchor = onDetach(node, dismiss)
    document.addEventListener('keydown', escape, true)
    show(event)
  }
  function enter(node: HTMLElement, event: Event) {
    window.clearTimeout(leaveTimer)
    leaveTimer = undefined
    hovered.add(node)
    start(node, event)
  }
  function leave(node: HTMLElement) {
    if (!hovered.delete(node)) return
    window.clearTimeout(leaveTimer)
    leaveTimer = window.setTimeout(() => {
      leaveTimer = undefined
      maybeClose()
    }, 220)
  }
  function focus(node: HTMLElement, event: Event) {
    focused.add(node)
    start(node, event)
  }
  function blur(node: HTMLElement, next: EventTarget | null) {
    if (next instanceof Node && node.contains(next)) return
    focused.delete(node)
    // focusout precedes focusin when tabbing to a link in a rich hint.
    if (next instanceof Node && (anchor?.contains(next) || Array.from(targets).some(target => target.contains(next)))) return
    maybeClose()
  }
  function touch(node: HTMLElement, event: Event) {
    window.clearTimeout(touchTimer)
    touchTimer = window.setTimeout(() => {
      touchTimer = undefined
      maybeClose()
    }, 1800)
    start(node, event)
  }
  function bind(node: HTMLElement, signal: AbortSignal) {
    targets.add(node)
    signal.addEventListener('abort', () => targets.delete(node), { once: true })
    node.addEventListener('mouseenter', e => enter(node, e), { signal })
    node.addEventListener('mouseleave', () => leave(node), { signal })
    node.addEventListener('focusin', e => focus(node, e), { signal })
    node.addEventListener('focusout', e => blur(node, e.relatedTarget), { signal })
    node.addEventListener('touchstart', e => touch(node, e), { passive: true, signal })
  }
  return { enter, leave, focus, blur, touch, bind, dismiss }
}
