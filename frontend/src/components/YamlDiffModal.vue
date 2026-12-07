<script setup lang="ts">
import { computed, ref } from 'vue'
import { NAlert, NCheckbox, NEmpty, NModal, NSpace, NSpin, NTag } from 'naive-ui'

const props = withDefaults(
  defineProps<{
    show: boolean
    loading?: boolean
    oldText: string
    newText: string
    error?: string | null
    warnings?: string[]
    title?: string
  }>(),
  {
    loading: false,
    error: null,
    warnings: () => [],
    title: '对比变更 (YAML Diff)',
  },
)

const emit = defineEmits<{
  'update:show': [value: boolean]
}>()

interface DiffLine {
  kind: 'same' | 'add' | 'del' | 'skip'
  oldNum?: number
  newNum?: number
  text: string
}

const onlyChanges = ref(true)

function computeLineDiff(oldStr: string, newStr: string): DiffLine[] {
  const a = oldStr ? oldStr.split(/\r?\n/) : []
  const b = newStr ? newStr.split(/\r?\n/) : []

  // Trim shared prefix and suffix to keep LCS matrix small
  let prefix = 0
  while (prefix < a.length && prefix < b.length && a[prefix] === b[prefix]) prefix++

  let suffix = 0
  while (
    suffix < a.length - prefix &&
    suffix < b.length - prefix &&
    a[a.length - 1 - suffix] === b[b.length - 1 - suffix]
  ) {
    suffix++
  }

  const midA = a.slice(prefix, a.length - suffix)
  const midB = b.slice(prefix, b.length - suffix)

  const out: DiffLine[] = []
  for (let i = 0; i < prefix; i++) {
    out.push({ kind: 'same', oldNum: i + 1, newNum: i + 1, text: a[i] })
  }

  const m = midA.length
  const n = midB.length

  // Guard against extreme matrix sizes (fallback to block del+add)
  if (m * n > 2_000_000) {
    for (let i = 0; i < m; i++) {
      out.push({ kind: 'del', oldNum: prefix + i + 1, text: midA[i] })
    }
    for (let j = 0; j < n; j++) {
      out.push({ kind: 'add', newNum: prefix + j + 1, text: midB[j] })
    }
  } else if (m > 0 || n > 0) {
    const dp = new Int32Array((m + 1) * (n + 1))
    const cols = n + 1
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        if (midA[i] === midB[j]) {
          dp[i * cols + j] = dp[(i + 1) * cols + (j + 1)] + 1
        } else {
          const down = dp[(i + 1) * cols + j]
          const right = dp[i * cols + (j + 1)]
          dp[i * cols + j] = down >= right ? down : right
        }
      }
    }

    let i = 0
    let j = 0
    while (i < m && j < n) {
      if (midA[i] === midB[j]) {
        out.push({ kind: 'same', oldNum: prefix + i + 1, newNum: prefix + j + 1, text: midA[i] })
        i++
        j++
      } else if (dp[(i + 1) * cols + j] >= dp[i * cols + (j + 1)]) {
        out.push({ kind: 'del', oldNum: prefix + i + 1, text: midA[i] })
        i++
      } else {
        out.push({ kind: 'add', newNum: prefix + j + 1, text: midB[j] })
        j++
      }
    }
    while (i < m) {
      out.push({ kind: 'del', oldNum: prefix + i + 1, text: midA[i] })
      i++
    }
    while (j < n) {
      out.push({ kind: 'add', newNum: prefix + j + 1, text: midB[j] })
      j++
    }
  }

  for (let k = 0; k < suffix; k++) {
    const oldIdx = a.length - suffix + k
    const newIdx = b.length - suffix + k
    out.push({ kind: 'same', oldNum: oldIdx + 1, newNum: newIdx + 1, text: a[oldIdx] })
  }

  return out
}

const fullDiff = computed(() => computeLineDiff(props.oldText, props.newText))

const stats = computed(() => {
  let added = 0
  let removed = 0
  for (const line of fullDiff.value) {
    if (line.kind === 'add') added++
    else if (line.kind === 'del') removed++
  }
  return { added, removed }
})

const visibleDiff = computed<DiffLine[]>(() => {
  const lines = fullDiff.value
  if (!onlyChanges.value) return lines

  const CONTEXT = 3
  const keep = new Uint8Array(lines.length)
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].kind !== 'same') {
      const start = Math.max(0, i - CONTEXT)
      const end = Math.min(lines.length - 1, i + CONTEXT)
      for (let k = start; k <= end; k++) keep[k] = 1
    }
  }

  const out: DiffLine[] = []
  let skipped = 0
  for (let i = 0; i < lines.length; i++) {
    if (keep[i]) {
      if (skipped > 0) {
        out.push({ kind: 'skip', text: `… 省略 ${skipped} 行相同内容 …` })
        skipped = 0
      }
      out.push(lines[i])
    } else {
      skipped++
    }
  }
  if (skipped > 0 && out.length > 0) {
    out.push({ kind: 'skip', text: `… 省略 ${skipped} 行相同内容 …` })
  }
  return out
})
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    :title="title"
    style="width: 960px; max-width: 96vw"
    @update:show="emit('update:show', $event)"
  >
    <NSpin :show="loading">
      <NSpace vertical size="medium">
        <NAlert v-if="error" type="error" :title="error" />
        <NAlert v-else-if="warnings.length" type="warning" title="草稿警告">
          <ul class="diff-warn-list">
            <li v-for="(w, idx) in warnings" :key="idx">{{ w }}</li>
          </ul>
        </NAlert>

        <template v-if="!error">
          <div class="diff-toolbar">
            <NSpace size="small" align="center">
              <NTag size="small" type="success" :bordered="false">+{{ stats.added }} 行新增</NTag>
              <NTag size="small" type="error" :bordered="false">-{{ stats.removed }} 行删除</NTag>
            </NSpace>
            <NCheckbox v-model:checked="onlyChanges">仅显示变更及上下文</NCheckbox>
          </div>

          <NEmpty
            v-if="!loading && stats.added === 0 && stats.removed === 0"
            description="生成的 YAML 内容与已保存版本完全一致"
          />

          <div v-else class="diff-box mono">
            <div
              v-for="(line, idx) in visibleDiff"
              :key="idx"
              class="diff-line"
              :class="`diff-line--${line.kind}`"
            >
              <template v-if="line.kind === 'skip'">
                <span class="diff-skip">{{ line.text }}</span>
              </template>
              <template v-else>
                <span class="diff-num">{{ line.oldNum ?? '' }}</span>
                <span class="diff-num">{{ line.newNum ?? '' }}</span>
                <span class="diff-sign">{{ line.kind === 'add' ? '+' : line.kind === 'del' ? '-' : ' ' }}</span>
                <span class="diff-text">{{ line.text }}</span>
              </template>
            </div>
          </div>
        </template>
      </NSpace>
    </NSpin>
  </NModal>
</template>

<style scoped>
.diff-toolbar {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: space-between;
}
.diff-warn-list {
  margin: 0;
  padding-left: 18px;
}
.diff-box {
  background: var(--rf-sunken);
  border: 1px solid var(--rf-line);
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1.55;
  max-height: 65vh;
  overflow: auto;
}
.diff-line {
  display: flex;
  min-width: max-content;
  padding: 0 10px 0 0;
  white-space: pre;
}
.diff-line--add {
  background: rgba(34, 197, 94, 0.16);
}
.diff-line--del {
  background: rgba(239, 68, 68, 0.16);
}
.diff-line--skip {
  background: var(--rf-tint);
  color: var(--rf-muted);
  justify-content: center;
  padding: 3px 10px;
}
.diff-num {
  color: var(--rf-faint);
  flex: none;
  padding: 0 6px;
  text-align: right;
  user-select: none;
  width: 44px;
}
.diff-sign {
  flex: none;
  text-align: center;
  user-select: none;
  width: 18px;
}
.diff-line--add .diff-sign {
  color: #16a34a;
  font-weight: 700;
}
.diff-line--del .diff-sign {
  color: #dc2626;
  font-weight: 700;
}
.diff-text {
  flex: 1;
}
</style>
