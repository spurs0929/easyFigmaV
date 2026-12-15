import { describe, expect, it } from 'vitest'
import { RENDERER_BY_TOOL } from '@/components/canvas/strategies/ShapeRendererStrategy'
import { DOCUMENT_SNAPSHOT_VERSION, parseDocumentSnapshot } from '@/types/document'
import type { CanvasElement } from '@/types/element'
import { ToolType } from '@/types/tool'

/** 走真正的建立路徑，而不是手寫元素：要驗的正是「畫出來的」能不能被讀回來。 */
function draw(tool: ToolType, dx: number, dy: number): CanvasElement {
  const start = { x: 200, y: 200 }
  const data = RENDERER_BY_TOOL.get(tool)!.createElement(tool, start, {
    x: start.x + dx,
    y: start.y + dy,
  })
  return { id: 'el', name: 'el', ...data! }
}

function documentWith(element: CanvasElement) {
  return {
    version: DOCUMENT_SNAPSHOT_VERSION,
    savedAt: 1,
    elements: { byId: { [element.id]: element }, rootIds: [element.id] },
    comments: [],
  }
}

describe('Line 的寬高帶有方向，存檔後必須讀得回來', () => {
  it.each([
    ['右下', 100, 50],
    ['左下', -100, 50],
    ['右上', 100, -50],
    ['左上', -100, -50],
    ['水平向左', -100, 0],
    ['垂直向上', 0, -100],
  ])('%s', (_direction, dx, dy) => {
    const saved = JSON.stringify(documentWith(draw(ToolType.Line, dx, dy)))

    const line = parseDocumentSnapshot(JSON.parse(saved))?.elements.byId.el

    // 起點與方向都不變，線才會畫在原本的位置
    expect(line).toMatchObject({ x: 200, y: 200, width: dx, height: dy })
  })
})

describe('放寬只限 Line 的正負號', () => {
  it.each(['width', 'height'] as const)('Rect 的 %s 為負仍然拒絕', (field) => {
    const rect = { ...draw(ToolType.Rect, 100, 50), [field]: -1 }

    expect(parseDocumentSnapshot(documentWith(rect))).toBeNull()
  })

  it.each([NaN, Infinity, null, '100'])('Line 的 width 為 %s 仍然拒絕', (width) => {
    const line = { ...draw(ToolType.Line, 100, 50), width } as CanvasElement

    expect(parseDocumentSnapshot(documentWith(line))).toBeNull()
  })
})
