<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  NAlert, NButton, NForm, NFormItem, NInput, NModal, NSelect, NSpace, NSwitch, useMessage,
} from 'naive-ui'
import { api } from '../api'
import type { ProfileSummary, PushStatus } from '../api/types'
import { formatTime } from '../lib/format'
import PageHeader from '../components/PageHeader.vue'

const message = useMessage()

// —— OpenClash 推送设置 ——
const form = reactive({
  router_url: '',
  username: 'root',
  password: '',
  config_name: '',
  profile_id: null as number | null,
  auto_push: false,
})
const hasPassword = ref(false)
const status = ref<PushStatus | null>(null)
const profiles = ref<ProfileSummary[]>([])
const saving = ref(false)
const testing = ref(false)
const pushing = ref(false)

const profileOptions = computed(() => profiles.value.map((p) => ({ label: p.name, value: p.id })))
const autoPushDisabled = computed(() => form.profile_id === null)
const autoPushValue = computed(() => !autoPushDisabled.value && Boolean(form.auto_push))

watch(
  () => form.profile_id,
  (id) => {
    if (id === null && form.auto_push) {
      form.auto_push = false
    }
  },
)

function apply(s: Awaited<ReturnType<typeof api.getOpenClash>>) {
  const pid = s.profile_id ?? null
  Object.assign(form, {
    router_url: s.router_url,
    username: s.username,
    password: '',
    config_name: s.config_name,
    profile_id: pid,
    auto_push: pid !== null && Boolean(s.auto_push),
  })
  hasPassword.value = s.has_password
  status.value = s.status
}

async function loadInitial() {
  try {
    const [s, ps] = await Promise.all([api.getOpenClash(), api.listProfiles()])
    apply(s)
    profiles.value = ps
  } catch (e) {
    message.error((e as Error).message)
  }
}

onMounted(loadInitial)

async function persist(): Promise<boolean> {
  try {
    apply(
      await api.saveOpenClash({
        ...form,
        auto_push: autoPushValue.value,
        password: form.password || undefined,
      }),
    )
    return true
  } catch (e) {
    message.error((e as Error).message)
    return false
  }
}

async function save() {
  saving.value = true
  if (await persist()) message.success('已保存')
  saving.value = false
}

async function test() {
  testing.value = true
  try {
    if (!(await persist())) return
    const r = await api.testOpenClash()
    if (r.ok) message.success(r.message)
    else message.error(r.message)
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    testing.value = false
  }
}

async function push() {
  pushing.value = true
  try {
    if (!(await persist())) return
    const r = await api.pushOpenClash()
    status.value = r
    if (r.ok) message.success(r.message)
    else message.error(r.message)
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    pushing.value = false
  }
}

// —— 数据备份与恢复 ——
const exportingJson = ref(false)
const exportingSqlite = ref(false)
const importing = ref(false)
const fileInputRef = ref<HTMLInputElement | null>(null)
const pendingImport = ref<{
  filename: string
  payload: Record<string, unknown>
  sourcesCount: number | null
  nodesCount: number | null
  profilesCount: number | null
} | null>(null)

function timestampSuffix(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

async function exportJson() {
  exportingJson.value = true
  try {
    const data = await api.exportBackup()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json;charset=utf-8' })
    triggerDownload(blob, `routeforge-backup-${timestampSuffix()}.json`)
    message.success('已导出 JSON 备份')
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    exportingJson.value = false
  }
}

async function exportSqlite() {
  exportingSqlite.value = true
  try {
    const resp = await fetch(api.exportBackupUrl('sqlite'), { credentials: 'same-origin' })
    if (!resp.ok) {
      let detail = `下载失败（HTTP ${resp.status}）`
      try {
        const err = await resp.json()
        if (typeof err?.detail === 'string') detail = err.detail
      } catch {
        // non-JSON response
      }
      throw new Error(detail)
    }
    const blob = await resp.blob()
    triggerDownload(blob, `routeforge-backup-${timestampSuffix()}.db`)
    message.success('已下载 SQLite 数据库备份')
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    exportingSqlite.value = false
  }
}

function chooseImportFile() {
  fileInputRef.value?.click()
}

async function onFileSelected(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    const text = await file.text()
    const parsed: unknown = JSON.parse(text)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('备份文件格式不正确：顶层必须是 JSON 对象')
    }
    const obj = parsed as Record<string, unknown>
    pendingImport.value = {
      filename: file.name,
      payload: obj,
      sourcesCount: Array.isArray(obj.sources) ? obj.sources.length : null,
      nodesCount: Array.isArray(obj.nodes) ? obj.nodes.length : null,
      profilesCount: Array.isArray(obj.profiles) ? obj.profiles.length : null,
    }
  } catch (err) {
    message.error(`无法读取备份文件：${(err as Error).message}`)
  }
}

async function confirmImport() {
  if (!pendingImport.value || importing.value) return
  importing.value = true
  try {
    const r = await api.importBackup(pendingImport.value.payload)
    pendingImport.value = null
    message.success(`恢复成功：${r.sources} 个节点源、${r.nodes} 个节点、${r.profiles} 个配置方案`)
    await loadInitial()
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    importing.value = false
  }
}

// —— 修改管理员密码 ——
const pwdForm = reactive({
  current: '',
  next: '',
  confirm: '',
})
const changingPwd = ref(false)
const pwdMismatch = computed(() => Boolean(pwdForm.confirm) && pwdForm.next !== pwdForm.confirm)
const canSubmitPwd = computed(
  () =>
    pwdForm.current.length > 0 &&
    pwdForm.next.length >= 6 &&
    pwdForm.next === pwdForm.confirm &&
    !changingPwd.value,
)

async function submitPassword() {
  if (!canSubmitPwd.value) return
  changingPwd.value = true
  try {
    await api.changePassword(pwdForm.current, pwdForm.next)
    pwdForm.current = ''
    pwdForm.next = ''
    pwdForm.confirm = ''
    message.success('管理员密码已修改')
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    changingPwd.value = false
  }
}
</script>

<template>
  <PageHeader
    title="设置"
    description="配置 OpenClash 自动推送、数据备份与恢复，以及管理后台密码。"
  />

  <div class="settings-stack">
    <!-- 1. 推送到 OpenClash -->
    <section class="surface panel">
      <h2>推送到 OpenClash</h2>
      <p class="panel__desc muted">
        方案内容变化后，自动登录路由器并让 OpenClash 立即重新拉取订阅，不必等它的定时更新。
      </p>
      <NForm label-placement="left" label-width="120" :show-feedback="false" class="form">
        <NFormItem label="路由器地址">
          <NInput v-model:value="form.router_url" class="mono" placeholder="http://192.168.31.2" />
        </NFormItem>
        <NFormItem label="用户名">
          <NInput v-model:value="form.username" placeholder="root" />
        </NFormItem>
        <NFormItem label="密码">
          <NInput
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            :placeholder="hasPassword ? '已保存，留空则不修改' : 'LuCI 登录密码'"
            :input-props="{ autocomplete: 'new-password' }"
          />
        </NFormItem>
        <NFormItem label="配置文件名">
          <NInput v-model:value="form.config_name" class="mono" placeholder="192_168_31_88" />
        </NFormItem>
        <p class="hint muted">OpenClash「配置文件订阅」里的配置文件名，不含 .yaml。</p>
        <NFormItem label="对应方案">
          <NSelect
            v-model:value="form.profile_id"
            :options="profileOptions"
            clearable
            placeholder="该配置文件订阅的是哪个方案"
          />
        </NFormItem>
        <NFormItem label="自动推送">
          <NSwitch
            :value="autoPushValue"
            :checked-value="true"
            :unchecked-value="false"
            :disabled="autoPushDisabled"
            :aria-disabled="autoPushDisabled"
            aria-label="自动推送"
            @update:value="(v: boolean) => (form.auto_push = v)"
          />
        </NFormItem>
        <p class="hint muted">开启后，所选方案的订阅内容一有变化（编辑方案、节点或订阅源刷新），几秒内就会通知 OpenClash 更新。</p>
      </NForm>

      <NSpace class="actions">
        <NButton type="primary" :loading="saving" @click="save">保存</NButton>
        <NButton :loading="testing" @click="test">测试登录</NButton>
        <NButton :loading="pushing" @click="push">立即更新 OpenClash</NButton>
      </NSpace>

      <p v-if="status" class="last">
        <span class="status" :class="status.ok ? 'status--ok' : 'status--error'">
          {{ status.trigger === 'auto' ? '自动推送' : '手动推送' }} · {{ formatTime(status.at) }}
        </span>
        <span class="last__msg">{{ status.message }}</span>
      </p>
    </section>

    <!-- 2. 数据备份与恢复 -->
    <section class="surface panel">
      <h2>数据备份与恢复</h2>
      <p class="panel__desc muted">
        导出所有节点源、节点、配置方案与 OpenClash 设置以便迁移或留档；也可从 JSON 备份文件一键恢复。
      </p>
      <NSpace>
        <NButton :loading="exportingJson" @click="exportJson">导出 JSON 备份</NButton>
        <NButton :loading="exportingSqlite" @click="exportSqlite">下载 SQLite 数据库</NButton>
        <NButton secondary type="warning" :loading="importing" @click="chooseImportFile">导入 JSON 备份</NButton>
      </NSpace>
      <input
        ref="fileInputRef"
        type="file"
        accept=".json,application/json"
        style="display: none"
        @change="onFileSelected"
      />
    </section>

    <!-- 3. 修改管理员密码 -->
    <section class="surface panel">
      <h2>修改管理员密码</h2>
      <p class="panel__desc muted">
        修改后将立即生效并覆盖环境变量中的默认密码，下次登录需使用新密码。
      </p>
      <NForm label-placement="left" label-width="120" :show-feedback="false" class="form">
        <NFormItem label="当前密码">
          <NInput
            v-model:value="pwdForm.current"
            type="password"
            show-password-on="click"
            placeholder="请输入当前管理员密码"
            :input-props="{ autocomplete: 'current-password' }"
          />
        </NFormItem>
        <NFormItem label="新密码">
          <NInput
            v-model:value="pwdForm.next"
            type="password"
            show-password-on="click"
            placeholder="至少 6 位"
            :input-props="{ autocomplete: 'new-password' }"
          />
        </NFormItem>
        <NFormItem label="确认新密码">
          <NInput
            v-model:value="pwdForm.confirm"
            type="password"
            show-password-on="click"
            placeholder="再次输入新密码"
            :status="pwdMismatch ? 'error' : undefined"
            :input-props="{ autocomplete: 'new-password' }"
            @keyup.enter="submitPassword"
          />
        </NFormItem>
        <p v-if="pwdMismatch" class="hint pwd-err">两次输入的新密码不一致</p>
      </NForm>
      <NSpace class="actions">
        <NButton type="primary" :loading="changingPwd" :disabled="!canSubmitPwd" @click="submitPassword">
          更新密码
        </NButton>
      </NSpace>
    </section>
  </div>

  <NModal
    :show="pendingImport !== null"
    preset="card"
    title="确认导入备份"
    style="width: 460px"
    @update:show="(v: boolean) => { if (!v && !importing) pendingImport = null }"
  >
    <NAlert type="warning" :bordered="false" style="margin-bottom: 12px">
      导入将覆盖当前的节点源、节点、配置方案和 OpenClash 配置，操作不可撤销。建议先导出当前备份。
    </NAlert>
    <p v-if="pendingImport" class="import-summary">
      文件：<code class="mono">{{ pendingImport.filename }}</code>
      <template v-if="pendingImport.sourcesCount !== null || pendingImport.nodesCount !== null || pendingImport.profilesCount !== null">
        <br />
        包含：
        <span v-if="pendingImport.sourcesCount !== null">{{ pendingImport.sourcesCount }} 个节点源</span>
        <span v-if="pendingImport.nodesCount !== null"> · {{ pendingImport.nodesCount }} 个节点</span>
        <span v-if="pendingImport.profilesCount !== null"> · {{ pendingImport.profilesCount }} 个配置方案</span>
      </template>
    </p>
    <template #footer>
      <NSpace justify="end">
        <NButton :disabled="importing" @click="pendingImport = null">取消</NButton>
        <NButton type="warning" :loading="importing" @click="confirmImport">确认覆盖恢复</NButton>
      </NSpace>
    </template>
  </NModal>
</template>

<style scoped>
.settings-stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
  max-width: 720px;
}
.panel {
  padding: 20px 24px 22px;
}
h2 {
  font-size: 16px;
  font-weight: 650;
  margin: 0 0 6px;
}
.panel__desc {
  font-size: 13px;
  line-height: 1.6;
  margin: 0 0 16px;
}
.form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.hint {
  font-size: 13px;
  margin: -8px 0 0 120px;
}
.pwd-err {
  color: var(--rf-error);
}
.actions {
  margin-top: 20px;
}
.last {
  display: flex;
  flex-wrap: wrap;
  font-size: 13px;
  gap: 10px;
  margin: 16px 0 0;
}
.last__msg {
  color: var(--rf-muted);
}
.import-summary {
  font-size: 13px;
  line-height: 1.7;
  margin: 0;
}
@media (max-width: 640px) {
  .panel {
    padding: 16px;
  }
  .hint {
    margin-left: 0;
  }
}
</style>
