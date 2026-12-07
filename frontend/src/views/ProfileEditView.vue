<script setup lang="ts">
import { computed, h, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import {
  NAlert,
  NButton,
  NDrawer,
  NDrawerContent,
  NDropdown,
  NEmpty,
  NInput,
  NResult,
  NSpace,
  NSpin,
  NTabPane,
  NTabs,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'
import { api } from '../api'
import { profileExtrasApi, type ProfileSnapshotSummary } from '../api/profileExtras'
import type {
  IssueSection,
  NodeItem,
  Preview,
  Profile,
  ProfileDetail,
  RenderTarget,
  Source,
  TemplateInfo,
} from '../api/types'
import ChainEditor from '../components/ChainEditor.vue'
import GroupEditor from '../components/GroupEditor.vue'
import IssueList from '../components/IssueList.vue'
import PreviewPanel from '../components/PreviewPanel.vue'
import ProfileOptionsEditor from '../components/ProfileOptionsEditor.vue'
import ProviderEditor from '../components/ProviderEditor.vue'
import RuleEditor from '../components/RuleEditor.vue'
import YamlDiffModal from '../components/YamlDiffModal.vue'
import { isMobile } from '../lib/viewport'

const props = defineProps<{ id: number }>()
const router = useRouter()
const message = useMessage()
const dialog = useDialog()

const detail = ref<ProfileDetail | null>(null)
const profile = ref<Profile | null>(null)
const savedJson = ref('')
const templates = ref<TemplateInfo[]>([])
const nodes = ref<NodeItem[]>([])
const sources = ref<Source[]>([])
const saving = ref(false)
const loadError = ref<string | null>(null)
const tab = ref<IssueSection | 'preview'>('groups')
const preview = ref<Preview | null>(null)
const previewLoading = ref(false)
const previewTarget = ref<RenderTarget>('mihomo')

// Async OpenClash push status feedback
const ocPushState = ref<{ state: 'pushing' | 'ok' | 'error'; text: string } | null>(null)
let ocPollToken = 0
let ocClearTimer: ReturnType<typeof setTimeout> | null = null

// Pre-save YAML Diff modal state
const diffShow = ref(false)
const diffLoading = ref(false)
const diffOldText = ref('')
const diffNewText = ref('')
const diffError = ref<string | null>(null)
const diffWarnings = ref<string[]>([])

// Snapshots drawer state
const snapshotsShow = ref(false)
const snapshotsLoading = ref(false)
const snapshots = ref<ProfileSnapshotSummary[]>([])
const restoringId = ref<number | null>(null)

const editbarEl = ref<HTMLElement | null>(null)
const editbarHeight = ref(74)

watch(
  editbarEl,
  (el, _, onCleanup) => {
    if (!el) return
    const update = () => {
      const next = Math.floor(el.getBoundingClientRect().height)
      if (next > 0) editbarHeight.value = next
    }
    update()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(update)
    ro.observe(el)
    onCleanup(() => ro.disconnect())
  },
  { flush: 'post' },
)

const dirty = computed(() => profile.value !== null && JSON.stringify(profile.value) !== savedJson.value)
const templateOptions = computed(() =>
  templates.value.map((t) => ({ label: t.name, key: t.id, props: { title: t.description } })),
)

const issues = computed(() => preview.value?.issues ?? [])

function issueCount(section: IssueSection): number {
  return issues.value.filter((i) => i.section === section).length
}

// 标签页标题：有错误时在后面显示红色计数
function tabLabel(label: string, section: IssueSection) {
  return () => {
    const n = issueCount(section)
    return h('span', [label, n ? h('span', { class: 'tab-err', title: `${n} 处错误` }, n) : null])
  }
}

function setDetail(d: ProfileDetail) {
  detail.value = d
  profile.value = structuredClone(d.profile)
  savedJson.value = JSON.stringify(d.profile)
}

let previewSeq = 0
async function loadPreview(): Promise<Preview | null> {
  if (!detail.value) return null
  const mine = ++previewSeq
  previewLoading.value = true
  try {
    const r = await api.preview(detail.value.id, previewTarget.value)
    if (mine === previewSeq) preview.value = r
    return r
  } catch (e) {
    if (mine === previewSeq) message.error((e as Error).message)
    return null
  } finally {
    if (mine === previewSeq) previewLoading.value = false
  }
}

function setPreviewTarget(target: RenderTarget) {
  if (previewTarget.value === target) return
  previewTarget.value = target
  loadPreview()
}

async function load() {
  loadError.value = null
  try {
    const [d, t, n, s] = await Promise.all([
      api.getProfile(props.id),
      api.listTemplates(),
      api.listNodes(),
      api.listSources(),
    ])
    templates.value = t
    nodes.value = n
    sources.value = s
    setDetail(d)
    loadPreview()
  } catch (e) {
    loadError.value = (e as Error).message
  }
}
onMounted(load)

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function trackOpenClashAutoPush(savedAtMs: number) {
  const token = ++ocPollToken
  if (ocClearTimer) {
    clearTimeout(ocClearTimer)
    ocClearTimer = null
  }
  try {
    const initial = await profileExtrasApi.getOpenClashStatus()
    if (token !== ocPollToken) return
    if (!initial.auto_push || initial.profile_id !== props.id) return

    const prevStatusAt = initial.status?.at ?? null
    const isActive = Boolean(initial.pushing || initial.pending)
    if (isActive) {
      ocPushState.value = { state: 'pushing', text: '正在推送到 OpenClash…' }
    }

    for (let attempt = 0; attempt < 15; attempt++) {
      if (token !== ocPollToken) return
      const cur = attempt === 0 ? initial : await profileExtrasApi.getOpenClashStatus()
      if (token !== ocPollToken) return

      const statusAtMs = cur.status?.at ? Date.parse(cur.status.at) : 0
      const updatedAfterSave =
        Boolean(cur.status?.at) &&
        (cur.status!.at !== prevStatusAt || (Number.isFinite(statusAtMs) && statusAtMs >= savedAtMs - 2000))

      if (cur.pushing || cur.pending) {
        ocPushState.value = { state: 'pushing', text: '正在推送到 OpenClash…' }
      } else if (updatedAfterSave && cur.status) {
        if (cur.status.ok) {
          ocPushState.value = { state: 'ok', text: 'OpenClash 已同步' }
          message.success(`OpenClash 自动推送成功：${cur.status.message || '已更新'}`)
        } else {
          ocPushState.value = { state: 'error', text: 'OpenClash 推送失败' }
          message.warning(`OpenClash 自动推送失败：${cur.status.message}`, { duration: 6000 })
        }
        ocClearTimer = setTimeout(() => {
          if (token === ocPollToken) ocPushState.value = null
        }, 8000)
        return
      } else if (attempt >= 2 && !isActive) {
        // Content hash unchanged or no push triggered
        ocPushState.value = null
        return
      }
      await sleep(1200)
    }

    if (token === ocPollToken && ocPushState.value?.state === 'pushing') {
      ocPushState.value = null
    }
  } catch {
    // Ignore OpenClash polling errors so they never disturb editing
  }
}

async function save(): Promise<boolean> {
  if (!profile.value) return false
  saving.value = true
  const savedAtMs = Date.now()
  try {
    const saved = await api.saveProfile(props.id, profile.value)
    setDetail(saved)
    saving.value = false
    message.success('已保存')

    // Decoupled background preview refresh
    void loadPreview().then((p) => {
      if (p?.issues.length) {
        message.warning(`已保存，但方案有 ${p.issues.length} 处错误，订阅链接不会更新。请按页面上方的提示修改。`, {
          duration: 8000,
        })
      }
    })

    // Non-blocking OpenClash push progress polling
    void trackOpenClashAutoPush(savedAtMs)
    return true
  } catch (e) {
    message.error((e as Error).message)
    saving.value = false
    return false
  }
}

async function openDiff() {
  if (!profile.value || !detail.value) return
  diffShow.value = true
  diffLoading.value = true
  diffError.value = null
  diffWarnings.value = []
  try {
    const [baseline, draft] = await Promise.all([
      preview.value ? Promise.resolve(preview.value) : api.preview(detail.value.id, previewTarget.value),
      profileExtrasApi.previewDraft(detail.value.id, profile.value, previewTarget.value),
    ])
    diffOldText.value = baseline?.content ?? ''
    diffNewText.value = draft.content ?? ''
    diffWarnings.value = draft.warnings ?? []
    if (!draft.ok && draft.errors.length) {
      diffError.value = `草稿存在错误，无法生成配置：${draft.errors.join('；')}`
    }
  } catch (e) {
    diffError.value = (e as Error).message
  } finally {
    diffLoading.value = false
  }
}

async function openSnapshots() {
  snapshotsShow.value = true
  snapshotsLoading.value = true
  try {
    snapshots.value = await profileExtrasApi.listSnapshots(props.id)
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    snapshotsLoading.value = false
  }
}

function formatTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', { hour12: false })
}

function confirmRestore(snap: ProfileSnapshotSummary) {
  dialog.warning({
    title: '回滚到历史版本',
    content: dirty.value
      ? `确定回滚到 ${formatTime(snap.created_at)} 的版本（${snap.summary}）？当前未保存的修改将被覆盖。`
      : `确定回滚到 ${formatTime(snap.created_at)} 的版本（${snap.summary}）？`,
    positiveText: '回滚',
    negativeText: '取消',
    onPositiveClick: async () => {
      restoringId.value = snap.id
      try {
        const restored = await profileExtrasApi.restoreSnapshot(props.id, snap.id)
        setDetail(restored)
        snapshotsShow.value = false
        message.success('已回滚到所选历史版本')
        void loadPreview()
      } catch (e) {
        message.error((e as Error).message)
      } finally {
        restoringId.value = null
      }
    },
  })
}

async function applyTemplate(key: string | number) {
  if (saving.value) return
  if (dirty.value && !(await save())) return
  try {
    const r = await api.applyTemplate(props.id, String(key))
    setDetail(r.profile)
    loadPreview()
    r.notes.forEach((n) => message.info(n))
    message.success('模板已套用')
  } catch (e) {
    message.error((e as Error).message)
  }
}

function onRotated(d: ProfileDetail) {
  if (detail.value) detail.value = { ...detail.value, token: d.token }
}

onBeforeRouteLeave(() => !dirty.value || window.confirm('有未保存的修改，确定离开？'))

function onBeforeUnload(e: BeforeUnloadEvent) {
  if (dirty.value) e.preventDefault()
}
onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
onUnmounted(() => {
  ocPollToken++
  if (ocClearTimer) clearTimeout(ocClearTimer)
  window.removeEventListener('beforeunload', onBeforeUnload)
})
</script>

<template>
  <NResult v-if="loadError" status="error" title="加载失败" :description="loadError">
    <template #footer>
      <NSpace justify="center">
        <NButton type="primary" @click="load">重试</NButton>
        <NButton @click="router.push({ name: 'profiles' })">返回列表</NButton>
      </NSpace>
    </template>
  </NResult>
  <NSpin v-else :show="!profile">
    <div v-if="profile && detail">
      <div ref="editbarEl" class="editbar">
        <NButton quaternary size="small" class="editbar__back" @click="router.push({ name: 'profiles' })">‹ 配置方案</NButton>
        <NInput
          v-model:value="profile.name"
          :disabled="saving"
          placeholder="方案名称"
          class="editbar__name"
          aria-label="方案名称"
        />
        <span v-if="dirty" class="status status--unsaved">未保存</span>
        <NTag
          v-if="ocPushState"
          size="small"
          :bordered="false"
          :type="ocPushState.state === 'ok' ? 'success' : ocPushState.state === 'error' ? 'error' : 'info'"
          class="oc-status"
        >
          {{ ocPushState.text }}
        </NTag>
        <div class="editbar__actions">
          <NButton :disabled="saving" @click="openSnapshots">历史版本</NButton>
          <NButton :disabled="saving || !dirty" @click="openDiff">对比变更 (Diff)</NButton>
          <NDropdown :options="templateOptions" :disabled="saving" trigger="click" @select="applyTemplate">
            <NButton :disabled="saving">套用模板</NButton>
          </NDropdown>
          <!-- 手机上保存按钮在底部保存条里 -->
          <NButton
            v-if="!isMobile"
            type="primary"
            :disabled="saving || !dirty || !profile.name.trim()"
            :loading="saving"
            @click="save"
          >
            保存
          </NButton>
        </div>
      </div>

      <NAlert
        v-if="issues.length && tab !== 'preview'"
        type="error"
        class="issues-banner"
        :title="`已保存的方案有 ${issues.length} 处错误，订阅链接会继续返回上次成功的版本`"
      >
        <IssueList :issues="issues" @goto="tab = $event" />
      </NAlert>

      <div class="surface editor" :style="{ '--editbar-h': `${editbarHeight}px` }">
        <NTabs
          v-model:value="tab"
          type="line"
          :size="isMobile ? 'medium' : 'large'"
          :tabs-padding="isMobile ? 12 : 20"
        >
          <NTabPane name="groups" :tab="tabLabel('分组', 'groups')">
            <GroupEditor v-model="profile" :nodes="nodes" :sources="sources" />
          </NTabPane>
          <NTabPane name="rules" :tab="tabLabel(`规则 ${profile.rules.length || ''}`, 'rules')">
            <RuleEditor v-model="profile" />
          </NTabPane>
          <NTabPane name="providers" :tab="tabLabel('规则集', 'providers')">
            <ProviderEditor v-model="profile" />
          </NTabPane>
          <NTabPane name="chains" :tab="tabLabel('链式代理', 'chains')">
            <ChainEditor v-model="profile" :nodes="nodes" :sources="sources" />
          </NTabPane>
          <NTabPane name="options" :tab="tabLabel('选项', 'options')">
            <ProfileOptionsEditor v-model="profile" />
          </NTabPane>
          <NTabPane name="preview" tab="预览与订阅">
            <PreviewPanel
              :profile-id="detail.id"
              :token="detail.token"
              :dirty="dirty"
              :preview="preview"
              :loading="previewLoading"
              :target="previewTarget"
              @update:target="setPreviewTarget"
              @reload="loadPreview"
              @diff="openDiff"
              @goto="tab = $event"
              @rotated="onRotated"
            />
          </NTabPane>
        </NTabs>
      </div>

      <!-- 手机：编辑栏不吸顶，有未保存修改时在底部标签栏上方给出保存条 -->
      <div v-if="isMobile && dirty" class="savebar" role="region" aria-label="保存修改">
        <span class="status status--unsaved">有未保存的修改</span>
        <NButton type="primary" :disabled="saving || !profile.name.trim()" :loading="saving" @click="save">保存</NButton>
      </div>
    </div>
  </NSpin>

  <YamlDiffModal
    v-model:show="diffShow"
    :loading="diffLoading"
    :old-text="diffOldText"
    :new-text="diffNewText"
    :error="diffError"
    :warnings="diffWarnings"
  />

  <NDrawer v-model:show="snapshotsShow" placement="right" :width="440" style="max-width: 100vw">
    <NDrawerContent title="历史版本" closable>
      <NSpin :show="snapshotsLoading">
        <NEmpty v-if="!snapshotsLoading && !snapshots.length" description="暂无历史版本快照（保存方案后会自动记录）" />
        <div v-else class="snap-list">
          <div v-for="snap in snapshots" :key="snap.id" class="snap-item">
            <div class="snap-item__meta">
              <div class="snap-item__time mono">{{ formatTime(snap.created_at) }}</div>
              <div class="snap-item__summary">{{ snap.summary || `快照 #${snap.id}` }}</div>
            </div>
            <NButton
              size="small"
              secondary
              type="warning"
              :loading="restoringId === snap.id"
              :disabled="restoringId !== null"
              @click="confirmRestore(snap)"
            >
              回滚
            </NButton>
          </div>
        </div>
      </NSpin>
    </NDrawerContent>
  </NDrawer>
</template>

<style scoped>
.editbar {
  align-items: center;
  background: var(--rf-canvas);
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin: -32px -4px 0;
  padding: 24px 4px 16px;
  position: sticky;
  top: 57px; /* 顶栏高度 + 底边 */
  z-index: 9;
}
.editbar__back {
  color: var(--rf-muted);
}
.editbar__name {
  font-size: 18px;
  font-weight: 600;
  max-width: 320px;
}
.editbar__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-left: auto;
}
.status--unsaved {
  color: var(--rf-warning);
  font-size: 13px;
}
.oc-status {
  font-size: 12px;
}
.editor {
  overflow: clip;
  padding: 0 0 20px;
}
.editor :deep(.n-tabs-nav) {
  background: var(--rf-surface);
  padding-top: 4px;
  position: sticky;
  top: calc(57px + var(--editbar-h, 74px));
  z-index: 8;
}
.issues-banner {
  margin-bottom: 16px;
}
.editor :deep(.tab-err) {
  background: var(--rf-error);
  border-radius: 9px;
  color: #fff;
  display: inline-block;
  font-size: 12px;
  line-height: 18px;
  margin-left: 6px;
  min-width: 18px;
  padding: 0 5px;
  text-align: center;
}
.editor :deep(.n-tab-pane) {
  padding: 20px 20px 0;
}
.snap-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.snap-item {
  align-items: center;
  border: 1px solid var(--rf-line);
  border-radius: 8px;
  display: flex;
  gap: 12px;
  justify-content: space-between;
  padding: 10px 12px;
}
.snap-item__meta {
  min-width: 0;
}
.snap-item__time {
  font-size: 13px;
  font-weight: 500;
}
.snap-item__summary {
  color: var(--rf-muted);
  font-size: 12px;
  margin-top: 2px;
}
@media (max-width: 860px) {
  .editbar {
    margin-top: -24px;
    padding-top: 16px;
  }
}
.savebar {
  display: none;
}

@media (max-width: 640px) {
  /* 编辑栏：返回 + 名称一行，状态 + 按钮一行；不吸顶以免占用屏幕 */
  .editbar {
    gap: 8px;
    margin: 0 0 12px;
    padding: 0;
    position: static;
  }
  .editbar__back {
    padding: 0 6px;
  }
  .editbar__name {
    flex: 1;
    font-size: 16px;
    max-width: none;
    min-width: 0;
  }
  .editbar__actions {
    width: 100%;
  }
  .editbar__actions > * {
    flex: 1;
  }
  .editbar .status--unsaved {
    display: none;
  }

  /* 编辑区：去掉外层面板，内容贴近屏幕边缘 */
  .editor {
    background: none;
    border: 0;
    padding: 0 0 72px;
  }
  .editor :deep(.n-tabs-nav) {
    background: var(--rf-canvas);
    padding-top: 0;
    top: 53px; /* 手机顶栏高度(52px) + 底边(1px) */
  }
  .editor :deep(.n-tab-pane) {
    padding: 14px 0 0;
  }

  .savebar {
    align-items: center;
    background: var(--rf-raised);
    border: 1px solid var(--rf-line);
    border-radius: 12px;
    bottom: calc(68px + env(safe-area-inset-bottom));
    box-shadow: var(--rf-shadow-pop);
    display: flex;
    justify-content: space-between;
    left: 12px;
    padding: 8px 8px 8px 14px;
    position: fixed;
    right: 12px;
    z-index: 9;
  }
}
</style>
