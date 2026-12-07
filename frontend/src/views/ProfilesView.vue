<script setup lang="ts">
import { h, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import {
  NButton, NDataTable, NEmpty, NInput, NInputGroup, NModal, NSkeleton, NSpace, NSpin, useDialog, useMessage,
  type DataTableColumns,
} from 'naive-ui'
import { api } from '../api'
import type { ProfileSummary } from '../api/types'
import PageHeader from '../components/PageHeader.vue'
import { copyText } from '../lib/clipboard'
import { maskedSubscriptionUrl, subscriptionUrl } from '../lib/profile'
import { isMobile } from '../lib/viewport'

const router = useRouter()
const message = useMessage()
const dialog = useDialog()

const profiles = ref<ProfileSummary[]>([])
const loading = ref(true)
const initialLoading = ref(true)
const revealedIds = ref<Record<number, boolean>>({})
const showCreate = ref(false)
const newName = ref('')
const cloneSource = ref<ProfileSummary | null>(null)
const cloneName = ref('')
const cloning = ref(false)

function shownLink(p: ProfileSummary): string {
  const origin = window.location.origin
  return revealedIds.value[p.id] ? subscriptionUrl(origin, p.token) : maskedSubscriptionUrl(origin, p.token)
}

function toggleReveal(id: number) {
  revealedIds.value = { ...revealedIds.value, [id]: !revealedIds.value[id] }
}

async function copyLink(token: string) {
  const url = subscriptionUrl(window.location.origin, token)
  if (await copyText(url)) message.success('已复制订阅链接')
  else message.warning('无法访问剪贴板，请手动复制')
}

async function load() {
  loading.value = true
  try {
    profiles.value = await api.listProfiles()
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    loading.value = false
    initialLoading.value = false
  }
}
onMounted(load)

async function create() {
  try {
    const p = await api.createProfile(newName.value.trim())
    showCreate.value = false
    newName.value = ''
    router.push({ name: 'profile-edit', params: { id: p.id } })
  } catch (e) {
    message.error((e as Error).message)
  }
}

function startClone(p: ProfileSummary) {
  cloneSource.value = p
  cloneName.value = `${p.name} 副本`.slice(0, 100)
}

async function clone() {
  const src = cloneSource.value
  if (!src || !cloneName.value.trim() || cloning.value) return
  cloning.value = true
  try {
    const p = await api.cloneProfile(src.id, cloneName.value.trim())
    cloneSource.value = null
    message.success(`已复制为「${p.profile.name}」，订阅链接为新生成的`)
    router.push({ name: 'profile-edit', params: { id: p.id } })
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    cloning.value = false
  }
}

function remove(p: ProfileSummary) {
  dialog.warning({
    title: '删除方案',
    content: `确定删除「${p.name}」？使用该订阅链接的客户端将无法再更新。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await api.deleteProfile(p.id)
        await load()
      } catch (e) {
        message.error((e as Error).message)
      }
    },
  })
}

const columns: DataTableColumns<ProfileSummary> = [
  {
    title: '名称',
    key: 'name',
    minWidth: 160,
    render: (p) =>
      h('a', {
        href: router.resolve({ name: 'profile-edit', params: { id: p.id } }).href,
        class: 'profile-link',
        onClick: (e: MouseEvent) => {
          e.preventDefault()
          router.push({ name: 'profile-edit', params: { id: p.id } })
        },
      }, p.name),
  },
  {
    title: '订阅链接',
    key: 'token',
    minWidth: 380,
    render: (p) => {
      const revealed = Boolean(revealedIds.value[p.id])
      return h(NInputGroup, null, () => [
        h(
          NInput,
          { value: shownLink(p), readonly: true, size: 'small', class: 'mono' },
          {
            suffix: () =>
              h(
                'button',
                {
                  type: 'button',
                  class: 'eye-btn',
                  'aria-label': revealed ? '隐藏订阅链接' : '显示订阅链接',
                  title: revealed ? '隐藏' : '显示',
                  onClick: () => toggleReveal(p.id),
                },
                revealed ? '隐藏' : '显示',
              ),
          },
        ),
        h(
          NButton,
          { size: 'small', secondary: true, type: 'primary', onClick: () => copyLink(p.token) },
          () => '复制链接',
        ),
      ])
    },
  },
  {
    title: '',
    key: 'actions',
    width: 200,
    align: 'right',
    render: (p) =>
      h(NSpace, { size: 'small', justify: 'end', wrap: false }, () => [
        h(NButton, { size: 'small', quaternary: true, onClick: () => router.push({ name: 'profile-edit', params: { id: p.id } }) },
          () => '编辑'),
        h(NButton, { size: 'small', quaternary: true, onClick: () => startClone(p) }, () => '克隆'),
        h(NButton, { size: 'small', quaternary: true, type: 'error', onClick: () => remove(p) }, () => '删除'),
      ]),
  },
]
</script>

<template>
  <PageHeader title="配置方案" description="每个方案生成一条订阅链接，在 Clash Verge Rev 等 Mihomo 内核客户端或 Shadowrocket 中添加即可。">
    <NButton type="primary" @click="showCreate = true">新建方案</NButton>
  </PageHeader>
  <div v-if="initialLoading" class="surface skeleton-box">
    <NSkeleton text :repeat="4" :sharp="false" style="height: 22px; margin-bottom: 12px" />
  </div>
  <NDataTable v-else-if="!isMobile" :columns="columns" :data="profiles" :loading="loading" :row-key="(p: ProfileSummary) => p.id" :scroll-x="740">
    <template #empty>
      <NEmpty description="还没有配置方案。新建一个，再套用模板就能快速得到可用的订阅。">
        <template #extra><NButton size="small" type="primary" @click="showCreate = true">新建方案</NButton></template>
      </NEmpty>
    </template>
  </NDataTable>

  <!-- 手机：每个方案一张卡片，订阅链接独占一行 -->
  <NSpin v-else :show="loading">
    <div v-if="profiles.length" class="m-list">
      <article v-for="p in profiles" :key="p.id" class="m-card">
        <div class="m-card__head">
          <RouterLink :to="{ name: 'profile-edit', params: { id: p.id } }" class="m-card__title profile-link">
            {{ p.name }}
          </RouterLink>
        </div>
        <div style="margin-top: 10px">
          <NInputGroup>
            <NInput :value="shownLink(p)" readonly size="small" class="mono">
              <template #suffix>
                <button
                  type="button"
                  class="eye-btn"
                  :aria-label="revealedIds[p.id] ? '隐藏订阅链接' : '显示订阅链接'"
                  @click="toggleReveal(p.id)"
                >
                  {{ revealedIds[p.id] ? '隐藏' : '显示' }}
                </button>
              </template>
            </NInput>
            <NButton size="small" secondary type="primary" @click="copyLink(p.token)">复制链接</NButton>
          </NInputGroup>
        </div>
        <div class="m-card__actions">
          <NButton size="small" quaternary @click="router.push({ name: 'profile-edit', params: { id: p.id } })">编辑</NButton>
          <NButton size="small" quaternary @click="startClone(p)">克隆</NButton>
          <NButton size="small" quaternary type="error" @click="remove(p)">删除</NButton>
        </div>
      </article>
    </div>
    <NEmpty v-else-if="!loading" class="m-empty" description="还没有配置方案。新建一个，再套用模板就能快速得到可用的订阅。">
      <template #extra><NButton size="small" type="primary" @click="showCreate = true">新建方案</NButton></template>
    </NEmpty>
  </NSpin>

  <NModal v-model:show="showCreate" preset="card" title="新建方案" style="width: 420px">
    <NInput v-model:value="newName" placeholder="方案名称，例如 家里电脑" @keyup.enter="create" />
    <template #footer>
      <NSpace justify="end">
        <NButton @click="showCreate = false">取消</NButton>
        <NButton type="primary" :disabled="!newName.trim()" @click="create">创建</NButton>
      </NSpace>
    </template>
  </NModal>

  <NModal :show="cloneSource !== null" preset="card" title="克隆方案" style="width: 420px"
    @update:show="(v: boolean) => { if (!v) cloneSource = null }">
    <p style="margin: 0 0 12px; color: var(--rf-muted)">
      克隆「{{ cloneSource?.name }}」的分组、规则、规则集和链式代理，并生成一条新的订阅链接。
    </p>
    <NInput v-model:value="cloneName" maxlength="100" placeholder="新方案名称" @keyup.enter="clone" />
    <template #footer>
      <NSpace justify="end">
        <NButton @click="cloneSource = null">取消</NButton>
        <NButton type="primary" :loading="cloning" :disabled="!cloneName.trim()" @click="clone">克隆</NButton>
      </NSpace>
    </template>
  </NModal>
</template>

<style scoped>
.skeleton-box {
  padding: 20px 24px 8px;
}
.eye-btn,
:deep(.eye-btn) {
  background: none;
  border: 0;
  color: var(--rf-muted);
  cursor: pointer;
  font-size: 12px;
  padding: 0 4px;
}
.eye-btn:hover,
:deep(.eye-btn:hover) {
  color: var(--rf-primary);
}
.profile-link,
:deep(.profile-link) {
  color: var(--rf-text);
  font-weight: 600;
  text-decoration: none;
}
.profile-link:hover,
:deep(.profile-link:hover) {
  color: var(--rf-primary);
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
