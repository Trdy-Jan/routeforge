export type SourceKind = 'manual' | 'subscription'

export interface UserInfo {
  upload?: number
  download?: number
  total?: number
  expire?: number
}

export interface Source {
  id: number
  kind: SourceKind
  name: string
  url: string | null
  refresh_interval: number
  user_agent: string
  last_fetched_at: string | null
  last_error: string | null
  userinfo: UserInfo | null
  node_count: number
}

export interface SourceInput {
  kind: SourceKind
  name: string
  url?: string
  refresh_interval?: number
  user_agent?: string
}

export type SourcePatch = Partial<Pick<Source, 'name' | 'refresh_interval' | 'user_agent'>> & { url?: string }

export interface LineError {
  line: string
  message: string
}

export interface ParsedNode {
  name: string
  type: string
  server: string
  port: number
  port_range: string | null
  config: Record<string, unknown>
}

export interface ParseResult {
  nodes: ParsedNode[]
  errors: LineError[]
  existing_names: string[]
}

export interface ImportItem {
  name: string
  config: Record<string, unknown>
}

export interface ImportResult {
  added: number
}

export interface RefreshResult {
  ok: boolean
  error: string | null
  added: number
  updated: number
  removed: number
  parse_errors: LineError[]
}

export interface NodeItem {
  id: number
  source_id: number
  name: string
  type: string
  server: string
  port: number
  port_range: string | null
  enabled: boolean
  position: number
  data: Record<string, unknown>
}

export interface FilterMember {
  kind: 'filter'
  source_id: number | null
  name_regex: string
  exclude_regex: string | null
}

export type Member =
  | { kind: 'node'; node_id: number }
  | { kind: 'group'; name: string }
  | { kind: 'builtin'; name: 'DIRECT' | 'REJECT' }
  | FilterMember

export type GroupType = 'select' | 'url-test' | 'fallback' | 'load-balance'

export type LoadBalanceStrategy = 'consistent-hashing' | 'round-robin' | 'sticky-sessions'

export interface ProxyGroup {
  name: string
  type: GroupType
  members: Member[]
  url: string
  interval: number
  tolerance: number
  strategy?: LoadBalanceStrategy
  timeout?: number | null
  lazy?: boolean | null
  hidden?: boolean | null
  icon?: string | null
  disable_udp?: boolean | null
  max_failed_times?: number | null
}

export const RULE_TYPES = [
  'DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD', 'DOMAIN-REGEX', 'DOMAIN-WILDCARD',
  'IP-CIDR', 'IP-CIDR6', 'SRC-IP-CIDR', 'IP-ASN', 'DST-PORT',
  'GEOSITE', 'GEOIP', 'PROCESS-NAME', 'NETWORK', 'RULE-SET',
  'AND', 'OR', 'NOT', 'MATCH',
] as const

export type RuleType = (typeof RULE_TYPES)[number]

/** 可填多个值的规则类型：值存于 values，生成配置时按值展开为多行。 */
export const MULTI_VALUE_RULE_TYPES: readonly RuleType[] = [
  'DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD', 'DOMAIN-REGEX', 'DOMAIN-WILDCARD',
  'IP-CIDR', 'IP-CIDR6', 'SRC-IP-CIDR', 'IP-ASN', 'DST-PORT', 'PROCESS-NAME',
]

export interface Rule {
  type: RuleType
  /** 单值类型（RULE-SET / GEOSITE / GEOIP / NETWORK / AND / OR / NOT）使用 */
  value: string
  /** 多值类型使用 */
  values: string[]
  target: string
  no_resolve: boolean
}

export interface RuleProvider {
  name: string
  type?: 'http' | 'inline'
  behavior: 'domain' | 'ipcidr' | 'classical'
  format: 'yaml' | 'text' | 'mrs'
  url: string
  interval: number
  payload?: string[]
  proxy?: string | null
}

export interface Chain {
  node: { kind: 'node'; node_id: number }
  via: { kind: 'group'; name: string } | { kind: 'node'; node_id: number }
}

export type LogLevel = 'silent' | 'error' | 'warning' | 'info' | 'debug'
export type FindProcessMode = 'always' | 'strict' | 'off'
export type DnsEnhancedMode = 'fake-ip' | 'redir-host'
export type TunStack = 'system' | 'gvisor' | 'mixed'

export interface DnsConfig {
  enable: boolean
  enhanced_mode: DnsEnhancedMode
  fake_ip_range: string
  default_nameserver: string[]
  nameserver: string[]
  proxy_server_nameserver: string[]
  direct_nameserver: string[]
  nameserver_policy: Record<string, string | string[]>
  respect_rules: boolean | null
  fake_ip_filter: string[]
}

export interface SnifferConfig {
  enable: boolean
  parse_pure_ip: boolean
  force_dns_mapping: boolean
  override_destination: boolean
  sniff_http: boolean
  sniff_tls: boolean
  sniff_quic: boolean
  skip_domain: string[]
}

export interface TunConfig {
  enable: boolean
  stack: TunStack
  auto_route: boolean
  auto_detect_interface: boolean
  dns_hijack: string[]
  strict_route: boolean
  mtu: number | null
}

export interface Profile {
  name: string
  groups: ProxyGroup[]
  rules: Rule[]
  rule_providers: RuleProvider[]
  chains: Chain[]
  use_jsdelivr?: boolean
  prune_unused_providers?: boolean
  hy2_up?: string | null
  hy2_down?: string | null
  hy2_hop_interval?: number | null
  mixed_port?: number
  allow_lan?: boolean
  log_level?: LogLevel
  ipv6?: boolean
  unified_delay?: boolean | null
  tcp_concurrent?: boolean | null
  find_process_mode?: FindProcessMode | null
  global_client_fingerprint?: string | null
  profile_store_selected?: boolean | null
  profile_store_fake_ip?: boolean | null
  dns?: DnsConfig | null
  sniffer?: SnifferConfig | null
  tun?: TunConfig | null
  custom_yaml?: string
}

export interface ProfileSummary {
  id: number
  name: string
  token: string
}

export interface ProfileDetail {
  id: number
  token: string
  last_good_at: string | null
  profile: Profile
}

export type IssueSection = 'groups' | 'rules' | 'providers' | 'chains' | 'options'

export interface Issue {
  section: IssueSection
  message: string
  hint: string
}

export type RenderTarget = 'mihomo' | 'shadowrocket'

export interface Preview {
  ok: boolean
  content: string | null
  errors: string[]
  warnings: string[]
  issues: Issue[]
}

export interface TemplateInfo {
  id: string
  name: string
  description: string
}

export interface PushStatus {
  at: string
  ok: boolean
  message: string
  trigger: 'auto' | 'manual'
}

export interface OpenClashSettings {
  router_url: string
  username: string
  has_password: boolean
  config_name: string
  profile_id: number | null
  auto_push: boolean
  status: PushStatus | null
  pushing?: boolean
  pending?: boolean
}

export interface ProfileSnapshotSummary {
  id: number
  created_at: string
  summary: string
}

export interface BackupImportResult {
  sources: number
  nodes: number
  profiles: number
}

export interface OpenClashSettingsInput {
  router_url: string
  username: string
  password?: string
  config_name: string
  profile_id: number | null
  auto_push: boolean
}

export type LibraryCategory = 'geosite' | 'geoip' | 'geo-lite'

export interface LibraryItem {
  category: LibraryCategory
  name: string
  behavior: 'domain' | 'ipcidr'
  url: string
}

export interface LibraryIndex {
  updated_at: string | null
  error: string | null
  items: LibraryItem[]
}

/** 规则内容的一页：total 为规则总行数，matched 为按检索词筛选后的行数 */
export interface RuleContent {
  total: number
  matched: number
  offset: number
  lines: string[]
}
