export const INTRO_SEEN_KEY = 'rbk:intro:seen'
export const INTRO_OPEN_EVENT = 'rbk:intro:open'

/** Open the intro tour from anywhere (the Help panel, the projects page). */
export function openIntro() {
  window.dispatchEvent(new Event(INTRO_OPEN_EVENT))
}
