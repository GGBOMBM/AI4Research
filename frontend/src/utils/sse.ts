/**
 * 独立、可测试的 SSE 帧解析器。
 * 不依赖 EventSource（无法设置 Authorization），只处理文本协议层。
 */

export interface SseFrame {
  id: string | null
  event: string | null
  data: string
  retry: number | null
}

/** 任务详情页中实时事件流的连接状态。 */
export type StreamConnectionState =
  | 'idle'
  | 'connecting'
  | 'live'
  | 'reconnecting'
  | 'ended'
  | 'error'

export class SseParser {
  private buffer = ''
  private dataLines: string[] = []
  private eventType: string | null = null
  private retryValue: number | null = null
  private lastEventIdValue: string | null

  constructor(initialLastEventId: string | null = null) {
    this.lastEventIdValue = initialLastEventId
  }

  get lastEventId(): string | null {
    return this.lastEventIdValue
  }

  /**
   * 喂入一段已解码文本，返回本次新完成的帧。
   * 会保留未换行的半行数据；CRLF / CR 行结束符统一按 LF 处理。
   */
  feed(chunk: string): SseFrame[] {
    if (!chunk) return []

    this.buffer += chunk

    // 恰好落在 \r 末尾时先不归一化，等下一块确认它是否属于 \r\n。
    const endsWithCarriageReturn = this.buffer.endsWith('\r')
    let working = endsWithCarriageReturn ? this.buffer.slice(0, -1) : this.buffer
    working = working.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
    this.buffer = working + (endsWithCarriageReturn ? '\r' : '')

    const frames: SseFrame[] = []
    let newlineIndex = this.buffer.indexOf('\n')
    while (newlineIndex !== -1) {
      const rawLine = this.buffer.slice(0, newlineIndex)
      this.buffer = this.buffer.slice(newlineIndex + 1)
      this.consumeLine(rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine, frames)
      newlineIndex = this.buffer.indexOf('\n')
    }
    return frames
  }

  /**
   * 流结束时调用：处理最后一行以及服务端未以空行收尾的最后一个事件，
   * 避免丢失完成事件。
   */
  flush(): SseFrame[] {
    const frames: SseFrame[] = []
    if (this.buffer.length > 0) {
      const rawLine = this.buffer
      this.buffer = ''
      this.consumeLine(rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine, frames)
    }
    this.dispatch(frames)
    return frames
  }

  private consumeLine(line: string, frames: SseFrame[]): void {
    if (line === '') {
      this.dispatch(frames)
      return
    }

    // 注释行（以冒号开头）用于心跳，直接忽略。
    if (line.startsWith(':')) return

    const colonIndex = line.indexOf(':')
    const field = colonIndex === -1 ? line : line.slice(0, colonIndex)
    let value = colonIndex === -1 ? '' : line.slice(colonIndex + 1)
    if (value.startsWith(' ')) value = value.slice(1)

    switch (field) {
      case 'data':
        this.dataLines.push(value)
        break
      case 'event':
        this.eventType = value
        break
      case 'id':
        // 规范：id 中不能包含 NUL；空值会把最后事件 ID 置空。
        if (!value.includes('\u0000')) this.lastEventIdValue = value
        break
      case 'retry':
        if (/^\d+$/.test(value)) this.retryValue = Number(value)
        break
      default:
        // 未知字段按 SSE 规范忽略。
        break
    }
  }

  private dispatch(frames: SseFrame[]): void {
    if (this.dataLines.length === 0) {
      // 空帧或只有注释 / 未知字段，重置事件字段即可。
      this.eventType = null
      return
    }

    frames.push({
      id: this.lastEventIdValue,
      event: this.eventType,
      data: this.dataLines.join('\n'),
      retry: this.retryValue,
    })
    this.dataLines = []
    this.eventType = null
  }
}

export function isAbortError(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false
  const candidate = error as { name?: unknown; code?: unknown }
  return candidate.name === 'AbortError' || candidate.code === 'ABORT_ERR'
}
