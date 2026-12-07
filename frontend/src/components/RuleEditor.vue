<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  NAlert,
  NButton,
  NCheckbox,
  NDrawer,
  NDrawerContent,
  NInput,
  NInputNumber,
  NModal,
  NPopover,
  NSelect,
  NSpace,
  NTag,
  useMessage,
} from 'naive-ui'
import {
  EXTENDED_MULTI_VALUE_RULE_TYPES,
  EXTENDED_RULE_TYPES,
  type ExtendedRuleType,
} from '../api/profileExtras'
import type { LibraryItem, Profile, Rule, RuleType } from '../api/types'
import { useDragSort } from '../lib/dragSort'
import { insertBeforeMatch, moveRule, newRule, parseRuleValuesWithStats, splitRuleValues, targetOptions } from '../lib/profile'
import { addLibraryRule, canUseGeoRule, type AddMode } from '../lib/ruleLibrary'
import { lintProfile } from '../lib/ruleLint'
import RuleLibraryBrowser from './RuleLibraryBrowser.vue'

const profile = defineModel<Profile>({ required: true })
const drag = useDragSort()

const NO_RESOLVE_TYPES: readonly string[] = ['IP-CIDR', 'IP-CIDR6', 'GEOIP', 'IP-ASN', 'RULE-SET']
const PLACEHOLDERS: Partial<Record<ExtendedRuleType, string>> = {
  DOMAIN: 'www.example.com',
  'DOMAIN-SUFFIX': 'example.com',
  'DOMAIN-KEYWORD': 'google',
  'DOMAIN-REGEX': '^.*\\.example\\.com$',
  'DOMAIN-WILDCARD': '*.example.com',
  'IP-CIDR': '10.0.0.0/8',
  'IP-CIDR6': '2001:db8::/32',
  'SRC-IP-CIDR': '192.168.1.0/24',
  'DST-PORT': '443',
  'IP-ASN': '13335',
  GEOSITE: 'cn',
  GEOIP: 'CN',
  'PROCESS-NAME': 'Telegram.exe',
  NETWORK: 'tcp 或 udp',
  AND: '((DOMAIN,a.com),(NETWORK,UDP))',
  OR: '((DOMAIN,a.com),(DOMAIN,b.com))',
  NOT: '((DOMAIN,a.com))',
}

const typeOptions = EXTENDED_RULE_TYPES.map((t) => ({ label: t, value: t }))
const targets = computed(() => targetOptions(profile.value).map((t) => ({ label: t, value: t })))
const providerOptions = computed(() => profile.value.rule_providers.map((p) => ({ label: p.name, value: p.name })))
const hasMatch = computed(() => profile.value.rules.some((r) => r.type === 'MATCH'))
const defaultTarget = computed(() => profile.value.groups[0]?.name ?? 'DIRECT')

const message = useMessage()
const showLibrary = ref(false)
const libraryTarget = ref<string | null>(null)
const libraryTargetValue = computed(() =>
  libraryTarget.value && targetOptions(profile.value).includes(libraryTarget.value)
    ? libraryTarget.value
    : defaultTarget.value,
)

// Static linter
const lintWarnings = computed(() => lintProfile(profile.value))
const lintWarnCount = computed(() => lintWarnings.value.filter((w) => w.severity === 'warning').length)
const lintInfoCount = computed(() => lintWarnings.value.filter((w) => w.severity === 'info').length)
const showLintDetails = ref(false)
const highlightedIndex = ref<number | null>(null)
let highlightTimer: ReturnType<typeof setTimeout> | null = null

function scrollToRule(index: number) {
  const el = document.getElementById(`rf-rule-row-${index}`)
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  highlightedIndex.value = index
  if (highlightTimer) clearTimeout(highlightTimer)
  highlightTimer = setTimeout(() => {
    highlightedIndex.value = null
  }, 2200)
}

// Selection & batch merge
const selectedIndices = ref<number[]>([])

function isSelected(index: number): boolean {
  return selectedIndices.value.includes(index)
}

function toggleSelect(index: number, checked: boolean) {
  if (checked) {
    if (!selectedIndices.value.includes(index)) {
      selectedIndices.value = [...selectedIndices.value, index].sort((a, b) => a - b)
    }
  } else {
    selectedIndices.value = selectedIndices.value.filter((x) => x !== index)
  }
}

function clearSelection() {
  selectedIndices.value = []
}

const mergeCheck = computed<{ ok: boolean; reason: string }>(() => {
  const idxs = selectedIndices.value.filter((i) => i >= 0 && i < profile.value.rules.length)
  if (idxs.length < 2) return { ok: false, reason: '请至少选择 2 条规则' }
  const first = profile.value.rules[idxs[0]]
  if (!isMulti(first.type)) return { ok: false, reason: '仅支持合并多值类型规则（如 DOMAIN-SUFFIX / IP-CIDR 等）' }
  for (let k = 1; k < idxs.length; k++) {
    const r = profile.value.rules[idxs[k]]
    if (r.type !== first.type) return { ok: false, reason: '所选规则的类型不一致' }
    if (r.target !== first.target) return { ok: false, reason: '所选规则的目标分组不一致' }
    if (Boolean(r.no_resolve) !== Boolean(first.no_resolve)) {
      return { ok: false, reason: '所选规则的 no-resolve 选项不一致' }
    }
  }
  return { ok: true, reason: '' }
})

function mergeSelected() {
  if (!mergeCheck.value.ok) {
    message.warning(mergeCheck.value.reason)
    return
  }
  const idxs = [...selectedIndices.value].sort((a, b) => a - b)
  const firstIdx = idxs[0]
  const combinedValues = splitRuleValues(idxs.flatMap((i) => profile.value.rules[i].values ?? []))
  const merged: Rule = {
    ...profile.value.rules[firstIdx],
    values: combinedValues,
  }
  const removeSet = new Set(idxs.slice(1))
  profile.value.rules = profile.value.rules
    .map((r, i) => (i === firstIdx ? merged : r))
    .filter((_, i) => !removeSet.has(i))
  selectedIndices.value = []
  message.success(`已将 ${idxs.length} 条规则合并到第 ${firstIdx + 1} 条（共 ${combinedValues.length} 个值）`)
}

// Jump to row popover state
const jumpOpenFor = ref<number | null>(null)
const jumpTargetInput = ref<number | null>(null)

const lastMovableIndex = computed(() => {
  const matchIdx = profile.value.rules.findIndex((r) => r.type === 'MATCH')
  if (matchIdx === -1) return Math.max(0, profile.value.rules.length - 1)
  return Math.max(0, matchIdx - 1)
})

function openJump(index: number) {
  jumpOpenFor.value = index
  jumpTargetInput.value = index + 1
}

function confirmJump(from: number) {
  if (jumpTargetInput.value == null) return
  const maxTo = lastMovableIndex.value
  const to = Math.max(0, Math.min(maxTo, Math.floor(jumpTargetInput.value) - 1))
  jumpOpenFor.value = null
  if (to !== from) {
    profile.value.rules = moveRule(profile.value.rules, from, to)
    clearSelection()
    scrollToRule(to)
  }
}

function pinTop(i: number) {
  if (i === 0) return
  profile.value.rules = moveRule(profile.value.rules, i, 0)
  clearSelection()
}

function pinBottom(i: number) {
  const to = lastMovableIndex.value
  if (i >= to) return
  profile.value.rules = moveRule(profile.value.rules, i, to)
  clearSelection()
}

function addFromLibrary(item: LibraryItem, mode: AddMode) {
  const result = addLibraryRule(profile.value, item, mode, libraryTargetValue.value)
  if (result.status === 'exists') {
    message.warning(`已存在：第 ${result.index + 1} 条 → ${result.target}`)
    return
  }
  profile.value = result.profile
  clearSelection()
  message.success(`已加入：${item.name} → ${result.target}`)
}

function add() {
  profile.value.rules = insertBeforeMatch(profile.value.rules, newRule(defaultTarget.value))
  clearSelection()
}

function addMatch() {
  profile.value.rules.push({ type: 'MATCH', value: '', values: [], target: defaultTarget.value, no_resolve: false })
}

function isMulti(t: string): boolean {
  return (EXTENDED_MULTI_VALUE_RULE_TYPES as readonly string[]).includes(t)
}

function setType(r: Rule, t: ExtendedRuleType) {
  if ((r.type as string) !== t) {
    // 多值类型之间切换保留已填的值；切到/离开单值类型时清空
    if (!(isMulti(r.type) && isMulti(t))) r.values = []
    r.value = ''
  }
  r.type = t as RuleType
  if (!NO_RESOLVE_TYPES.includes(t)) r.no_resolve = false
}

const MAX_INLINE_TAGS = 3

const editingRuleIndex = ref<number | null>(null)
const editingText = ref('')
const editingRule = computed(() =>
  editingRuleIndex.value !== null ? (profile.value.rules[editingRuleIndex.value] ?? null) : null,
)
const editingParsed = computed(() => parseRuleValuesWithStats(editingText.value))

function valueUnitLabel(type: string): string {
  if (type.startsWith('DOMAIN')) return '个域名'
  if (type.includes('IP-CIDR')) return '条 IP 段'
  if (type === 'DST-PORT') return '个端口'
  if (type === 'IP-ASN') return '个 ASN'
  if (type === 'PROCESS-NAME') return '个进程'
  return '项'
}

function openValuesModal(index: number) {
  const rule = profile.value.rules[index]
  if (!rule) return
  editingRuleIndex.value = index
  editingText.value = (rule.values ?? []).join('\n')
}

function closeValuesModal() {
  editingRuleIndex.value = null
  editingText.value = ''
}

function saveValuesModal() {
  const idx = editingRuleIndex.value
  const rule = idx !== null ? profile.value.rules[idx] : null
  if (!rule) {
    closeValuesModal()
    return
  }
  const { values, duplicates } = editingParsed.value
  rule.values = values
  const unit = valueUnitLabel(rule.type)
  if (duplicates > 0) {
    message.success(`已更新（已自动去重 ${duplicates} 个，共 ${values.length} ${unit}）`)
  }
  closeValuesModal()
}

function onModalKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault()
    saveValuesModal()
  }
}

function move(i: number, delta: number) {
  profile.value.rules = moveRule(profile.value.rules, i, i + delta)
  clearSelection()
}

function drop(from: number, to: number) {
  profile.value.rules = moveRule(profile.value.rules, from, to)
  clearSelection()
}

function isLastMovable(i: number) {
  const next = profile.value.rules[i + 1]
  return !next || next.type === 'MATCH'
}

function remove(i: number) {
  profile.value.rules.splice(i, 1)
  selectedIndices.value = selectedIndices.value
    .filter((x) => x !== i)
    .map((x) => (x > i ? x - 1 : x))
}
</script>

<template>
  <NSpace vertical>
    <NAlert v-if="!hasMatch" type="warning">
      规则需要以一条 MATCH 结尾（决定未匹配任何规则的流量走向）。
      <NButton text type="primary" @click="addMatch">添加 MATCH</NButton>
    </NAlert>

    <!-- Non-blocking static linter banner -->
    <div v-if="lintWarnings.length" class="lint-bar">
      <div class="lint-bar__head" @click="showLintDetails = !showLintDetails">
        <NSpace size="small" align="center">
          <NTag v-if="lintWarnCount" size="small" type="warning" :bordered="false">
            规则检查：{{ lintWarnCount }} 条警告
          </NTag>
          <NTag v-if="lintInfoCount" size="small" type="info" :bordered="false">
            {{ lintInfoCount }} 条优化建议
          </NTag>
          <span class="lint-bar__sub">非阻塞提示，不影响保存</span>
        </NSpace>
        <NButton size="tiny" quaternary>
          {{ showLintDetails ? '收起 ▲' : '展开详情 ▼' }}
        </NButton>
      </div>
      <ul v-if="showLintDetails" class="lint-list">
        <li v-for="w in lintWarnings" :key="w.id" class="lint-item">
          <NTag size="tiny" :type="w.severity === 'warning' ? 'warning' : 'info'" :bordered="false">
            {{ w.severity === 'warning' ? '警告' : '建议' }}
          </NTag>
          <div class="lint-item__body">
            <div class="lint-item__msg">{{ w.message }}</div>
            <div class="lint-item__hint">{{ w.hint }}</div>
          </div>
          <NButton
            v-if="w.ruleIndex !== undefined"
            size="tiny"
            secondary
            @click="scrollToRule(w.ruleIndex)"
          >
            定位第 {{ w.ruleIndex + 1 }} 条
          </NButton>
        </li>
      </ul>
    </div>

    <div class="rule-toolbar">
      <p class="hint">规则从上到下依次匹配，命中第一条即停止。点击序号可快速跳转到指定行。</p>
      <NSpace v-if="selectedIndices.length" size="small" align="center">
        <span class="sel-count">已选 {{ selectedIndices.length }} 条</span>
        <NButton
          size="small"
          type="primary"
          secondary
          :disabled="!mergeCheck.ok"
          :title="mergeCheck.reason"
          @click="mergeSelected"
        >
          合并选中规则
        </NButton>
        <NButton size="small" quaternary @click="clearSelection">取消选择</NButton>
      </NSpace>
    </div>

    <div
      v-for="(r, i) in profile.rules"
      :id="`rf-rule-row-${i}`"
      :key="i"
      class="edit-row"
      :class="{
        'edit-row--match': r.type === 'MATCH',
        'edit-row--highlight': highlightedIndex === i,
      }"
      v-bind="r.type === 'MATCH' ? {} : drag.row('rules', i, drop)"
    >
      <span class="slot-check">
        <NCheckbox
          v-if="r.type !== 'MATCH'"
          :checked="isSelected(i)"
          :aria-label="`选择第 ${i + 1} 条规则`"
          @update:checked="(v: boolean) => toggleSelect(i, v)"
        />
      </span>
      <span v-if="r.type === 'MATCH'" class="drag-handle drag-handle--locked" title="MATCH 固定在最后">⠿</span>
      <span v-else v-bind="drag.handle('rules', i)">⠿</span>

      <NPopover
        v-if="r.type !== 'MATCH'"
        trigger="click"
        placement="bottom-start"
        :show="jumpOpenFor === i"
        @update:show="(v: boolean) => (v ? openJump(i) : (jumpOpenFor = null))"
      >
        <template #trigger>
          <button type="button" class="idx idx--btn mono" title="点击跳转到指定行号">{{ i + 1 }}</button>
        </template>
        <div class="jump-pop">
          <span>移至第</span>
          <NInputNumber
            v-model:value="jumpTargetInput"
            size="tiny"
            :min="1"
            :max="lastMovableIndex + 1"
            style="width: 78px"
            @keyup.enter="confirmJump(i)"
          />
          <span>行</span>
          <NButton size="tiny" type="primary" @click="confirmJump(i)">跳转</NButton>
        </div>
      </NPopover>
      <span v-else class="idx mono">{{ i + 1 }}</span>

      <NSelect
        :value="r.type"
        :options="typeOptions"
        filterable
        class="rule-type"
        @update:value="(v: unknown) => setType(r, v as ExtendedRuleType)"
      />
      <NSelect
        v-if="r.type === 'RULE-SET'"
        :value="r.value || null"
        :options="providerOptions"
        filterable
        placeholder="选择规则集"
        class="value-field"
        @update:value="(v: unknown) => (r.value = String(v ?? ''))"
      />
      <div
        v-else-if="isMulti(r.type)"
        class="value-field values-cell"
        role="button"
        tabindex="0"
        :aria-label="`编辑第 ${i + 1} 条规则的值，当前共 ${r.values.length} 项`"
        @click="openValuesModal(i)"
        @keydown.enter.prevent="openValuesModal(i)"
        @keydown.space.prevent="openValuesModal(i)"
      >
        <template v-if="r.values.length">
          <NTag
            v-for="(val, vi) in r.values.slice(0, MAX_INLINE_TAGS)"
            :key="`${vi}-${val}`"
            size="small"
            :bordered="false"
            class="values-tag mono"
            :title="val"
          >
            {{ val }}
          </NTag>
          <NPopover
            v-if="r.values.length > MAX_INLINE_TAGS"
            trigger="hover"
            placement="bottom-start"
            :delay="120"
            style="max-width: 360px"
          >
            <template #trigger>
              <NTag
                size="small"
                type="info"
                :bordered="false"
                class="values-more mono"
              >
                +{{ r.values.length - MAX_INLINE_TAGS }}
              </NTag>
            </template>
            <div class="values-preview">
              <div class="values-preview__head">
                共 {{ r.values.length }} {{ valueUnitLabel(r.type) }}（点击行内编辑）
              </div>
              <ul class="values-preview__list mono">
                <li v-for="(val, vi) in r.values" :key="`${vi}-${val}`">{{ val }}</li>
              </ul>
            </div>
          </NPopover>
        </template>
        <span v-else class="values-placeholder mono">
          {{ PLACEHOLDERS[r.type as ExtendedRuleType] ?? '' }}（点击批量编辑）
        </span>
      </div>
      <NInput
        v-else-if="r.type !== 'MATCH'"
        v-model:value="r.value"
        class="mono value-field"
        :placeholder="PLACEHOLDERS[r.type as ExtendedRuleType]"
      />
      <span v-else class="match-text value-field">其余所有流量</span>

      <span class="arrow" aria-hidden="true">→</span>
      <NSelect
        :value="r.target"
        :options="targets"
        filterable
        class="rule-target"
        @update:value="(v: unknown) => (r.target = v as string)"
      />
      <span class="slot-opt">
        <NCheckbox v-if="NO_RESOLVE_TYPES.includes(r.type)" v-model:checked="r.no_resolve">no-resolve</NCheckbox>
      </span>
      <span class="slot-move">
        <template v-if="r.type !== 'MATCH'">
          <NButton size="tiny" quaternary :disabled="i === 0" title="置顶" @click="pinTop(i)">⤒</NButton>
          <NButton size="tiny" quaternary :disabled="i === 0" title="上移" @click="move(i, -1)">↑</NButton>
          <NButton size="tiny" quaternary :disabled="isLastMovable(i)" title="下移" @click="move(i, 1)">↓</NButton>
          <NButton size="tiny" quaternary :disabled="isLastMovable(i)" title="置底" @click="pinBottom(i)">⤓</NButton>
        </template>
      </span>
      <NButton size="tiny" quaternary type="error" class="rule-remove" @click="remove(i)">✕</NButton>
    </div>

    <div class="add-row">
      <NButton dashed class="add-row__main" @click="add">添加规则（插在 MATCH 之前）</NButton>
      <NButton dashed @click="showLibrary = true">从规则库添加</NButton>
    </div>
  </NSpace>

  <NModal
    :show="editingRule !== null"
    preset="card"
    :title="editingRule && editingRuleIndex !== null ? `编辑第 ${editingRuleIndex + 1} 条规则 · ${editingRule.type}` : '批量编辑规则值'"
    style="width: 560px; max-width: 94vw"
    :mask-closable="true"
    @update:show="(v: boolean) => { if (!v) closeValuesModal() }"
  >
    <div v-if="editingRule" class="values-modal" @keydown="onModalKeydown">
      <div class="values-modal__meta">
        <span>每行一个，也支持逗号 / 分号直接批量粘贴；保存时自动 trim、去空行、去重。</span>
        <NTag size="small" :bordered="false">→ {{ editingRule.target }}</NTag>
      </div>
      <NInput
        v-model:value="editingText"
        type="textarea"
        class="mono"
        :autosize="{ minRows: 8, maxRows: 18 }"
        :placeholder="`例如：\n${PLACEHOLDERS[editingRule.type as ExtendedRuleType] ?? 'example.com'}`"
        autofocus
      />
      <div class="values-modal__stats">
        <span>
          共 <strong>{{ editingParsed.values.length }}</strong> {{ valueUnitLabel(editingRule.type) }}
        </span>
        <span v-if="editingParsed.duplicates > 0" class="values-modal__dedup">
          · 已自动去重 {{ editingParsed.duplicates }} 个
        </span>
        <span class="values-modal__shortcut">Ctrl/⌘ + Enter 保存</span>
      </div>
    </div>
    <template #footer>
      <NSpace justify="end">
        <NButton @click="closeValuesModal">取消</NButton>
        <NButton type="primary" @click="saveValuesModal">保存</NButton>
      </NSpace>
    </template>
  </NModal>

  <NDrawer v-model:show="showLibrary" placement="right" :width="760" style="max-width: 100vw">
    <NDrawerContent title="从规则库添加" closable>
      <RuleLibraryBrowser>
        <template #actions="{ item }">
          <span class="lib-label">目标</span>
          <NSelect
            :value="libraryTargetValue"
            :options="targets"
            size="small"
            style="width: 160px"
            @update:value="(v: unknown) => (libraryTarget = v as string)"
          />
          <NButton size="small" type="primary" @click="addFromLibrary(item, 'rule-set')">加入为 RULE-SET</NButton>
          <NButton
            size="small"
            :disabled="!canUseGeoRule(item)"
            :title="canUseGeoRule(item) ? '' : '精简规则只能以规则集方式加入'"
            @click="addFromLibrary(item, 'geo')"
          >
            {{ item.category === 'geoip' ? '用 GEOIP 规则' : '用 GEOSITE 规则' }}
          </NButton>
        </template>
      </RuleLibraryBrowser>
    </NDrawerContent>
  </NDrawer>
</template>

<style scoped>
.lint-bar {
  background: var(--rf-tint);
  border: 1px solid var(--rf-line);
  border-radius: 8px;
  overflow: hidden;
}
.lint-bar__head {
  align-items: center;
  cursor: pointer;
  display: flex;
  gap: 8px;
  justify-content: space-between;
  padding: 8px 12px;
  user-select: none;
}
.lint-bar__sub {
  color: var(--rf-muted);
  font-size: 12px;
}
.lint-list {
  border-top: 1px solid var(--rf-line);
  list-style: none;
  margin: 0;
  padding: 8px 12px;
}
.lint-item {
  align-items: center;
  display: flex;
  gap: 10px;
  padding: 5px 0;
}
.lint-item + .lint-item {
  border-top: 1px dashed var(--rf-line);
}
.lint-item__body {
  flex: 1;
  min-width: 0;
}
.lint-item__msg {
  font-size: 13px;
}
.lint-item__hint {
  color: var(--rf-muted);
  font-size: 12px;
  margin-top: 2px;
}
.rule-toolbar {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  justify-content: space-between;
}
.sel-count {
  color: var(--rf-muted);
  font-size: 13px;
}
.rule-type,
.rule-target {
  width: 170px;
}
.add-row {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}
.add-row__main {
  flex: 1;
}
.lib-label {
  color: var(--rf-muted);
  font-size: 13px;
}
.hint {
  color: var(--rf-muted);
  font-size: 13px;
  margin: 0;
}
.slot-check {
  display: inline-flex;
  justify-content: center;
  width: 20px;
}
.idx {
  color: var(--rf-faint);
  text-align: right;
  width: 28px;
}
.idx--btn {
  background: transparent;
  border: 0;
  border-radius: 4px;
  cursor: pointer;
  font-size: inherit;
  padding: 2px 4px;
}
.idx--btn:hover {
  background: var(--rf-tint);
  color: var(--rf-text);
}
.jump-pop {
  align-items: center;
  display: flex;
  font-size: 12px;
  gap: 6px;
}
.arrow {
  color: var(--rf-faint);
}
.match-text {
  color: var(--rf-muted);
}
/* 值输入框占满行内剩余宽度；列表态强制单行不撑高 */
.value-field {
  flex: 1 1 220px;
  min-width: 220px;
}
.values-cell {
  align-items: center;
  background: var(--rf-surface);
  border: 1px solid var(--rf-line);
  border-radius: 6px;
  box-sizing: border-box;
  cursor: pointer;
  display: flex;
  flex-wrap: nowrap;
  gap: 6px;
  height: 34px;
  overflow: hidden;
  padding: 0 8px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}
.values-cell:hover,
.values-cell:focus-visible {
  border-color: var(--rf-accent, #18a058);
  outline: none;
}
.values-tag {
  flex: 0 1 auto;
  max-width: 180px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.values-tag :deep(.n-tag__content) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.values-more {
  flex-shrink: 0;
  font-weight: 600;
}
.values-placeholder {
  color: var(--rf-faint);
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.values-preview__head {
  color: var(--rf-muted);
  font-size: 12px;
  margin-bottom: 6px;
}
.values-preview__list {
  font-size: 12px;
  line-height: 1.6;
  list-style: none;
  margin: 0;
  max-height: 240px;
  overflow-y: auto;
  padding: 0;
  word-break: break-all;
}
.values-modal {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.values-modal__meta {
  align-items: center;
  color: var(--rf-muted);
  display: flex;
  font-size: 12px;
  gap: 8px;
  justify-content: space-between;
}
.values-modal__stats {
  align-items: center;
  color: var(--rf-muted);
  display: flex;
  flex-wrap: wrap;
  font-size: 12px;
  gap: 6px;
}
.values-modal__dedup {
  color: var(--rf-warning, #f0a020);
  font-weight: 500;
}
.values-modal__shortcut {
  color: var(--rf-faint);
  margin-left: auto;
}
/* 右侧固定占位，保证各行的目标分组上下对齐 */
.slot-opt {
  width: 96px;
}
.slot-move {
  display: inline-flex;
  gap: 1px;
  width: 104px;
}
.edit-row--match {
  background: var(--rf-tint);
  border-radius: 6px;
}
.edit-row--highlight {
  background: rgba(245, 158, 11, 0.16);
  border-radius: 6px;
  transition: background 0.3s;
}

/* 手机：每条规则分三行——序号/类型/操作，值，→ 目标 */
@media (max-width: 640px) {
  .edit-row {
    border: 1px solid var(--rf-line);
    border-radius: 10px;
    gap: 8px 6px;
    margin-bottom: 8px;
    padding: 10px;
  }
  .edit-row:last-of-type {
    border-bottom: 1px solid var(--rf-line);
  }
  .slot-check {
    order: 0;
  }
  .idx {
    order: 1;
    text-align: left;
    width: auto;
  }
  .rule-type {
    flex: 1;
    min-width: 0;
    order: 2;
    width: auto;
  }
  .slot-move {
    order: 3;
    width: auto;
  }
  .rule-remove {
    order: 4;
  }
  .value-field {
    flex: 1 1 100%;
    min-width: 0;
    order: 5;
  }
  .match-text {
    font-size: 13px;
  }
  .arrow {
    order: 6;
  }
  .rule-target {
    flex: 1;
    min-width: 0;
    order: 7;
    width: auto;
  }
  .slot-opt {
    order: 8;
    width: auto;
  }
  .slot-opt:empty {
    display: none;
  }
  .add-row {
    flex-direction: column;
  }
}
</style>
