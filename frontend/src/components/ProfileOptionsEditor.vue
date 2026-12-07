<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  NButton, NCollapse, NCollapseItem, NInput, NInputNumber, NSelect, NSpace, NSwitch, NTag,
} from 'naive-ui'
import type {
  DnsConfig, DnsEnhancedMode, FindProcessMode, LogLevel, Profile, SnifferConfig, TunConfig, TunStack,
} from '../api/types'

const profile = defineModel<Profile>({ required: true })

const DEFAULT_FAKE_IP_FILTER = [
  '*.lan',
  '*.local',
  '+.msftconnecttest.com',
  '+.msftncsi.com',
  'localhost.ptlogin2.qq.com',
]

function defaultDnsConfig(): DnsConfig {
  return {
    enable: true,
    enhanced_mode: 'fake-ip',
    fake_ip_range: '198.18.0.1/16',
    default_nameserver: ['223.5.5.5', '119.29.29.29'],
    nameserver: ['https://doh.pub/dns-query', 'https://dns.alidns.com/dns-query'],
    proxy_server_nameserver: ['https://doh.pub/dns-query', 'https://dns.alidns.com/dns-query'],
    direct_nameserver: [],
    nameserver_policy: {},
    respect_rules: null,
    fake_ip_filter: [...DEFAULT_FAKE_IP_FILTER],
  }
}

function defaultSnifferConfig(): SnifferConfig {
  return {
    enable: true,
    parse_pure_ip: true,
    force_dns_mapping: true,
    override_destination: false,
    sniff_http: true,
    sniff_tls: true,
    sniff_quic: false,
    skip_domain: [],
  }
}

function defaultTunConfig(): TunConfig {
  return {
    enable: true,
    stack: 'mixed',
    auto_route: true,
    auto_detect_interface: true,
    dns_hijack: ['any:53'],
    strict_route: false,
    mtu: null,
  }
}

const LOG_LEVEL_OPTIONS: { label: string; value: LogLevel }[] = [
  { label: 'silent（静默）', value: 'silent' },
  { label: 'error（仅错误）', value: 'error' },
  { label: 'warning（警告）', value: 'warning' },
  { label: 'info（默认）', value: 'info' },
  { label: 'debug（调试）', value: 'debug' },
]

const FIND_PROCESS_OPTIONS: { label: string; value: FindProcessMode }[] = [
  { label: 'strict（严格）', value: 'strict' },
  { label: 'always（总是）', value: 'always' },
  { label: 'off（关闭）', value: 'off' },
]

const FINGERPRINT_OPTIONS = [
  'chrome', 'firefox', 'safari', 'ios', 'android', 'edge', '360', 'qq', 'random', 'none',
].map((v) => ({ label: v, value: v }))

const TRI_BOOL_OPTIONS = [
  { label: '开启', value: 'true' },
  { label: '关闭', value: 'false' },
]

const ENHANCED_MODE_OPTIONS: { label: string; value: DnsEnhancedMode }[] = [
  { label: 'fake-ip（推荐）', value: 'fake-ip' },
  { label: 'redir-host', value: 'redir-host' },
]

const TUN_STACK_OPTIONS: { label: string; value: TunStack }[] = [
  { label: 'mixed（推荐）', value: 'mixed' },
  { label: 'system', value: 'system' },
  { label: 'gvisor', value: 'gvisor' },
]

function triBoolValue(v: boolean | null | undefined): string | null {
  if (v === true) return 'true'
  if (v === false) return 'false'
  return null
}

function parseTriBool(v: string | null): boolean | null {
  if (v === 'true') return true
  if (v === 'false') return false
  return null
}

function setBandwidth(field: 'hy2_up' | 'hy2_down', value: string) {
  profile.value[field] = value.trim() ? value : null
}

function splitLines(text: string): string[] {
  return text
    .split(/[\r\n,，]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function joinLines(arr: string[] | undefined): string {
  return (arr ?? []).join('\n')
}

// —— DNS ——
const dnsEnabled = computed(() => profile.value.dns != null)

function toggleCustomDns(enabled: boolean) {
  profile.value.dns = enabled ? defaultDnsConfig() : null
}

function updateDns<K extends keyof DnsConfig>(key: K, value: DnsConfig[K]) {
  if (!profile.value.dns) return
  profile.value.dns = { ...profile.value.dns, [key]: value }
}

const newFakeIpInput = ref('')

function addFakeIpFilters() {
  if (!profile.value.dns) return
  const items = splitLines(newFakeIpInput.value)
  if (!items.length) return
  const existing = new Set(profile.value.dns.fake_ip_filter)
  const merged = [...profile.value.dns.fake_ip_filter]
  for (const item of items) {
    if (!existing.has(item)) {
      existing.add(item)
      merged.push(item)
    }
  }
  updateDns('fake_ip_filter', merged)
  newFakeIpInput.value = ''
}

function removeFakeIpFilter(idx: number) {
  if (!profile.value.dns) return
  const next = profile.value.dns.fake_ip_filter.filter((_, i) => i !== idx)
  updateDns('fake_ip_filter', next)
}

function resetFakeIpFilter() {
  updateDns('fake_ip_filter', [...DEFAULT_FAKE_IP_FILTER])
}

// nameserver-policy 键值行
const newPolicyKey = ref('')
const newPolicyVal = ref('')

const policyEntries = computed(() => {
  const policy = profile.value.dns?.nameserver_policy ?? {}
  return Object.entries(policy).map(([key, val]) => ({
    key,
    value: Array.isArray(val) ? val.join(', ') : val,
  }))
})

function formatPolicyValue(raw: string): string | string[] {
  const parts = raw
    .split(/[\r\n,，]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  if (parts.length <= 1) return parts[0] ?? ''
  return parts
}

function addPolicyRow() {
  if (!profile.value.dns) return
  const k = newPolicyKey.value.trim()
  const v = newPolicyVal.value.trim()
  if (!k || !v) return
  const next = { ...profile.value.dns.nameserver_policy, [k]: formatPolicyValue(v) }
  updateDns('nameserver_policy', next)
  newPolicyKey.value = ''
  newPolicyVal.value = ''
}

function updatePolicyValue(key: string, raw: string) {
  if (!profile.value.dns) return
  const next = { ...profile.value.dns.nameserver_policy, [key]: formatPolicyValue(raw) }
  updateDns('nameserver_policy', next)
}

function removePolicyRow(key: string) {
  if (!profile.value.dns) return
  const next = { ...profile.value.dns.nameserver_policy }
  delete next[key]
  updateDns('nameserver_policy', next)
}

// —— Sniffer ——
const snifferEnabled = computed(() => Boolean(profile.value.sniffer?.enable))

function toggleSniffer(enabled: boolean) {
  if (enabled) {
    profile.value.sniffer = profile.value.sniffer
      ? { ...profile.value.sniffer, enable: true }
      : defaultSnifferConfig()
  } else {
    profile.value.sniffer = null
  }
}

function updateSniffer<K extends keyof SnifferConfig>(key: K, value: SnifferConfig[K]) {
  const base = profile.value.sniffer ?? defaultSnifferConfig()
  profile.value.sniffer = { ...base, [key]: value }
}

// —— TUN ——
const tunEnabled = computed(() => Boolean(profile.value.tun?.enable))

function toggleTun(enabled: boolean) {
  if (enabled) {
    profile.value.tun = profile.value.tun
      ? { ...profile.value.tun, enable: true }
      : defaultTunConfig()
  } else {
    profile.value.tun = null
  }
}

function updateTun<K extends keyof TunConfig>(key: K, value: TunConfig[K]) {
  const base = profile.value.tun ?? defaultTunConfig()
  profile.value.tun = { ...base, [key]: value }
}
</script>

<template>
  <NCollapse :default-expanded-names="['export', 'top']" class="opt-collapse">
    <!-- 1. 导出与协议覆写 -->
    <NCollapseItem title="导出与协议覆写" name="export">
      <NSpace vertical size="large">
        <div class="switch-list">
          <div class="switch-row">
            <div class="switch-row__info">
              <span class="opt-label">仅导出已引用规则集</span>
              <span class="switch-row__hint">
                只输出在规则、<code class="mono">fake-ip-filter</code> 或 <code class="mono">nameserver-policy</code> 中实际引用的 <code class="mono">rule-providers</code>，避免 Mihomo 启动时拉取无用规则集。
              </span>
            </div>
            <NSwitch
              :value="profile.prune_unused_providers !== false"
              @update:value="(v: boolean) => (profile.prune_unused_providers = v)"
            />
          </div>

          <div class="switch-row">
            <div class="switch-row__info">
              <span class="opt-label">通过 jsDelivr 加速 GitHub 规则集</span>
              <span class="switch-row__hint">
                渲染 Mihomo 配置时，自动将 GitHub raw / blob 规则集链接转换为 <code class="mono">cdn.jsdelivr.net</code>。
              </span>
            </div>
            <NSwitch
              :value="Boolean(profile.use_jsdelivr)"
              @update:value="(v: boolean) => (profile.use_jsdelivr = v)"
            />
          </div>
        </div>

        <section class="sub-section">
          <h4>Hysteria 2 参数覆写</h4>
          <p class="hint">
            统一覆写本方案中所有 Hysteria 2 节点的 <code class="mono">up</code> / <code class="mono">down</code>（客户端本地实际上传 / 下载带宽，建议填实测值的 80%～100%，例如 <code class="mono">50 Mbps</code>、<code class="mono">500 Mbps</code>；省略单位时 Mihomo 默认按 Mbps 处理）与 <code class="mono">hop-interval</code>（端口跳跃间隔，默认 30 秒）。留空则沿用节点自身配置。
          </p>
          <div class="opt-grid">
            <label class="opt-field">
              <span class="opt-label">上传带宽 (<code class="mono">up</code>)</span>
              <NInput
                :value="profile.hy2_up ?? ''"
                clearable
                :maxlength="50"
                placeholder="例如 50 Mbps（留空沿用节点）"
                class="mono"
                @update:value="(v: string) => setBandwidth('hy2_up', v)"
              />
            </label>
            <label class="opt-field">
              <span class="opt-label">下载带宽 (<code class="mono">down</code>)</span>
              <NInput
                :value="profile.hy2_down ?? ''"
                clearable
                :maxlength="50"
                placeholder="例如 500 Mbps（留空沿用节点）"
                class="mono"
                @update:value="(v: string) => setBandwidth('hy2_down', v)"
              />
            </label>
            <label class="opt-field">
              <span class="opt-label">端口跳跃间隔 (<code class="mono">hop-interval</code>)</span>
              <NInputNumber
                :value="profile.hy2_hop_interval ?? null"
                :min="1"
                :precision="0"
                clearable
                placeholder="留空沿用节点"
                class="mono"
                @update:value="(v: number | null) => (profile.hy2_hop_interval = v)"
              >
                <template #suffix>秒</template>
              </NInputNumber>
            </label>
          </div>
        </section>
      </NSpace>
    </NCollapseItem>

    <!-- 2. Mihomo 顶层参数 -->
    <NCollapseItem title="Mihomo 顶层参数" name="top">
      <p class="hint">
        控制 Mihomo 基础监听、日志、并发与持久化行为。可选参数留空时不在 YAML 中输出，沿用内核默认行为。
      </p>
      <div class="opt-grid">
        <label class="opt-field">
          <span class="opt-label">混合代理端口 (<code class="mono">mixed-port</code>)</span>
          <NInputNumber
            :value="profile.mixed_port ?? 7890"
            :min="1"
            :max="65535"
            :precision="0"
            class="mono"
            @update:value="(v: number | null) => (profile.mixed_port = v ?? 7890)"
          />
        </label>

        <label class="opt-field">
          <span class="opt-label">日志级别 (<code class="mono">log-level</code>)</span>
          <NSelect
            :value="profile.log_level ?? 'info'"
            :options="LOG_LEVEL_OPTIONS"
            @update:value="(v: LogLevel) => (profile.log_level = v)"
          />
        </label>

        <div class="opt-field opt-field--switch">
          <span class="opt-label">允许局域网连接 (<code class="mono">allow-lan</code>)</span>
          <NSwitch
            :value="Boolean(profile.allow_lan)"
            @update:value="(v: boolean) => (profile.allow_lan = v)"
          />
        </div>

        <div class="opt-field opt-field--switch">
          <span class="opt-label">启用 IPv6 (<code class="mono">ipv6</code>)</span>
          <NSwitch
            :value="Boolean(profile.ipv6)"
            @update:value="(v: boolean) => (profile.ipv6 = v)"
          />
        </div>

        <label class="opt-field">
          <span class="opt-label">统一延迟 (<code class="mono">unified-delay</code>)</span>
          <NSelect
            :value="triBoolValue(profile.unified_delay)"
            :options="TRI_BOOL_OPTIONS"
            clearable
            placeholder="未设置（沿用默认）"
            @update:value="(v: string | null) => (profile.unified_delay = parseTriBool(v))"
          />
        </label>

        <label class="opt-field">
          <span class="opt-label">TCP 并发 (<code class="mono">tcp-concurrent</code>)</span>
          <NSelect
            :value="triBoolValue(profile.tcp_concurrent)"
            :options="TRI_BOOL_OPTIONS"
            clearable
            placeholder="未设置（沿用默认）"
            @update:value="(v: string | null) => (profile.tcp_concurrent = parseTriBool(v))"
          />
        </label>

        <label class="opt-field">
          <span class="opt-label">进程匹配模式 (<code class="mono">find-process-mode</code>)</span>
          <NSelect
            :value="profile.find_process_mode ?? null"
            :options="FIND_PROCESS_OPTIONS"
            clearable
            placeholder="未设置（沿用默认）"
            @update:value="(v: FindProcessMode | null) => (profile.find_process_mode = v)"
          />
        </label>

        <label class="opt-field">
          <span class="opt-label">全局 TLS 指纹 (<code class="mono">global-client-fingerprint</code>)</span>
          <NSelect
            :value="profile.global_client_fingerprint ?? null"
            :options="FINGERPRINT_OPTIONS"
            clearable
            filterable
            tag
            placeholder="未设置（如 chrome）"
            @update:value="(v: string | null) => (profile.global_client_fingerprint = v || null)"
          />
        </label>

        <label class="opt-field">
          <span class="opt-label">记住节点选择 (<code class="mono">profile.store-selected</code>)</span>
          <NSelect
            :value="triBoolValue(profile.profile_store_selected)"
            :options="TRI_BOOL_OPTIONS"
            clearable
            placeholder="未设置（沿用默认）"
            @update:value="(v: string | null) => (profile.profile_store_selected = parseTriBool(v))"
          />
        </label>

        <label class="opt-field">
          <span class="opt-label">持久化 Fake-IP (<code class="mono">profile.store-fake-ip</code>)</span>
          <NSelect
            :value="triBoolValue(profile.profile_store_fake_ip)"
            :options="TRI_BOOL_OPTIONS"
            clearable
            placeholder="未设置（沿用默认）"
            @update:value="(v: string | null) => (profile.profile_store_fake_ip = parseTriBool(v))"
          />
        </label>
      </div>
    </NCollapseItem>

    <!-- 3. DNS 与 fake-ip-filter -->
    <NCollapseItem title="DNS 与 fake-ip-filter" name="dns">
      <template #header-extra>
        <NTag size="small" :bordered="false" :type="dnsEnabled ? 'info' : 'default'">
          {{ dnsEnabled ? '自定义' : '内置默认' }}
        </NTag>
      </template>

      <div class="switch-row" style="margin-bottom: 14px">
        <div class="switch-row__info">
          <span class="opt-label">开启自定义 DNS 配置</span>
          <span class="switch-row__hint">关闭时使用 RouteForge 内置的默认 Fake-IP + 国内 DoH 配置。</span>
        </div>
        <NSwitch :value="dnsEnabled" @update:value="toggleCustomDns" />
      </div>

      <template v-if="profile.dns">
        <div class="opt-grid" style="margin-bottom: 16px">
          <div class="opt-field opt-field--switch">
            <span class="opt-label">启用 DNS 模块 (<code class="mono">dns.enable</code>)</span>
            <NSwitch
              :value="profile.dns.enable"
              @update:value="(v: boolean) => updateDns('enable', v)"
            />
          </div>

          <label class="opt-field">
            <span class="opt-label">增强模式 (<code class="mono">enhanced-mode</code>)</span>
            <NSelect
              :value="profile.dns.enhanced_mode"
              :options="ENHANCED_MODE_OPTIONS"
              @update:value="(v: DnsEnhancedMode) => updateDns('enhanced_mode', v)"
            />
          </label>

          <label class="opt-field">
            <span class="opt-label">Fake-IP 网段 (<code class="mono">fake-ip-range</code>)</span>
            <NInput
              :value="profile.dns.fake_ip_range"
              placeholder="198.18.0.1/16"
              class="mono"
              @update:value="(v: string) => updateDns('fake_ip_range', v)"
            />
          </label>

          <label class="opt-field">
            <span class="opt-label">DNS 遵循分流规则 (<code class="mono">respect-rules</code>)</span>
            <NSelect
              :value="triBoolValue(profile.dns.respect_rules)"
              :options="TRI_BOOL_OPTIONS"
              clearable
              placeholder="未设置（沿用默认）"
              @update:value="(v: string | null) => updateDns('respect_rules', parseTriBool(v))"
            />
          </label>
        </div>

        <div class="opt-grid opt-grid--wide" style="margin-bottom: 16px">
          <label class="opt-field">
            <span class="opt-label">基础 DNS (<code class="mono">default-nameserver</code>，每行一个 IP)</span>
            <NInput
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              class="mono"
              placeholder="223.5.5.5&#10;119.29.29.29"
              :value="joinLines(profile.dns.default_nameserver)"
              @update:value="(v: string) => updateDns('default_nameserver', splitLines(v))"
            />
          </label>

          <label class="opt-field">
            <span class="opt-label">默认上游 DNS (<code class="mono">nameserver</code>，每行一个)</span>
            <NInput
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              class="mono"
              placeholder="https://doh.pub/dns-query&#10;https://dns.alidns.com/dns-query"
              :value="joinLines(profile.dns.nameserver)"
              @update:value="(v: string) => updateDns('nameserver', splitLines(v))"
            />
          </label>

          <label class="opt-field">
            <span class="opt-label">代理节点解析 (<code class="mono">proxy-server-nameserver</code>)</span>
            <NInput
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              class="mono"
              placeholder="https://doh.pub/dns-query"
              :value="joinLines(profile.dns.proxy_server_nameserver)"
              @update:value="(v: string) => updateDns('proxy_server_nameserver', splitLines(v))"
            />
          </label>

          <label class="opt-field">
            <span class="opt-label">直连域名解析 (<code class="mono">direct-nameserver</code>，留空不输出)</span>
            <NInput
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              class="mono"
              placeholder="例如 223.5.5.5（可选）"
              :value="joinLines(profile.dns.direct_nameserver)"
              @update:value="(v: string) => updateDns('direct_nameserver', splitLines(v))"
            />
          </label>
        </div>

        <!-- nameserver-policy -->
        <div class="sub-section" style="margin-bottom: 18px">
          <h4>指定域名 DNS 策略 (<code class="mono">nameserver-policy</code>)</h4>
          <p class="hint">
            按域名或 <code class="mono">rule-set:名称</code> 指定上游 DNS（多个服务器用逗号分隔）。
          </p>
          <div v-if="policyEntries.length" class="kv-list">
            <div v-for="entry in policyEntries" :key="entry.key" class="kv-row">
              <NInput :value="entry.key" disabled size="small" class="mono kv-row__key" />
              <NInput
                :value="entry.value"
                size="small"
                class="mono kv-row__val"
                placeholder="DNS 地址（多个用逗号分隔）"
                @update:value="(v: string) => updatePolicyValue(entry.key, v)"
              />
              <NButton size="small" quaternary type="error" @click="removePolicyRow(entry.key)">删除</NButton>
            </div>
          </div>
          <div class="kv-row kv-row--add">
            <NInput
              v-model:value="newPolicyKey"
              size="small"
              class="mono kv-row__key"
              placeholder="域名或 rule-set:cn-domain"
              @keyup.enter="addPolicyRow"
            />
            <NInput
              v-model:value="newPolicyVal"
              size="small"
              class="mono kv-row__val"
              placeholder="如 223.5.5.5, 119.29.29.29"
              @keyup.enter="addPolicyRow"
            />
            <NButton
              size="small"
              secondary
              type="primary"
              :disabled="!newPolicyKey.trim() || !newPolicyVal.trim()"
              @click="addPolicyRow"
            >
              添加
            </NButton>
          </div>
        </div>

        <!-- fake-ip-filter -->
        <div class="sub-section">
          <div class="sub-head">
            <h4>Fake-IP 过滤列表 (<code class="mono">fake-ip-filter</code>)</h4>
            <NButton size="tiny" quaternary @click="resetFakeIpFilter">恢复默认项</NButton>
          </div>
          <p class="hint">
            匹配的域名会返回真实 IP 而非 Fake-IP，支持通配符（如 <code class="mono">*.lan</code>、<code class="mono">+.stun.*.*</code>）或 <code class="mono">rule-set:名称</code>。支持粘贴多行或逗号分隔批量添加。
          </p>
          <div v-if="profile.dns.fake_ip_filter.length" class="tag-pool">
            <NTag
              v-for="(item, idx) in profile.dns.fake_ip_filter"
              :key="item"
              closable
              size="small"
              :bordered="false"
              @close="removeFakeIpFilter(idx)"
            >
              <span class="mono">{{ item }}</span>
            </NTag>
          </div>
          <div class="batch-add">
            <NInput
              v-model:value="newFakeIpInput"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 4 }"
              size="small"
              class="mono"
              placeholder="输入域名或 rule-set:xxx，支持换行或逗号批量添加"
            />
            <NButton
              size="small"
              secondary
              type="primary"
              :disabled="!newFakeIpInput.trim()"
              @click="addFakeIpFilters"
            >
              添加
            </NButton>
          </div>
        </div>
      </template>
    </NCollapseItem>

    <!-- 4. 域名嗅探 (Sniffer) & TUN 模式 -->
    <NCollapseItem title="域名嗅探 (Sniffer) 与 TUN 模式" name="sniffer-tun">
      <template #header-extra>
        <NSpace size="small">
          <NTag v-if="snifferEnabled" size="small" :bordered="false" type="info">Sniffer</NTag>
          <NTag v-if="tunEnabled" size="small" :bordered="false" type="info">TUN</NTag>
        </NSpace>
      </template>

      <NSpace vertical size="large">
        <!-- Sniffer -->
        <section class="sub-section">
          <div class="switch-row" style="margin-bottom: 12px">
            <div class="switch-row__info">
              <span class="opt-label">启用域名嗅探 (<code class="mono">sniffer</code>)</span>
              <span class="switch-row__hint">从 HTTP / TLS / QUIC 流量中还原真实域名，改善直连 IP 或防 DNS 污染场景的分流准确度。</span>
            </div>
            <NSwitch :value="snifferEnabled" @update:value="toggleSniffer" />
          </div>

          <template v-if="profile.sniffer && profile.sniffer.enable">
            <div class="opt-grid" style="margin-bottom: 12px">
              <div class="opt-field opt-field--switch">
                <span class="opt-label">嗅探纯 IP (<code class="mono">parse-pure-ip</code>)</span>
                <NSwitch
                  :value="profile.sniffer.parse_pure_ip"
                  @update:value="(v: boolean) => updateSniffer('parse_pure_ip', v)"
                />
              </div>
              <div class="opt-field opt-field--switch">
                <span class="opt-label">强制 DNS 映射 (<code class="mono">force-dns-mapping</code>)</span>
                <NSwitch
                  :value="profile.sniffer.force_dns_mapping"
                  @update:value="(v: boolean) => updateSniffer('force_dns_mapping', v)"
                />
              </div>
              <div class="opt-field opt-field--switch">
                <span class="opt-label">覆盖目标地址 (<code class="mono">override-destination</code>)</span>
                <NSwitch
                  :value="profile.sniffer.override_destination"
                  @update:value="(v: boolean) => updateSniffer('override_destination', v)"
                />
              </div>
              <div class="opt-field opt-field--switch">
                <span class="opt-label">嗅探 HTTP (<code class="mono">sniff.HTTP</code>)</span>
                <NSwitch
                  :value="profile.sniffer.sniff_http"
                  @update:value="(v: boolean) => updateSniffer('sniff_http', v)"
                />
              </div>
              <div class="opt-field opt-field--switch">
                <span class="opt-label">嗅探 TLS (<code class="mono">sniff.TLS</code>)</span>
                <NSwitch
                  :value="profile.sniffer.sniff_tls"
                  @update:value="(v: boolean) => updateSniffer('sniff_tls', v)"
                />
              </div>
              <div class="opt-field opt-field--switch">
                <span class="opt-label">嗅探 QUIC (<code class="mono">sniff.QUIC</code>)</span>
                <NSwitch
                  :value="profile.sniffer.sniff_quic"
                  @update:value="(v: boolean) => updateSniffer('sniff_quic', v)"
                />
              </div>
            </div>

            <label class="opt-field">
              <span class="opt-label">跳过嗅探的域名 (<code class="mono">skip-domain</code>，每行一个)</span>
              <NInput
                type="textarea"
                :autosize="{ minRows: 2, maxRows: 5 }"
                class="mono"
                placeholder="例如 Mijia Cloud（可选）"
                :value="joinLines(profile.sniffer.skip_domain)"
                @update:value="(v: string) => updateSniffer('skip_domain', splitLines(v))"
              />
            </label>
          </template>
        </section>

        <!-- TUN -->
        <section class="sub-section sub-section--divider">
          <div class="switch-row" style="margin-bottom: 12px">
            <div class="switch-row__info">
              <span class="opt-label">启用 TUN 模式 (<code class="mono">tun</code>)</span>
              <span class="switch-row__hint">开启虚拟网卡接管系统流量（在 OpenClash 等由路由器接管的环境下通常保持关闭）。</span>
            </div>
            <NSwitch :value="tunEnabled" @update:value="toggleTun" />
          </div>

          <template v-if="profile.tun && profile.tun.enable">
            <div class="opt-grid" style="margin-bottom: 12px">
              <label class="opt-field">
                <span class="opt-label">协议栈 (<code class="mono">stack</code>)</span>
                <NSelect
                  :value="profile.tun.stack"
                  :options="TUN_STACK_OPTIONS"
                  @update:value="(v: TunStack) => updateTun('stack', v)"
                />
              </label>

              <label class="opt-field">
                <span class="opt-label">MTU (<code class="mono">mtu</code>)</span>
                <NInputNumber
                  :value="profile.tun.mtu"
                  :min="576"
                  :max="65535"
                  :precision="0"
                  clearable
                  placeholder="留空沿用默认"
                  class="mono"
                  @update:value="(v: number | null) => updateTun('mtu', v)"
                />
              </label>

              <div class="opt-field opt-field--switch">
                <span class="opt-label">自动路由 (<code class="mono">auto-route</code>)</span>
                <NSwitch
                  :value="profile.tun.auto_route"
                  @update:value="(v: boolean) => updateTun('auto_route', v)"
                />
              </div>

              <div class="opt-field opt-field--switch">
                <span class="opt-label">自动检测出口网卡 (<code class="mono">auto-detect-interface</code>)</span>
                <NSwitch
                  :value="profile.tun.auto_detect_interface"
                  @update:value="(v: boolean) => updateTun('auto_detect_interface', v)"
                />
              </div>

              <div class="opt-field opt-field--switch">
                <span class="opt-label">严格路由 (<code class="mono">strict-route</code>)</span>
                <NSwitch
                  :value="profile.tun.strict_route"
                  @update:value="(v: boolean) => updateTun('strict_route', v)"
                />
              </div>
            </div>

            <label class="opt-field">
              <span class="opt-label">DNS 劫持 (<code class="mono">dns-hijack</code>，每行一个)</span>
              <NInput
                type="textarea"
                :autosize="{ minRows: 2, maxRows: 4 }"
                class="mono"
                placeholder="any:53"
                :value="joinLines(profile.tun.dns_hijack)"
                @update:value="(v: string) => updateTun('dns_hijack', splitLines(v))"
              />
            </label>
          </template>
        </section>
      </NSpace>
    </NCollapseItem>

    <!-- 5. 自定义 YAML 覆写（逃生舱） -->
    <NCollapseItem title="自定义 YAML 覆写（高级）" name="custom-yaml">
      <template #header-extra>
        <NTag v-if="profile.custom_yaml?.trim()" size="small" :bordered="false" type="warning">已配置</NTag>
      </template>
      <p class="hint">
        以 YAML 字典（mapping）格式填写任意 Mihomo 配置项，渲染时将按 <strong>Deep Merge</strong> 深度合并到最终输出的 Mihomo YAML 中（可用于覆写本界面未涵盖的实验性字段）。留空则不生效。
      </p>
      <NInput
        type="textarea"
        :value="profile.custom_yaml ?? ''"
        :autosize="{ minRows: 6, maxRows: 20 }"
        spellcheck="false"
        class="yaml-editor"
        placeholder="# 示例：&#10;external-controller: 0.0.0.0:9090&#10;geodata-mode: true"
        @update:value="(v: string) => (profile.custom_yaml = v)"
      />
    </NCollapseItem>
  </NCollapse>
</template>

<style scoped>
.opt-collapse :deep(.n-collapse-item__header-main) {
  font-size: 15px;
  font-weight: 600;
}
.sub-section h4 {
  font-size: 14px;
  font-weight: 600;
  margin: 0;
}
.sub-section--divider {
  border-top: 1px solid var(--rf-line-soft);
  padding-top: 16px;
}
.sub-head {
  align-items: center;
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.hint {
  color: var(--rf-muted);
  font-size: 13px;
  line-height: 1.65;
  margin: 4px 0 12px;
}
.hint code,
.opt-label code,
.switch-row__hint code {
  white-space: nowrap;
}
.switch-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.switch-row {
  align-items: center;
  background: var(--rf-sunken);
  border: 1px solid var(--rf-line-soft);
  border-radius: 8px;
  display: flex;
  gap: 16px;
  justify-content: space-between;
  padding: 10px 14px;
}
.switch-row__info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.switch-row__hint {
  color: var(--rf-muted);
  font-size: 12px;
  line-height: 1.5;
}
.opt-grid {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(auto-fill, minmax(220px, 280px));
}
.opt-grid--wide {
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
}
.opt-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.opt-field--switch {
  align-items: flex-start;
  justify-content: center;
}
.opt-label {
  color: var(--rf-text);
  font-size: 13px;
  font-weight: 500;
}
.kv-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 8px;
}
.kv-row {
  align-items: center;
  display: flex;
  gap: 8px;
}
.kv-row__key {
  flex: 0 0 220px;
}
.kv-row__val {
  flex: 1;
  min-width: 0;
}
.tag-pool {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}
.batch-add {
  align-items: flex-start;
  display: flex;
  gap: 8px;
}
.yaml-editor :deep(textarea) {
  font-family: var(--rf-mono);
  font-size: 13px;
  line-height: 1.55;
}

@media (max-width: 640px) {
  .opt-grid,
  .opt-grid--wide {
    grid-template-columns: 1fr;
  }
  .kv-row {
    flex-wrap: wrap;
  }
  .kv-row__key {
    flex: 1 1 100%;
  }
}
</style>
