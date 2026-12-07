<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from 'vue'
import {
  NButton, NCheckbox, NDataTable, NEmpty, NInput, NInputGroup, NModal, NPagination, NSelect, NSkeleton, NSpace, NSpin, NSwitch, NTag,
  useDialog, useMessage,
  type DataTableColumns, type DataTableRowKey,
} from 'naive-ui'
import { api } from '../api'
import type { NodeItem, Source } from '../api/types'
import PageHeader from '../components/PageHeader.vue'
import { addressText } from '../lib/nodeImport'
import { isMobile } from '../lib/viewport'

const message = useMessage()
const dialog = useDialog()

const nodes = ref<NodeItem[]>([])
const sources = ref<Source[]>([])
const sourceFilter = ref<number | null>(null)
const keyword = ref('')
const checked = ref<DataTableRowKey[]>([])
const loading = ref(true)
const initialLoading = ref(true)

const sourceMap = computed(() => new Map(sources.value.map((s) => [s.id, s])))
const sourceOptions = computed(() => sources.value.map((s) => ({ label: s.name, value: s.id })))
const isManual = (n: NodeItem) => sourceMap.value.get(n.source_id)?.kind === 'manual'

async function load() {
  loading.value = true
  try {
    const [srcs, list] = await Promise.all([
      api.listSources(),
      api.listNodes({ source_id: sourceFilter.value, q: keyword.value.trim() || undefined }),
    ])
    sources.value = srcs
    nodes.value = list
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    loading.value = false
    initialLoading.value = false
  }
}
onMounted(load)
watch(sourceFilter, load)

// —— 手机卡片列表：自行分页与勾选 ——
const MOBILE_PAGE_SIZE = 20
const mobilePage = ref(1)
const mobileNodes = computed(() =>
  nodes.value.slice((mobilePage.value - 1) * MOBILE_PAGE_SIZE, mobilePage.value * MOBILE_PAGE_SIZE),
)
watch(nodes, () => {
  const last = Math.max(1, Math.ceil(nodes.value.length / MOBILE_PAGE_SIZE))
  if (mobilePage.value > last) mobilePage.value = last
})
watch(mobilePage, () => window.scrollTo({ top: 0 }))
const checkedSet = computed(() => new Set(checked.value))
function setNodeChecked(n: NodeItem, v: boolean) {
  checked.value = v ? [...checked.value, n.id] : checked.value.filter((k) => k !== n.id)
}

async function toggle(n: NodeItem, enabled: boolean) {
  try {
    const updated = await api.updateNode(n.id, { enabled })
    n.enabled = updated.enabled
  } catch (e) {
    message.error((e as Error).message)
  }
}

async function bulk(enabled: boolean) {
  try {
    const r = await api.bulkNodes(checked.value.map(Number), enabled)
    message.success(`已${enabled ? '启用' : '停用'} ${r.updated} 个节点`)
    checked.value = []
    await load()
  } catch (e) {
    message.error((e as Error).message)
  }
}

function bulkRemove() {
  const ids = checked.value.map(Number)
  const selected = nodes.value.filter((n) => ids.includes(n.id))
  const manualCount = selected.filter(isManual).length
  if (manualCount === 0) {
    message.warning('选中的都是订阅节点，会随订阅刷新恢复，不能删除（可以改为停用）')
    return
  }
  const skipped = ids.length - manualCount
  dialog.warning({
    title: '批量删除节点',
    content: `确定删除选中的 ${manualCount} 个节点？` + (skipped ? `其中 ${skipped} 个订阅节点将被跳过。` : ''),
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const r = await api.bulkDeleteNodes(ids)
        message.success(`已删除 ${r.deleted} 个节点` + (r.skipped ? `，跳过 ${r.skipped} 个订阅节点` : ''))
        checked.value = []
        await load()
      } catch (e) {
        message.error((e as Error).message)
      }
    },
  })
}

const editing = ref<NodeItem | null>(null)
const editConfig = ref('')
const saving = ref(false)
const reimportText = ref('')
const reparsing = ref(false)
const reimported = ref(false)

async function openEdit(n: NodeItem) {
  try {
    editConfig.value = (await api.getNodeConfig(n.id)).config
    reimportText.value = ''
    reimported.value = false
    editing.value = n
  } catch (e) {
    message.error((e as Error).message)
  }
}

/** 重新导入：把分享链接解析成配置填进编辑框（沿用原名称），确认后点保存才生效。 */
async function doReparse() {
  if (!editing.value || !reimportText.value.trim()) return
  reparsing.value = true
  try {
    editConfig.value = (await api.reparseNode(editing.value.id, reimportText.value)).config
    reimported.value = true
    message.success('已解析，确认无误后点「保存」')
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    reparsing.value = false
  }
}

async function doEdit() {
  if (!editing.value) return
  saving.value = true
  try {
    await api.updateNode(editing.value.id, { config: editConfig.value })
    editing.value = null
    message.success('节点已保存')
    await load()
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    saving.value = false
  }
}

function remove(n: NodeItem) {
  dialog.warning({
    title: '删除节点',
    content: `确定删除「${n.name}」？`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.deleteNode(n.id)
        await load()
      } catch (e) {
        message.error((e as Error).message)
      }
    },
  })
}

const columns: DataTableColumns<NodeItem> = [
  { type: 'selection' },
  {
    title: '名称',
    key: 'name',
    minWidth: 200,
    render: (n) => h('span', { class: n.enabled ? '' : 'muted' }, n.name),
  },
  {
    title: '协议',
    key: 'type',
    width: 110,
    render: (n) => h(NTag, { size: 'small', bordered: false }, () => h('span', { class: 'mono' }, n.type)),
  },
  { title: '地址', key: 'server', minWidth: 220, render: (n) => h('span', { class: 'mono muted' }, addressText(n.server, n.port, n.port_range)) },
  { title: '节点源', key: 'source_id', minWidth: 120, render: (n) => sourceMap.value.get(n.source_id)?.name ?? '—' },
  {
    title: '启用',
    key: 'enabled',
    width: 72,
    render: (n) => h(NSwitch, { size: 'small', value: n.enabled, onUpdateValue: (v: boolean) => toggle(n, v) }),
  },
  {
    title: '',
    key: 'actions',
    width: 150,
    align: 'right',
    render: (n) =>
      isManual(n)
        ? h(NSpace, { size: 'small', justify: 'end', wrap: false }, () => [
            h(NButton, { size: 'small', quaternary: true, onClick: () => openEdit(n) }, () => '编辑'),
            h(NButton, { size: 'small', quaternary: true, type: 'error', onClick: () => remove(n) }, () => '删除'),
          ])
        : h('span', { class: 'muted', style: 'font-size: 12px' }, '随订阅更新'),
  },
]
</script>

<template>
  <PageHeader title="节点" description="所有节点源里的节点都在这里。停用的节点不会出现在任何配置方案中。" />
  <div class="toolbar">
    <NSelect
      :value="sourceFilter"
      :options="sourceOptions"
      @update:value="(v: unknown) => (sourceFilter = (v as number | null) ?? null)"
      clearable
      placeholder="全部节点源"
      class="toolbar__source"
    />
    <NInputGroup class="toolbar__search">
      <NInput v-model:value="keyword" placeholder="按名称搜索" clearable @keyup.enter="load" />
      <NButton @click="load">搜索</NButton>
    </NInputGroup>
    <div v-if="checked.length" class="toolbar__bulk">
      <span class="muted">已选 <span class="mono">{{ checked.length }}</span> 个</span>
      <NButton size="small" secondary type="primary" @click="bulk(true)">启用</NButton>
      <NButton size="small" secondary @click="bulk(false)">停用</NButton>
      <NButton size="small" secondary type="error" @click="bulkRemove">删除</NButton>
    </div>
  </div>
  <div v-if="initialLoading" class="surface skeleton-box">
    <NSkeleton text :repeat="6" :sharp="false" style="height: 20px; margin-bottom: 12px" />
  </div>
  <NDataTable
    v-else-if="!isMobile"
    v-model:checked-row-keys="checked"
    :columns="columns"
    :data="nodes"
    :loading="loading"
    :row-key="(n: NodeItem) => n.id"
    :pagination="{ pageSize: 50 }"
    :scroll-x="900"
  >
    <template #empty>
      <NEmpty :description="keyword || sourceFilter !== null ? '没有符合条件的节点' : '还没有节点。先到「节点源」导入分享链接或添加机场订阅。'" />
    </template>
  </NDataTable>

  <!-- 手机：每个节点一张卡片，勾选后用顶部的批量操作 -->
  <NSpin v-else :show="loading">
    <!-- 选中时留出底部批量操作条的高度 -->
    <div v-if="nodes.length" class="m-list" :style="checked.length ? 'padding-bottom: 64px' : undefined">
      <article v-for="n in mobileNodes" :key="n.id" class="m-card" :class="{ 'm-card--off': !n.enabled }">
        <div class="m-card__head">
          <NCheckbox
            :checked="checkedSet.has(n.id)"
            :aria-label="`选择 ${n.name}`"
            @update:checked="(v: boolean) => setNodeChecked(n, v)"
          />
          <span class="m-card__title">{{ n.name }}</span>
          <NSwitch
            size="small"
            :value="n.enabled"
            :aria-label="n.enabled ? '停用' : '启用'"
            @update:value="(v: boolean) => toggle(n, v)"
          />
        </div>
        <div class="node-meta">
          <NTag size="small" :bordered="false"><span class="mono">{{ n.type }}</span></NTag>
          <span class="mono muted">{{ addressText(n.server, n.port, n.port_range) }}</span>
        </div>
        <div class="node-foot">
          <span class="muted">{{ sourceMap.get(n.source_id)?.name ?? '—' }}</span>
          <NSpace v-if="isManual(n)" size="small" :wrap="false">
            <NButton size="tiny" quaternary @click="openEdit(n)">编辑</NButton>
            <NButton size="tiny" quaternary type="error" @click="remove(n)">删除</NButton>
          </NSpace>
          <span v-else class="faint">随订阅更新</span>
        </div>
      </article>
      <NPagination
        v-if="nodes.length > MOBILE_PAGE_SIZE"
        v-model:page="mobilePage"
        :page-size="MOBILE_PAGE_SIZE"
        :item-count="nodes.length"
        simple
        class="m-pager"
      />
    </div>
    <NEmpty
      v-else-if="!loading"
      class="m-empty"
      :description="keyword || sourceFilter !== null ? '没有符合条件的节点' : '还没有节点。先到「节点源」导入分享链接或添加机场订阅。'"
    />
  </NSpin>

  <NModal
    :show="editing !== null"
    preset="card"
    title="编辑节点"
    style="width: 560px; max-width: calc(100vw - 32px)"
    @update:show="(v: boolean) => { if (!v) editing = null }"
  >
    <div class="reimport">
      <div class="reimport__label">重新导入</div>
      <p class="muted reimport__hint">节点换了协议或参数？粘贴新的分享链接（或单个节点配置），会保留当前名称并替换其余内容，引用它的配置方案不受影响。</p>
      <NInputGroup>
        <NInput
          v-model:value="reimportText"
          placeholder="vless://… / ss://… / hysteria2://…"
          clearable
          spellcheck="false"
          class="mono-input"
          @keyup.enter="doReparse"
        />
        <NButton :loading="reparsing" :disabled="!reimportText.trim()" @click="doReparse">解析</NButton>
      </NInputGroup>
    </div>
    <p v-if="reimported" class="reimport__done">已用新链接替换下方配置，点「保存」后生效。</p>
    <p class="muted" style="margin: 0 0 10px; font-size: 13px">
      使用 Clash / Mihomo 的 proxy 格式，可修改名称、协议、地址、端口、认证、TLS 与传输层等全部字段。
    </p>
    <NInput
      v-model:value="editConfig"
      type="textarea"
      class="config-editor"
      :autosize="{ minRows: 10, maxRows: 24 }"
      spellcheck="false"
    />
    <template #footer>
      <NSpace justify="end">
        <NButton @click="editing = null">取消</NButton>
        <NButton type="primary" :loading="saving" :disabled="!editConfig.trim()" @click="doEdit">保存</NButton>
      </NSpace>
    </template>
  </NModal>
</template>

<style scoped>
.skeleton-box {
  padding: 20px 24px 8px;
}
.toolbar {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}
.toolbar__source {
  width: 180px;
}
.toolbar__search {
  width: 280px;
}
.toolbar__bulk {
  align-items: center;
  display: flex;
  gap: 8px;
  margin-left: auto;
}
.node-meta {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  font-size: 13px;
  gap: 8px;
  margin-top: 8px;
  overflow-wrap: anywhere;
  padding-left: 26px;
}
.node-foot {
  align-items: center;
  display: flex;
  font-size: 12px;
  gap: 8px;
  justify-content: space-between;
  margin-top: 8px;
  min-height: 24px;
  padding-left: 26px;
}
.faint {
  color: var(--rf-faint);
}
.m-pager {
  justify-content: center;
  margin-top: 6px;
}

@media (max-width: 640px) {
  .toolbar__source,
  .toolbar__search {
    width: 100%;
  }
  /* 选中后批量操作条吸附在底部标签栏上方 */
  .toolbar__bulk {
    background: var(--rf-raised);
    border: 1px solid var(--rf-line);
    border-radius: 12px;
    bottom: calc(68px + env(safe-area-inset-bottom));
    box-shadow: var(--rf-shadow-pop);
    left: 12px;
    margin: 0;
    padding: 8px 10px;
    position: fixed;
    right: 12px;
    z-index: 9;
  }
  .toolbar__bulk > .muted {
    margin-right: auto;
  }
}
.reimport {
  border-bottom: 1px solid var(--rf-line);
  margin-bottom: 12px;
  padding-bottom: 14px;
}
.reimport__label {
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 4px;
}
.reimport__hint {
  font-size: 12px;
  margin: 0 0 8px;
}
.reimport__done {
  color: var(--rf-success);
  font-size: 12px;
  margin: -4px 0 10px;
}
.mono-input :deep(input) {
  font-family: var(--rf-mono);
}
.config-editor :deep(textarea) {
  font-family: var(--rf-mono);
  font-size: 13px;
}
</style>
