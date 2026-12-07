import { api } from './index'
import {
  MULTI_VALUE_RULE_TYPES,
  RULE_TYPES,
  type OpenClashSettings,
  type Profile,
  type ProfileSnapshotSummary,
  type ProxyGroup,
  type RenderTarget,
  type Rule,
  type RuleProvider,
  type RuleType,
} from './types'

export const EXTENDED_RULE_TYPES = RULE_TYPES
export type ExtendedRuleType = RuleType
export const EXTENDED_MULTI_VALUE_RULE_TYPES = MULTI_VALUE_RULE_TYPES
export type ExtendedRule = Rule
export type ExtendedRuleProvider = RuleProvider
export type ExtendedProxyGroup = ProxyGroup
export type { ProfileSnapshotSummary }
export type OpenClashSettingsWithProgress = OpenClashSettings

export const profileExtrasApi = {
  previewDraft: (id: number, profile: Profile, target?: RenderTarget) => api.previewDraft(id, profile, target),
  listSnapshots: (id: number) => api.listSnapshots(id),
  restoreSnapshot: (id: number, snapshotId: number) => api.restoreSnapshot(id, snapshotId),
  getOpenClashStatus: () => api.getOpenClash(),
}
