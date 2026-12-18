import { callModule, ModuleRenderResponse } from '../api/modules'

interface InterwikiConfiguration {
  params: Record<string, any>
  content: string
  loading: string
  pageId?: string
}

interface InterwikiResponse extends ModuleRenderResponse {
  pending?: boolean
}

async function load(configuration: InterwikiConfiguration, node: HTMLElement) {
  node.innerHTML = configuration.loading || ''

  const request = {
    module: 'interwiki',
    method: 'render_for_languages',
    pageId: configuration.pageId,
    params: {
      ...configuration.params,
      content: configuration.content,
    },
  }

  let response = await callModule<InterwikiResponse>(request)
  // Only a cold cache needs a retry. Never hold an HTTP request open waiting for Crom.
  for (const delay of [1500, 3000, 6000]) {
    if (!response.pending) break
    await new Promise(resolve => setTimeout(resolve, delay))
    if (!node.isConnected) return
    response = await callModule<InterwikiResponse>(request)
  }
  node.innerHTML = response.result
}

export function makeInterwiki(node: HTMLElement) {
  // hack: mark node as already processed because it was
  if ((node as any)._interwiki) {
    return
  }
  ;(node as any)._interwiki = true
  // end hack

  try {
    const configuration: InterwikiConfiguration = JSON.parse(node.dataset.interwikiConfiguration!)
    load(configuration, node).catch(() => {
      node.innerHTML = ''
    })
  } catch (e: any) {
    return
  }
}
