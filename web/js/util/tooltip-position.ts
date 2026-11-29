export type TooltipPlacement = 'top' | 'bottom'
const MARGIN = 8
const GAP = 7
const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), max)

export function placeTooltip(anchor: HTMLElement, tooltip: HTMLElement, preferred: TooltipPlacement = 'bottom') {
  const { clientWidth, clientHeight } = document.documentElement
  const rect = anchor.getBoundingClientRect()
  const below = clientHeight - rect.bottom - GAP - MARGIN
  const above = rect.top - GAP - MARGIN
  // scroll events inside a height-constrained tip must not reset its scroll position
  const scroll = tooltip.scrollTop
  tooltip.style.maxHeight = ''
  tooltip.style.overflowY = ''
  tooltip.style.visibility = 'hidden'
  tooltip.style.left = tooltip.style.top = '0px'
  let size = tooltip.getBoundingClientRect()
  let placement = preferred
  if (preferred === 'bottom' && size.height > below && (size.height <= above || above > below)) placement = 'top'
  if (preferred === 'top' && size.height > above && (size.height <= below || below >= above)) placement = 'bottom'
  const available = Math.max(48, placement === 'top' ? above : below)
  if (size.height > available) {
    tooltip.style.maxHeight = `${available}px`
    tooltip.style.overflowY = 'auto'
    tooltip.scrollTop = scroll
    size = tooltip.getBoundingClientRect()
  }
  const left = clamp(rect.left + rect.width / 2 - size.width / 2, MARGIN, Math.max(MARGIN, clientWidth - size.width - MARGIN))
  const top = clamp(placement === 'top' ? rect.top - size.height - GAP : rect.bottom + GAP, MARGIN, Math.max(MARGIN, clientHeight - size.height - MARGIN))
  tooltip.dataset.placement = placement
  tooltip.style.left = `${Math.round(left)}px`
  tooltip.style.top = `${Math.round(top)}px`
  tooltip.style.visibility = 'visible'
}

export function trackPosition(anchor: HTMLElement, tip: HTMLElement, placement: TooltipPlacement = 'bottom') {
  const update = (event?: Event) => {
    if (event?.target instanceof Node && tip.contains(event.target)) return
    placeTooltip(anchor, tip, placement)
  }
  update()
  window.addEventListener('resize', update)
  window.addEventListener('scroll', update, true)
  return () => {
    window.removeEventListener('resize', update)
    window.removeEventListener('scroll', update, true)
  }
}
