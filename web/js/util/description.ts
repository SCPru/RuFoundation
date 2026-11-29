let next = 0

// Add/remove a single IDREF; other descriptions may change while open.
export function describeWith(anchor: HTMLElement, surface: HTMLElement) {
  const id = `w-hint-description-${++next}`
  surface.id = id
  const current = anchor.getAttribute('aria-describedby')
  anchor.setAttribute('aria-describedby', current ? `${current} ${id}` : id)
  return () => {
    const ids = anchor.getAttribute('aria-describedby')?.split(/\s+/) || []
    if (!ids.includes(id)) return
    const remaining = ids.filter(value => value && value !== id)
    if (remaining.length) anchor.setAttribute('aria-describedby', remaining.join(' '))
    else anchor.removeAttribute('aria-describedby')
  }
}
