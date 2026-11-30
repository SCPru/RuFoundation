import { fetchAllArticles, fetchArticle, fetchArticleBacklinks, fetchArticleLog, fetchArticleVersion, fetchArticleVotes } from '../api/articles'
import { fetchArticleFiles } from '../api/files'
import { fetchForumPost, fetchForumPostVersions, fetchForumThread, previewForumPost } from '../api/forum'
import { callModule, ModuleRequest } from '../api/modules'
import { makePreview } from '../api/preview'
import { fetchPageRating, fetchPageVotes } from '../api/rate'
import { fetchAllTags } from '../api/tags'
import { fetchAllUsers } from '../api/user'

type MessagePayload = { response: unknown } | { error: unknown }

function onApiMessage(e: MessageEvent) {
  if (!e.data.hasOwnProperty('type') || !e.data.hasOwnProperty('target') || !e.data.hasOwnProperty('callId') || e.data.type !== 'ApiCall') return

  const messageReply = (payload: MessagePayload) => {
    if (e.source) {
      e.source.postMessage({
        type: 'ApiResponse',
        target: e.data.target,
        callId: e.data.callId,
        ...payload
      }, {
        targetOrigin: '*',
      });
    }
  }

  const availableModules = ['listpages', 'listusers', 'countpages', 'interwiki']

  const callModuleWrapper = (module: string, method: string, data: Partial<ModuleRequest>) => {
    if (!availableModules.includes(module)) messageReply({ error: new Error(`Unexpected or restricted module name: ${module}`) })
    return callModule({ ...data, module, method })
  }

  const availableApiCalls: Record<string, (...args: any[]) => any> = {
    fetchAllArticles, // [no args]
    fetchArticle, // pageId
    fetchArticleLog, // pageId, from?, to?
    fetchArticleVersion, // pageId, revNumber, pathParams?
    fetchArticleVotes, // pageId
    fetchArticleBacklinks, // pageId
    fetchArticleFiles, // pageId
    previewForumPost, // source
    fetchForumPost, // postId, atDate?
    fetchForumPostVersions, // postId
    fetchForumThread, // threadId
    makePreview, // data
    fetchPageRating, // pageId
    fetchPageVotes, // pageId
    fetchAllTags, // [no args]
    fetchAllUsers, // [no args]
    callModule: callModuleWrapper, // module, method, data?
  }

  if (!availableApiCalls.hasOwnProperty(e.data.target)) {
    console.error(`Unexpected ApiCall target: ${e.data.target}`)
    messageReply({ response: undefined })
    return
  }

  availableApiCalls[e.data.target](...e.data.args)
    .then((response: any) => {
      messageReply({ response: response })
    })
    .catch((err: any) => {
      console.error('ApiCall error with target:', e.data.target, err)
      messageReply({ error: err })
    })
}

export function attachApiMessageListener() {
  window.addEventListener('message', onApiMessage, false)
}
