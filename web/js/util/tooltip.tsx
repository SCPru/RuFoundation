import React, { cloneElement, useCallback, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { hintInteraction } from './hint-interaction'
import { trackPosition, TooltipPlacement } from './tooltip-position'
export { makeCustomTooltips } from './dom-tooltip'
export { placeTooltip } from './tooltip-position'

interface TooltipProps {
  content: React.ReactNode
  children: React.ReactElement<React.HTMLAttributes<HTMLElement> & React.RefAttributes<HTMLElement>>
  className?: string
  disabled?: boolean
  placement?: TooltipPlacement
}

function hasContent(content: React.ReactNode): boolean {
  if (Array.isArray(content)) return content.some(hasContent)
  if (React.isValidElement<{ children?: React.ReactNode }>(content) && content.type === React.Fragment) return hasContent(content.props.children)
  return content != null && typeof content !== 'boolean' && !(typeof content === 'string' && !content.trim())
}

const Tooltip: React.FC<TooltipProps> = ({ content, children, className = '', disabled, placement = 'bottom' }) => {
  const enabled = !disabled && hasContent(content)
  const [open, setOpen] = useState(false)
  const [interaction] = useState(() => hintInteraction(() => setOpen(true), () => setOpen(false)))
  const trigger = useRef<HTMLElement | null>(null)
  const tip = useRef<HTMLDivElement>(null)
  const id = useId()
  const childRef = (children as React.ReactElement & { ref?: React.Ref<HTMLElement> }).ref
  const ref = useCallback((node: HTMLElement | null) => {
    trigger.current = node
    if (typeof childRef === 'function') childRef(node)
    else if (childRef) (childRef as React.MutableRefObject<HTMLElement | null>).current = node
  }, [childRef])
  useLayoutEffect(() => {
    if (!enabled) interaction.dismiss()
    return () => interaction.dismiss()
  }, [interaction, enabled, children.type, children.key])
  useLayoutEffect(() => {
    if (!enabled || !open || !trigger.current || !tip.current) return
    const controller = new AbortController()
    interaction.bind(tip.current, controller.signal)
    const stop = trackPosition(trigger.current, tip.current, placement)
    return () => {
      controller.abort()
      stop()
    }
  }, [interaction, enabled, open, placement, content])

  const props = children.props
  const anchor = !enabled ? children : cloneElement(children, {
    ref,
    'aria-describedby': [props['aria-describedby'], open && id].filter(Boolean).join(' ') || undefined,
    onMouseEnter(e) { props.onMouseEnter?.(e); interaction.enter(e.currentTarget, e.nativeEvent) },
    onMouseLeave(e) { props.onMouseLeave?.(e); interaction.leave(e.currentTarget) },
    onFocus(e) { props.onFocus?.(e); interaction.focus(e.currentTarget, e.nativeEvent) },
    onBlur(e) { props.onBlur?.(e); interaction.blur(e.currentTarget, e.relatedTarget) },
    onTouchStart(e) { props.onTouchStart?.(e); interaction.touch(e.currentTarget, e.nativeEvent) },
  })
  return <>
    {anchor}
    {enabled && open && createPortal(
      <div className={`w-tooltip ${className}`} id={id} ref={tip} role="tooltip">{content}</div>,
      document.body,
    )}
  </>
}

export default Tooltip
