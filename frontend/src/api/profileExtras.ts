import { request } from './client'
import { buildQuery } from './index'
import type {
  OpenClashSettings,
  Preview,
  Profile,
  ProfileDetail,
  ProxyGroup,
  RenderTarget,
  Rule,
  RuleProvider,
} from './types'

export const EXTENDED_RULE_TYPES = [
  'DOMAIN',
  'DOMAIN-SUFFIX',
  'DOMAIN-KEYWORD',
  'DOMAIN-REGEX',
  'DOMAIN-WILDCARD',
  'IP-CIDR',
  'IP-CIDR6',
  'SRC-IP-CIDR',
  'DST-PORT',
  'IP-ASN',
  'GEOSITE',
  'GEOIP',
  'PROCESS-NAME',
  'NETWORK',
  'RULE-SET',
  'AND',
  'OR',
  'NOT',
  'MATCH',
] as const

export type ExtendedRuleType = (typeof EXTENDED_RULE_TYPES)[number]

export const EXTENDED_MULTI_VALUE_RULE_TYPES: readonly ExtendedRuleType[] = [
  'DOMAIN',
  'DOMAIN-SUFFIX',
  'DOMAIN-KEYWORD',
  'DOMAIN-REGEX',
  'DOMAIN-WILDCARD',
  'IP-CIDR',
  'IP-CIDR6',
  'SRC-IP-CIDR',
  'DST-PORT',
  'IP-ASN',
  'PROCESS-NAME',
]

export type ExtendedRule = Omit<Rule, 'type'> & {
  type: ExtendedRuleType
}

export type ExtendedRuleProvider = RuleProvider & {
  type?: 'http' | 'inline'
  payload?: string[]
  proxy?: string | null
}

export type ExtendedProxyGroup = ProxyGroup & {
  timeout?: number | null
  lazy?: boolean | null
  hidden?: boolean | null
  icon?: string | null
  disable_udp?: boolean | null
  max_failed_times?: number | null
}

export interface ProfileSnapshotSummary {
  id: number
  created_at: string
  summary: string
}

export interface OpenClashSettingsWithProgress extends OpenClashSettings {
  pushing?: boolean
  pending?: boolean
}

export const profileExtrasApi = {
  previewDraft: (id: number, profile: Profile, target?: RenderTarget) =>
    request<Preview>('POST', `/api/profiles/${id}/preview` + buildQuery({ target }), profile),

  listSnapshots: (id: number) =>
    request<ProfileSnapshotSummary[]>('GET', `/api/profiles/${id}/snapshots`),

  restoreSnapshot: (id: number, snapshotId: number) =>
    request<ProfileDetail>('POST', `/api/profiles/${id}/snapshots/${snapshotId}/restore`),

  getOpenClashStatus: () =>
    request<OpenClashSettingsWithProgress>('GET', '/api/openclash/settings'),
}
