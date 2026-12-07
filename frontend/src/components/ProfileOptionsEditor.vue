<script setup lang="ts">
import { NInput, NInputNumber, NSpace } from 'naive-ui'
import type { Profile } from '../api/types'

const profile = defineModel<Profile>({ required: true })

function setBandwidth(field: 'hy2_up' | 'hy2_down', value: string) {
  profile.value[field] = value.trim() ? value : null
}
</script>

<template>
  <NSpace vertical size="large">
    <section class="opt-section">
      <h3>Hysteria 2 参数覆写</h3>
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
</template>

<style scoped>
.opt-section h3 {
  font-size: 15px;
  font-weight: 600;
  margin: 0;
}
.hint {
  color: var(--rf-muted);
  font-size: 13px;
  line-height: 1.7;
  margin: 4px 0 14px;
}
.hint code,
.opt-label code {
  white-space: nowrap;
}
.opt-grid {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(auto-fill, minmax(220px, 300px));
}
.opt-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.opt-label {
  color: var(--rf-ink);
  font-size: 13px;
  font-weight: 500;
}

@media (max-width: 640px) {
  .opt-grid {
    grid-template-columns: 1fr;
  }
}
</style>
