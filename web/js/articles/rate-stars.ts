import { sprintf } from 'sprintf-js'
import { ModuleRateResponse, ratePage, RATING_HIDDEN_TOOLTIP } from '../api/rate'
import { makeCustomTooltips } from '../util/dom-tooltip'
import { showErrorModal } from '../util/wikidot-modal'
import { updateOwnVote } from './own-vote'

async function onClick(e: MouseEvent, pageId: string, vote: number | null): Promise<ModuleRateResponse> {
  e.preventDefault()
  e.stopPropagation()
  try {
    return await ratePage({ pageId, value: vote })
  } catch (e) {
    showErrorModal(e.error || 'Ошибка связи с сервером')
    throw e
  }
}

function updateRating(number: HTMLElement, votes: HTMLElement, popularity: HTMLElement, control: HTMLElement, votesData: ModuleRateResponse) {
  number.textContent = votesData.voteCount || votesData.ratingHidden ? sprintf('%.1f', votesData.rating) : '—'
  votes.textContent = sprintf('%d', votesData.voteCount)
  popularity.textContent = sprintf('%d', votesData.popularity)
  const displayedVote = votesData.ratingHidden ? votesData.ownVote ?? 0 : votesData.rating
  control.style.width = `${Math.floor(displayedVote * 20)}%`
  control.style.setProperty('--rated-var', votesData.ownVote != null ? '#f0ac00' : '#4e6b6b')

  const module = number.closest<HTMLElement>('.w-stars-rate-module')
  if (!module) return
  updateOwnVote(module, votesData)

  module.dataset.ratingHidden = String(votesData.ratingHidden)
  // Keep the two detail hints in step with the initial server markup.
  votes.dataset.tooltip = votesData.ratingHidden ? '' : 'Количество голосов'
  popularity.dataset.tooltip = votesData.ratingHidden ? '' : 'Популярность (процент голосов 3.0 и выше)'
  module.querySelectorAll<HTMLElement>('.w-rating-visibility').forEach(wrapper => {
    wrapper.dataset.tooltip = votesData.ratingHidden ? votesData.ratingHiddenTooltip || RATING_HIDDEN_TOOLTIP : ''
    wrapper.classList.toggle('w-rating-hidden', votesData.ratingHidden)
    makeCustomTooltips(wrapper)
  })
  module.querySelectorAll<HTMLElement>('.w-stars-rate-rating .w-stars-rate-number, .w-rating-values').forEach(value => {
    value.classList.toggle('w-rating-concealed', votesData.ratingHidden)
  })
}

export function makeStarsRateModule(node: HTMLElement) {
  if ((node as any)._rateStars) {
    return
  }
  ;(node as any)._rateStars = true

  const pageId = node.dataset.pageId!

  const number: HTMLElement = node.querySelector('.w-stars-rate-rating .w-stars-rate-number')!
  const votes: HTMLElement = node.querySelector('.w-stars-rate-votes .w-stars-rate-number')!
  const popularity: HTMLElement = node.querySelector('.w-stars-rate-votes .w-stars-rate-popularity')!
  const rateWrapper: HTMLElement = node.querySelector('.w-stars-rate-stars-wrapper')!
  const control: HTMLElement = rateWrapper.querySelector('.w-stars-rate-stars-view')!
  const cancel: HTMLElement = node.querySelector('.w-stars-rate-cancel')!

  let originalRateWidth = control.style.width
  let rateWith: number | null = null

  const callback = function (votesData: ModuleRateResponse) {
    updateRating(number, votes, popularity, control, votesData)
    originalRateWidth = control.style.width
    window.postMessage({ type: 'rate_updated' })
  }

  rateWrapper.addEventListener('mousemove', e => {
    const rect = rateWrapper.getBoundingClientRect()
    const total = rect.width
    const offset = e.clientX - rect.x
    const value = Math.round((offset / total) * 10) / 2
    control.style.width = `${Math.floor(value * 20)}%`
    rateWith = value
  })

  rateWrapper.addEventListener('mouseout', () => {
    control.style.width = originalRateWidth
  })

  rateWrapper.addEventListener('click', e => onClick(e, pageId, rateWith).then(callback))
  cancel.addEventListener('click', e => onClick(e, pageId, null).then(callback))
}
