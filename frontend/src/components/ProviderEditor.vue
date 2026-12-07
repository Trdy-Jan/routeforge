<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  NButton,
  NCheckbox,
  NEmpty,
  NInput,
  NInputNumber,
  NSelect,
  NSpace,
  NTooltip,
  useDialog,
  useMessage,
} from 'naive-ui'
import type { ExtendedRuleProvider } from '../api/profileExtras'
import type { Profile, RuleProvider } from '../api/types'

const profile = defineModel<Profile>({ required: true })
const message = useMessage()
const dialog = useDialog()

const PROVIDER_TYPES = [
  { label: 'HTTP', value: 'http' },
  { label: '内联', value: 'inline' },
]
const BEHAVIORS = [
  { label: '域名 domain', value: 'domain' },
  { label: 'IP 段 ipcidr', value: 'ipcidr' },
  { label: '混合 classical', value: 'classical' },
]
const FORMATS = [
  { label: 'mrs', value: 'mrs' },
  { label: 'yaml', value: 'yaml' },
  { label: 'text', value: 'text' },
]

const drafts = ref<Record<number, string>>({})
const payloadDrafts = ref<Record<number, string>>({})

const providers = computed(() => profile.value.rule_providers as ExtendedRuleProvider[])

const proxyOptions = computed(() => [
  { label: 'DIRECT', value: 'DIRECT' },
  ...profile.value.groups.map((g) => ({ label: g.name, value: g.name })),
])

function usage(name: string): number {
  return profile.value.rules.filter((r) => r.type === 'RULE-SET' && r.value === name).length
}

const unusedCount = computed(() => providers.value.filter((p) => usage(p.name) === 0).length)

function cleanupUnused() {
  const count = unusedCount.value
  if (count === 0) return
  profile.value.rule_providers = profile.value.rule_providers.filter((p) => usage(p.name) > 0)
  drafts.value = {}
  payloadDrafts.value = {}
  message.success(`已清理 ${count} 个未引用规则集`)
}

function add() {
  let i = profile.value.rule_providers.length + 1
  while (profile.value.rule_providers.some((p) => p.name === `ruleset-${i}`)) i++
  const item: ExtendedRuleProvider = {
    name: `ruleset-${i}`,
    type: 'http',
    behavior: 'domain',
    format: 'mrs',
    url: '',
    interval: 86400,
    payload: [],
    proxy: null,
  }
  profile.value.rule_providers.push(item)
}

function setProviderType(p: ExtendedRuleProvider, index: number, type: 'http' | 'inline') {
  p.type = type
  if (type === 'inline') {
    if (!Array.isArray(p.payload)) p.payload = []
    payloadDrafts.value[index] = p.payload.join('\n')
  } else {
    delete payloadDrafts.value[index]
  }
}

function getPayloadText(p: ExtendedRuleProvider, index: number): string {
  if (payloadDrafts.value[index] !== undefined) return payloadDrafts.value[index]
  return (p.payload ?? []).join('\n')
}

function onPayloadInput(p: ExtendedRuleProvider, index: number, val: string) {
  payloadDrafts.value[index] = val
  p.payload = val
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
}

function onPayloadBlur(p: ExtendedRuleProvider, index: number) {
  delete payloadDrafts.value[index]
  p.payload = (p.payload ?? []).map((line) => line.trim()).filter(Boolean)
}

function commitRename(index: number) {
  const draft = drafts.value[index]
  delete drafts.value[index]
  if (draft === undefined) return
  const old = profile.value.rule_providers[index].name
  const name = draft.trim()
  if (name === old) return
  if (!name || profile.value.rule_providers.some((p) => p.name === name)) {
    message.error(`规则集名称「${name}」为空或已存在`)
    return
  }
  profile.value.rule_providers[index].name = name
  for (const r of profile.value.rules) {
    if (r.type === 'RULE-SET' && r.value === old) r.value = name
  }
}

function remove(index: number) {
  const p = profile.value.rule_providers[index]
  const used = usage(p.name)
  dialog.warning({
    title: '删除规则集',
    content: used ? `「${p.name}」被 ${used} 条规则引用，删除后预览会报错。确定删除？` : `确定删除「${p.name}」？`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => {
      profile.value.rule_providers.splice(index, 1)
      delete drafts.value[index]
      delete payloadDrafts.value[index]
    },
  })
}
</script>

<template>
  <NSpace vertical>
    <div class="pv-toolbar">
      <p class="hint">规则集是远程或内联维护的规则列表，在「规则」中用 RULE-SET 类型引用。mrs 格式只支持 domain 和 ipcidr。</p>
      <NSpace size="medium" align="center">
        <NCheckbox
          :checked="Boolean(profile.use_jsdelivr)"
          @update:checked="(v: boolean) => (profile.use_jsdelivr = v)"
        >
          使用 jsDelivr CDN 加速 GitHub 规则集地址
        </NCheckbox>
        <NButton
          size="small"
          secondary
          type="warning"
          :disabled="unusedCount === 0"
          @click="cleanupUnused"
        >
          清理未引用规则集（{{ unusedCount }}）
        </NButton>
      </NSpace>
    </div>

    <NEmpty v-if="!providers.length" description="还没有规则集" />

    <div v-for="(p, i) in providers" :key="i" class="pv-card">
      <div class="pv-row">
        <NInput
          :value="drafts[i] ?? p.name"
          class="pv-name"
          aria-label="规则集名称"
          @update:value="(v: string) => (drafts[i] = v)"
          @blur="commitRename(i)"
          @keyup.enter="commitRename(i)"
        />
        <NSelect
          :value="p.type ?? 'http'"
          :options="PROVIDER_TYPES"
          class="pv-type"
          aria-label="来源类型"
          @update:value="(v: unknown) => setProviderType(p, i, v as 'http' | 'inline')"
        />
        <NSelect
          :value="p.behavior"
          :options="BEHAVIORS"
          class="pv-behavior"
          @update:value="(v: unknown) => (p.behavior = v as RuleProvider['behavior'])"
        />
        <template v-if="(p.type ?? 'http') === 'http'">
          <NSelect
            :value="p.format"
            :options="FORMATS"
            class="pv-format"
            @update:value="(v: unknown) => (p.format = v as RuleProvider['format'])"
          />
          <NTooltip :disabled="!p.url" placement="top" :style="{ maxWidth: '640px', wordBreak: 'break-all' }">
            <template #trigger>
              <NInput
                v-model:value="p.url"
                class="mono pv-url"
                placeholder="https://..."
                :title="p.url"
              />
            </template>
            <span class="mono">{{ p.url }}</span>
          </NTooltip>
          <NInputNumber
            :value="p.interval"
            :min="60"
            class="pv-interval"
            @update:value="(v: number | null) => (p.interval = v ?? 86400)"
          >
            <template #suffix>秒</template>
          </NInputNumber>
          <NSelect
            :value="p.proxy || null"
            :options="proxyOptions"
            clearable
            placeholder="拉取代理(默认)"
            class="pv-proxy"
            @update:value="(v: unknown) => (p.proxy = (v as string | null) ?? null)"
          />
        </template>
        <span class="usage"><span class="mono">{{ usage(p.name) }}</span> 条引用</span>
        <NButton size="tiny" quaternary type="error" class="pv-remove" @click="remove(i)">✕</NButton>
      </div>

      <div v-if="p.type === 'inline'" class="pv-inline">
        <NInput
          type="textarea"
          :value="getPayloadText(p, i)"
          :autosize="{ minRows: 2, maxRows: 8 }"
          class="mono"
          placeholder="每行一条内联规则（例如 +.example.com 或 10.0.0.0/8）"
          @update:value="(v: string) => onPayloadInput(p, i, v)"
          @blur="onPayloadBlur(p, i)"
        />
      </div>
    </div>

    <NButton dashed block @click="add">添加规则集</NButton>
  </NSpace>
</template>

<style scoped>
.pv-card {
  border-bottom: 1px solid var(--rf-line);
  padding: 8px 0;
}
.pv-row {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.pv-name {
  width: 165px;
}
.pv-type {
  width: 82px;
}
.pv-behavior {
  width: 138px;
}
.pv-format {
  width: 82px;
}
.pv-url {
  flex: 2 1 320px;
  min-width: 280px;
}
.pv-interval {
  width: 118px;
}
.pv-proxy {
  width: 145px;
}
.pv-inline {
  margin-top: 8px;
}
.pv-toolbar {
  align-items: center;
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  justify-content: space-between;
  margin-bottom: 4px;
}
.hint {
  color: var(--rf-muted);
  font-size: 13px;
  margin: 0;
}
.usage {
  color: var(--rf-muted);
  font-size: 13px;
  margin-left: auto;
  white-space: nowrap;
}

/* 手机：名称/删除，类型/格式，地址，间隔/引用数 */
@media (max-width: 640px) {
  .pv-card {
    border: 1px solid var(--rf-line);
    border-radius: 10px;
    margin-bottom: 8px;
    padding: 10px;
  }
  .pv-name {
    flex: 1 1 calc(100% - 48px);
    min-width: 0;
    width: auto;
  }
  .pv-remove {
    order: 1;
  }
  .pv-type {
    order: 2;
  }
  .pv-behavior {
    flex: 1;
    order: 3;
    width: auto;
  }
  .pv-format {
    order: 4;
  }
  .pv-url {
    flex-basis: 100%;
    min-width: 0;
    order: 5;
  }
  .pv-interval {
    flex: 1;
    order: 6;
    width: auto;
  }
  .pv-proxy {
    flex: 1;
    order: 7;
    width: auto;
  }
  .usage {
    margin-left: 0;
    order: 8;
  }
}
</style>
