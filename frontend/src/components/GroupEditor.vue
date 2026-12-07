<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  NButton,
  NCard,
  NEmpty,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NSpace,
  NTag,
  NText,
  useDialog,
  useMessage,
} from 'naive-ui'
import type { ExtendedProxyGroup } from '../api/profileExtras'
import type { FilterMember, GroupType, LoadBalanceStrategy, Member, NodeItem, Profile, Source } from '../api/types'
import { useDragSort } from '../lib/dragSort'
import { BUILTIN_TARGETS, memberLabel, moveItem, nodeLabel, newGroup, renameGroup, reorder, sameMember } from '../lib/profile'
import FilterForm from './FilterForm.vue'

const profile = defineModel<Profile>({ required: true })
const props = defineProps<{ nodes: NodeItem[]; sources: Source[] }>()
const message = useMessage()
const dialog = useDialog()
const drag = useDragSort()

const GROUP_TYPES = [
  { label: '手动选择', value: 'select' },
  { label: '自动测速', value: 'url-test' },
  { label: '故障转移', value: 'fallback' },
  { label: '负载均衡', value: 'load-balance' },
]

const LOAD_BALANCE_STRATEGIES: { label: string; value: LoadBalanceStrategy }[] = [
  { label: '一致性哈希 (consistent-hashing)', value: 'consistent-hashing' },
  { label: '轮询 (round-robin)', value: 'round-robin' },
  { label: '粘性会话 (sticky-sessions)', value: 'sticky-sessions' },
]

const TRI_BOOL_OPTIONS = [
  { label: '默认', value: 'default' },
  { label: '开启', value: 'true' },
  { label: '关闭', value: 'false' },
]

const groups = computed(() => profile.value.groups as ExtendedProxyGroup[])
const nodeMap = computed(() => new Map(props.nodes.map((n) => [n.id, n])))
const sourceMap = computed(() => new Map(props.sources.map((s) => [s.id, s])))
const nodeOptions = computed(() =>
  props.nodes.map((n) => ({ label: nodeLabel(n, sourceMap.value), value: n.id })),
)

const drafts = ref<Record<number, string>>({})
const filterFor = ref<number | null>(null)

// Collapsible state for group cards and per-group advanced options
const expanded = ref<Record<string, boolean>>({})
const advancedOpen = ref<Record<string, boolean>>({})
let initializedCollapse = false

function initCollapseState() {
  const gs = profile.value.groups
  const totalMembers = gs.reduce((sum, g) => sum + g.members.length, 0)
  const shouldExpand = gs.length <= 4 && totalMembers <= 40
  const next: Record<string, boolean> = {}
  for (const g of gs) {
    next[g.name] = shouldExpand
  }
  expanded.value = next
  initializedCollapse = true
}

watch(
  () => profile.value.groups.length,
  (len) => {
    if (!initializedCollapse && len > 0) {
      initCollapseState()
    }
  },
  { immediate: true },
)

function isExpanded(name: string): boolean {
  return Boolean(expanded.value[name])
}

function toggleGroup(name: string) {
  expanded.value[name] = !expanded.value[name]
}

function expandAll() {
  const next: Record<string, boolean> = {}
  for (const g of profile.value.groups) next[g.name] = true
  expanded.value = next
}

function collapseAll() {
  expanded.value = {}
}

const allExpanded = computed(
  () => profile.value.groups.length > 0 && profile.value.groups.every((g) => expanded.value[g.name]),
)

function hasAdvancedSet(g: ExtendedProxyGroup): boolean {
  return (
    g.timeout != null ||
    g.lazy != null ||
    g.hidden != null ||
    Boolean(g.icon) ||
    g.disable_udp != null ||
    g.max_failed_times != null
  )
}

function triValue(v: boolean | null | undefined): string {
  if (v === true) return 'true'
  if (v === false) return 'false'
  return 'default'
}

function parseTriValue(v: string): boolean | null {
  if (v === 'true') return true
  if (v === 'false') return false
  return null
}

function groupOptions(self: string) {
  return profile.value.groups.filter((g) => g.name !== self).map((g) => ({ label: g.name, value: g.name }))
}

function tagType(m: Member) {
  return ({ node: 'default', group: 'info', builtin: 'warning', filter: 'success' } as const)[m.kind]
}

function commitRename(index: number) {
  const draft = drafts.value[index]
  delete drafts.value[index]
  if (draft === undefined) return
  const old = profile.value.groups[index].name
  const name = draft.trim()
  if (name === old) return
  if (!name) {
    message.error('分组名不能为空')
    return
  }
  if ((BUILTIN_TARGETS as readonly string[]).includes(name) || profile.value.groups.some((g) => g.name === name)) {
    message.error(`分组名「${name}」已存在或是保留名`)
    return
  }
  const wasExpanded = Boolean(expanded.value[old])
  const wasAdv = Boolean(advancedOpen.value[old])
  delete expanded.value[old]
  delete advancedOpen.value[old]
  expanded.value[name] = wasExpanded
  advancedOpen.value[name] = wasAdv
  profile.value = renameGroup(profile.value, old, name)
}

function addGroup() {
  let i = profile.value.groups.length + 1
  while (profile.value.groups.some((g) => g.name === `分组 ${i}`)) i++
  const g = newGroup(`分组 ${i}`)
  profile.value.groups.push(g)
  expanded.value[g.name] = true
}

function moveGroup(index: number, delta: number) {
  profile.value.groups = moveItem(profile.value.groups, index, delta)
}

function dropGroup(from: number, to: number) {
  profile.value.groups = reorder(profile.value.groups, from, to)
}

function removeGroup(index: number) {
  const name = profile.value.groups[index].name
  const p = profile.value
  const refs =
    p.groups.filter((g) => g.members.some((m) => m.kind === 'group' && m.name === name)).length +
    p.rules.filter((r) => r.target === name).length +
    p.chains.filter((c) => c.via.kind === 'group' && c.via.name === name).length
  dialog.warning({
    title: '删除分组',
    content: refs
      ? `「${name}」仍被 ${refs} 处引用（分组成员 / 规则 / 链式代理），删除后需要修改这些引用，否则预览会报错。确定删除？`
      : `确定删除分组「${name}」？`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => {
      profile.value.groups.splice(index, 1)
      delete expanded.value[name]
      delete advancedOpen.value[name]
    },
  })
}

function addMember(index: number, m: Member) {
  const g = profile.value.groups[index]
  if (g.members.some((x) => sameMember(x, m))) {
    message.warning('该成员已在分组中')
    return
  }
  g.members.push(m)
}

function moveMember(index: number, mi: number, delta: number) {
  const g = profile.value.groups[index]
  g.members = moveItem(g.members, mi, delta)
}

function dropMember(index: number, from: number, to: number) {
  const g = profile.value.groups[index]
  g.members = reorder(g.members, from, to)
}

function removeMember(index: number, mi: number) {
  profile.value.groups[index].members.splice(mi, 1)
}

function submitFilter(f: FilterMember) {
  if (filterFor.value !== null) addMember(filterFor.value, f)
  filterFor.value = null
}
</script>

<template>
  <NSpace vertical>
    <div v-if="groups.length" class="group-toolbar">
      <span class="group-toolbar__meta">共 {{ groups.length }} 个分组</span>
      <NSpace size="small">
        <NButton size="small" secondary :disabled="allExpanded" @click="expandAll">全部展开</NButton>
        <NButton size="small" secondary @click="collapseAll">全部折叠</NButton>
      </NSpace>
    </div>

    <NEmpty v-if="!groups.length" description="还没有分组：可以「套用模板」，或在下方新建" />

    <NCard
      v-for="(g, i) in groups"
      :key="i"
      size="small"
      class="group"
      :class="{ 'group--collapsed': !isExpanded(g.name) }"
      embedded
      v-bind="drag.row('groups', i, dropGroup)"
    >
      <template #header>
        <div class="group__head">
          <span v-bind="drag.handle('groups', i)">⠿</span>
          <NButton
            size="tiny"
            quaternary
            class="group__toggle"
            :title="isExpanded(g.name) ? '折叠分组' : '展开分组'"
            @click="toggleGroup(g.name)"
          >
            {{ isExpanded(g.name) ? '▾' : '▸' }}
          </NButton>
          <NInput
            :value="drafts[i] ?? g.name"
            class="group__name"
            aria-label="分组名"
            @update:value="(v: string) => (drafts[i] = v)"
            @blur="commitRename(i)"
            @keyup.enter="commitRename(i)"
          />
          <NSelect
            :value="g.type"
            :options="GROUP_TYPES"
            class="group__type"
            @update:value="(v: unknown) => (g.type = v as GroupType)"
          />
          <NTag size="small" :bordered="false" class="group__count" @click="toggleGroup(g.name)">
            {{ g.members.length }} 项
          </NTag>
        </div>
      </template>
      <template #header-extra>
        <NSpace size="small" :wrap="false">
          <NButton size="small" quaternary :disabled="i === 0" title="上移" @click="moveGroup(i, -1)">上移</NButton>
          <NButton size="small" quaternary :disabled="i === groups.length - 1" title="下移" @click="moveGroup(i, 1)">下移</NButton>
          <NButton size="small" quaternary type="error" @click="removeGroup(i)">删除</NButton>
        </NSpace>
      </template>

      <template v-if="isExpanded(g.name)">
        <div v-if="g.type !== 'select'" class="probe">
          <span class="edit-row__label">测速地址</span>
          <NInput v-model:value="g.url" size="small" class="mono probe__url" />
          <span class="edit-row__label">间隔</span>
          <NInputNumber
            :value="g.interval"
            :min="10"
            size="small"
            style="width: 110px"
            @update:value="(v: number | null) => (g.interval = v ?? 300)"
          >
            <template #suffix>秒</template>
          </NInputNumber>
          <template v-if="g.type === 'url-test'">
            <span class="edit-row__label">容差</span>
            <NInputNumber
              :value="g.tolerance"
              :min="0"
              size="small"
              style="width: 120px"
              @update:value="(v: number | null) => (g.tolerance = v ?? 50)"
            >
              <template #suffix>毫秒</template>
            </NInputNumber>
          </template>
          <template v-if="g.type === 'load-balance'">
            <span class="edit-row__label">策略</span>
            <NSelect
              :value="g.strategy ?? 'consistent-hashing'"
              :options="LOAD_BALANCE_STRATEGIES"
              size="small"
              style="width: 240px"
              @update:value="(v: unknown) => (g.strategy = v as LoadBalanceStrategy)"
            />
          </template>
        </div>

        <div class="adv-wrap">
          <NButton
            size="tiny"
            quaternary
            class="adv-toggle"
            @click="advancedOpen[g.name] = !advancedOpen[g.name]"
          >
            {{ advancedOpen[g.name] ? '▾ 高级选项' : '▸ 高级选项' }}
            <span v-if="hasAdvancedSet(g)" class="adv-dot" title="已配置高级选项">•</span>
          </NButton>
          <div v-if="advancedOpen[g.name]" class="adv-panel">
            <div class="adv-field">
              <span class="edit-row__label">超时 (timeout)</span>
              <NInputNumber
                :value="g.timeout ?? null"
                :min="100"
                clearable
                size="small"
                placeholder="默认"
                style="width: 125px"
                @update:value="(v: number | null) => (g.timeout = v)"
              >
                <template #suffix>ms</template>
              </NInputNumber>
            </div>
            <div class="adv-field">
              <span class="edit-row__label">最大失败次数</span>
              <NInputNumber
                :value="g.max_failed_times ?? null"
                :min="1"
                clearable
                size="small"
                placeholder="默认"
                style="width: 105px"
                @update:value="(v: number | null) => (g.max_failed_times = v)"
              />
            </div>
            <div class="adv-field">
              <span class="edit-row__label">延迟测速 (lazy)</span>
              <NSelect
                :value="triValue(g.lazy)"
                :options="TRI_BOOL_OPTIONS"
                size="small"
                style="width: 96px"
                @update:value="(v: unknown) => (g.lazy = parseTriValue(String(v)))"
              />
            </div>
            <div class="adv-field">
              <span class="edit-row__label">隐藏 (hidden)</span>
              <NSelect
                :value="triValue(g.hidden)"
                :options="TRI_BOOL_OPTIONS"
                size="small"
                style="width: 96px"
                @update:value="(v: unknown) => (g.hidden = parseTriValue(String(v)))"
              />
            </div>
            <div class="adv-field">
              <span class="edit-row__label">禁用 UDP</span>
              <NSelect
                :value="triValue(g.disable_udp)"
                :options="TRI_BOOL_OPTIONS"
                size="small"
                style="width: 96px"
                @update:value="(v: unknown) => (g.disable_udp = parseTriValue(String(v)))"
              />
            </div>
            <div class="adv-field adv-field--wide">
              <span class="edit-row__label">图标 (icon)</span>
              <NInput
                :value="g.icon ?? ''"
                size="small"
                clearable
                class="mono"
                placeholder="https://... (可选)"
                @update:value="(v: string) => (g.icon = v.trim() ? v : null)"
              />
            </div>
          </div>
        </div>

        <div
          v-for="(m, mi) in g.members"
          :key="mi"
          class="member"
          v-bind="drag.row(`members:${i}`, mi, (from, to) => dropMember(i, from, to))"
        >
          <span v-bind="drag.handle(`members:${i}`, mi)">⠿</span>
          <span class="member__idx mono">{{ mi + 1 }}</span>
          <NTag size="small" :bordered="false" :type="tagType(m)">{{ memberLabel(m, nodeMap, sourceMap) }}</NTag>
          <NSpace size="small" class="member__ops" :wrap="false">
            <NButton size="tiny" quaternary @click="moveMember(i, mi, -1)">↑</NButton>
            <NButton size="tiny" quaternary @click="moveMember(i, mi, 1)">↓</NButton>
            <NButton size="tiny" quaternary type="error" @click="removeMember(i, mi)">✕</NButton>
          </NSpace>
        </div>
        <NText v-if="!g.members.length" depth="3" class="member-empty">暂无成员（空分组在生成配置时会自动加入 DIRECT）</NText>

        <div class="adders">
          <NSelect
            :value="null"
            :options="nodeOptions"
            filterable
            placeholder="添加节点"
            size="small"
            class="adders__node"
            @update:value="(v: unknown) => addMember(i, { kind: 'node', node_id: v as number })"
          />
          <NSelect
            :value="null"
            :options="groupOptions(g.name)"
            placeholder="添加分组"
            size="small"
            class="adders__group"
            @update:value="(v: unknown) => addMember(i, { kind: 'group', name: v as string })"
          />
          <NButton size="small" secondary @click="addMember(i, { kind: 'builtin', name: 'DIRECT' })">+ DIRECT</NButton>
          <NButton size="small" secondary @click="addMember(i, { kind: 'builtin', name: 'REJECT' })">+ REJECT</NButton>
          <NButton size="small" secondary type="primary" @click="filterFor = i">+ 过滤器</NButton>
        </div>
      </template>
    </NCard>
    <NButton dashed block @click="addGroup">新建分组</NButton>
  </NSpace>

  <NModal
    :show="filterFor !== null"
    preset="card"
    title="添加过滤器（按名称动态匹配节点，机场更新后自动跟随）"
    style="width: 600px"
    @update:show="(v: boolean) => { if (!v) filterFor = null }"
  >
    <FilterForm :sources="sources" @submit="submitFilter" />
  </NModal>
</template>

<style scoped>
.group-toolbar {
  align-items: center;
  display: flex;
  justify-content: space-between;
}
.group-toolbar__meta {
  color: var(--rf-muted);
  font-size: 13px;
}
.group {
  border-radius: 10px;
}
.group--collapsed :deep(.n-card__content) {
  display: none;
}
.group__head {
  align-items: center;
  display: flex;
  gap: 8px;
}
.group__toggle {
  color: var(--rf-muted);
  padding: 0 4px;
}
.group__name {
  width: 200px;
}
.group__type {
  width: 130px;
}
.group__count {
  cursor: pointer;
}
.probe__url {
  width: 300px;
}
.adders__node {
  width: 260px;
}
.adders__group {
  width: 160px;
}
.group + .group {
  margin-top: 4px;
}
.probe {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}
.adv-wrap {
  margin-bottom: 10px;
}
.adv-toggle {
  color: var(--rf-muted);
  font-size: 12px;
}
.adv-dot {
  color: var(--rf-accent, #18a058);
  font-weight: 700;
  margin-left: 4px;
}
.adv-panel {
  align-items: center;
  background: var(--rf-surface);
  border: 1px dashed var(--rf-line);
  border-radius: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  margin-top: 6px;
  padding: 10px 12px;
}
.adv-field {
  align-items: center;
  display: inline-flex;
  gap: 6px;
}
.adv-field--wide {
  flex: 1 1 260px;
  min-width: 220px;
}
.member {
  align-items: center;
  border-radius: 6px;
  display: flex;
  gap: 10px;
  max-width: 620px;
  padding: 3px 4px;
}
.member:hover {
  background: var(--rf-surface);
}
.member__idx {
  color: var(--rf-faint);
  text-align: right;
  width: 20px;
}
.member__ops {
  margin-left: auto;
  opacity: 0.35;
  transition: opacity 0.15s;
}
.member:hover .member__ops,
.member:focus-within .member__ops {
  opacity: 1;
}
.member-empty {
  display: block;
  padding: 4px 0;
}
.adders {
  border-top: 1px dashed var(--rf-line);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
  padding-top: 10px;
}

@media (max-width: 640px) {
  /* 标题行：名称占满剩余宽度；上移/下移/删除换到下一行右侧 */
  .group :deep(.n-card-header) {
    flex-wrap: wrap;
    gap: 6px;
  }
  .group :deep(.n-card-header__main) {
    flex: 1 1 100%;
    min-width: 0;
  }
  .group :deep(.n-card-header__extra) {
    margin-left: auto;
  }
  .group__name {
    flex: 1;
    min-width: 0;
    width: auto;
  }
  .group__type {
    flex: none;
    width: 116px;
  }
  .probe__url {
    width: 100%;
  }
  .member {
    gap: 6px;
  }
  .member :deep(.n-tag) {
    max-width: calc(100vw - 190px);
  }
  .member :deep(.n-tag__content) {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  /* 触屏没有悬停：操作按钮始终可见 */
  .member__ops {
    opacity: 1;
  }
  .adders__node,
  .adders__group {
    flex: 1 1 100%;
    width: auto;
  }
}
</style>
