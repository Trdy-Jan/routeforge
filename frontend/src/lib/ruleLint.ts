import {
  EXTENDED_MULTI_VALUE_RULE_TYPES,
  type ExtendedRuleProvider,
  type ExtendedRuleType,
} from '../api/profileExtras'
import type { Profile, Rule } from '../api/types'

export type LintSeverity = 'warning' | 'info'

export interface LintWarning {
  id: string
  severity: LintSeverity
  ruleIndex?: number
  message: string
  hint: string
}

const PRIVATE_RULESET_RE = /^(private|private-domain|private-ip|geosite-private|geoip-private|private_domain|private_ip|lan)$/i
const CN_IP_RULESET_RE = /^(cn-ip|geoip-cn|cn_ip|china-ip|cncidr)$/i
const CASE_INSENSITIVE_TYPES = new Set<string>([
  'DOMAIN',
  'DOMAIN-SUFFIX',
  'DOMAIN-KEYWORD',
  'DOMAIN-WILDCARD',
  'GEOSITE',
  'GEOIP',
  'RULE-SET',
  'NETWORK',
])

function isMultiValueType(type: string): boolean {
  return (EXTENDED_MULTI_VALUE_RULE_TYPES as readonly string[]).includes(type)
}

function normalizeValue(type: string, value: string): string {
  const trimmed = value.trim()
  return CASE_INSENSITIVE_TYPES.has(type) ? trimmed.toLowerCase() : trimmed
}

function isPrivateRule(rule: Rule): boolean {
  const type = rule.type as string
  const val = rule.value.trim().toLowerCase()
  if (type === 'GEOSITE' && val === 'private') return true
  if (type === 'GEOIP' && val === 'private') return true
  if (type === 'RULE-SET' && PRIVATE_RULESET_RE.test(val)) return true
  return false
}

function isCnIpRule(rule: Rule): boolean {
  const type = rule.type as string
  const val = rule.value.trim().toLowerCase()
  if (type === 'GEOIP' && val === 'cn') return true
  if (type === 'RULE-SET' && CN_IP_RULESET_RE.test(val)) return true
  return false
}

function isBuiltinTarget(target: string): boolean {
  return target === 'DIRECT' || target === 'REJECT'
}

export function lintProfile(profile: Profile): LintWarning[] {
  const warnings: LintWarning[] = []
  const rules = profile.rules ?? []
  const groups = profile.groups ?? []
  const providers = (profile.rule_providers ?? []) as ExtendedRuleProvider[]
  const providerBehavior = new Map<string, string>(providers.map((p) => [p.name, p.behavior]))

  // 1. MATCH presence, position, and shadowed rules after MATCH
  const matchIndices: number[] = []
  for (let i = 0; i < rules.length; i++) {
    if ((rules[i].type as string) === 'MATCH') matchIndices.push(i)
  }

  if (matchIndices.length === 0) {
    warnings.push({
      id: 'match-missing',
      severity: 'warning',
      message: '缺少 MATCH 兜底规则',
      hint: '建议在规则末尾添加一条 MATCH 规则，决定未命中任何规则的流量去向。',
    })
  } else {
    const firstMatch = matchIndices[0]
    if (firstMatch < rules.length - 1) {
      warnings.push({
        id: `match-not-bottom-${firstMatch}`,
        severity: 'warning',
        ruleIndex: firstMatch,
        message: `第 ${firstMatch + 1} 条 MATCH 规则不在列表末尾`,
        hint: 'MATCH 会匹配所有流量，应放在最后一条，否则其后的规则永远不会生效。',
      })
      for (let i = firstMatch + 1; i < rules.length; i++) {
        warnings.push({
          id: `after-match-${i}`,
          severity: 'warning',
          ruleIndex: i,
          message: `第 ${i + 1} 条规则位于 MATCH 之后，已被遮蔽`,
          hint: '将此规则移到 MATCH 之前，或删除多余规则。',
        })
      }
    }
  }

  // 2. Duplicate / shadowed rules (same type + value)
  const seenValues = new Map<string, number>()
  for (let i = 0; i < rules.length; i++) {
    const r = rules[i]
    const type = r.type as ExtendedRuleType
    if (type === 'MATCH') continue

    const entries = isMultiValueType(type)
      ? (r.values ?? []).map((v) => v.trim()).filter(Boolean)
      : r.value.trim()
        ? [r.value.trim()]
        : []

    for (const raw of entries) {
      const key = `${type}::${normalizeValue(type, raw)}`
      const prev = seenValues.get(key)
      if (prev !== undefined) {
        warnings.push({
          id: `dup-rule-${i}-${key}`,
          severity: 'warning',
          ruleIndex: i,
          message: `第 ${i + 1} 条规则存在重复值「${type}, ${raw}」（已出现在第 ${prev + 1} 条）`,
          hint: '规则按从上到下顺序匹配，重复条目会被前文覆盖，建议删除或合并。',
        })
      } else {
        seenValues.set(key, i)
      }
    }
  }

  // 3. Private / LAN rules not near the top
  let seenNonPrivate = false
  for (let i = 0; i < rules.length; i++) {
    const r = rules[i]
    if (isPrivateRule(r)) {
      if (seenNonPrivate) {
        warnings.push({
          id: `private-not-top-${i}`,
          severity: 'info',
          ruleIndex: i,
          message: `第 ${i + 1} 条私网规则（${r.type}, ${r.value}）位于普通规则之后`,
          hint: '建议将 private / 局域网直连规则置顶，避免内网请求被前文代理规则误命中。',
        })
      }
    } else {
      seenNonPrivate = true
    }
  }

  // 4. no-resolve sanity checks
  for (let i = 0; i < rules.length; i++) {
    const r = rules[i]
    const type = r.type as string

    if (isCnIpRule(r) && r.no_resolve) {
      warnings.push({
        id: `cn-ip-no-resolve-${i}`,
        severity: 'warning',
        ruleIndex: i,
        message: `第 ${i + 1} 条国内 IP 规则（${r.type}, ${r.value}）开启了 no-resolve`,
        hint: '国内 IP 直连规则开启 no-resolve 后，对未命中域名规则的国内域名不会解析 IP，可能导致国内流量误走代理。通常建议关闭 no-resolve。',
      })
      continue
    }

    if (!r.no_resolve && !isBuiltinTarget(r.target) && !isCnIpRule(r) && !isPrivateRule(r)) {
      const isIpRule =
        type === 'IP-CIDR' ||
        type === 'IP-CIDR6' ||
        type === 'GEOIP' ||
        (type === 'RULE-SET' && providerBehavior.get(r.value) === 'ipcidr')

      if (isIpRule) {
        const label = r.value ? `${r.type}, ${r.value}` : r.type
        warnings.push({
          id: `proxy-ip-missing-no-resolve-${i}`,
          severity: 'info',
          ruleIndex: i,
          message: `第 ${i + 1} 条代理 IP 规则（${label}）未开启 no-resolve`,
          hint: '指向代理分组的 IP 类规则通常建议开启 no-resolve，避免对域名连接提前做本地 DNS 解析。',
        })
      }
    }
  }

  // 5. Orphan proxy groups (0 references from rules, other groups, chains, or rule_providers.proxy)
  const referencedGroups = new Set<string>()
  for (const r of rules) {
    if (r.target) referencedGroups.add(r.target)
  }
  for (const g of groups) {
    for (const m of g.members ?? []) {
      if (m.kind === 'group' && m.name !== g.name) {
        referencedGroups.add(m.name)
      }
    }
  }
  for (const c of profile.chains ?? []) {
    if (c.via.kind === 'group') referencedGroups.add(c.via.name)
  }
  for (const p of providers) {
    if (p.proxy) referencedGroups.add(p.proxy)
  }

  for (const g of groups) {
    if (!referencedGroups.has(g.name)) {
      warnings.push({
        id: `orphan-group-${g.name}`,
        severity: 'info',
        message: `代理分组「${g.name}」未被任何规则或其他分组引用`,
        hint: '若不再使用此分组，可在「分组」标签页中删除以精简配置。',
      })
    }
  }

  return warnings
}
