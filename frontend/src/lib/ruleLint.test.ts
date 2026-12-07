import { describe, expect, it } from 'vitest'
import type { Profile } from '../api/types'
import { newGroup } from './profile'
import { lintProfile } from './ruleLint'

function makeProfile(overrides: Partial<Profile> = {}): Profile {
  return {
    name: 'test',
    groups: [newGroup('PROXY')],
    rules: [
      { type: 'GEOSITE', value: 'private', values: [], target: 'DIRECT', no_resolve: false },
      { type: 'DOMAIN-SUFFIX', value: '', values: ['google.com'], target: 'PROXY', no_resolve: false },
      { type: 'GEOIP', value: 'CN', values: [], target: 'DIRECT', no_resolve: false },
      { type: 'MATCH', value: '', values: [], target: 'PROXY', no_resolve: false },
    ],
    rule_providers: [],
    chains: [],
    ...overrides,
  }
}

describe('lintProfile', () => {
  it('returns no warnings for a clean profile', () => {
    expect(lintProfile(makeProfile())).toEqual([])
  })

  it('warns when MATCH is missing', () => {
    const p = makeProfile({
      rules: [{ type: 'DOMAIN-SUFFIX', value: '', values: ['a.com'], target: 'PROXY', no_resolve: false }],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.id === 'match-missing' && w.severity === 'warning')).toBe(true)
  })

  it('warns when MATCH is not at bottom and flags rules after MATCH', () => {
    const p = makeProfile({
      rules: [
        { type: 'MATCH', value: '', values: [], target: 'PROXY', no_resolve: false },
        { type: 'DOMAIN-SUFFIX', value: '', values: ['a.com'], target: 'DIRECT', no_resolve: false },
      ],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.id === 'match-not-bottom-0' && w.ruleIndex === 0)).toBe(true)
    expect(warnings.some((w) => w.id === 'after-match-1' && w.ruleIndex === 1)).toBe(true)
  })

  it('detects duplicate rules across single-value and multi-value rules', () => {
    const p = makeProfile({
      rules: [
        { type: 'DOMAIN-SUFFIX', value: '', values: ['Example.com', 'foo.com'], target: 'PROXY', no_resolve: false },
        { type: 'DOMAIN-SUFFIX', value: '', values: ['example.com'], target: 'DIRECT', no_resolve: false },
        { type: 'GEOSITE', value: 'cn', values: [], target: 'DIRECT', no_resolve: false },
        { type: 'GEOSITE', value: 'CN', values: [], target: 'PROXY', no_resolve: false },
        { type: 'MATCH', value: '', values: [], target: 'PROXY', no_resolve: false },
      ],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.ruleIndex === 1 && w.message.includes('example.com'))).toBe(true)
    expect(warnings.some((w) => w.ruleIndex === 3 && w.message.includes('CN'))).toBe(true)
  })

  it('flags private rules placed after non-private rules', () => {
    const p = makeProfile({
      rules: [
        { type: 'DOMAIN-SUFFIX', value: '', values: ['google.com'], target: 'PROXY', no_resolve: false },
        { type: 'RULE-SET', value: 'private-ip', values: [], target: 'DIRECT', no_resolve: false },
        { type: 'MATCH', value: '', values: [], target: 'PROXY', no_resolve: false },
      ],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.id === 'private-not-top-1' && w.ruleIndex === 1)).toBe(true)
  })

  it('flags cn-ip / GEOIP:CN with no-resolve enabled', () => {
    const p = makeProfile({
      rules: [
        { type: 'GEOIP', value: 'CN', values: [], target: 'DIRECT', no_resolve: true },
        { type: 'RULE-SET', value: 'cn-ip', values: [], target: 'DIRECT', no_resolve: true },
        { type: 'MATCH', value: '', values: [], target: 'PROXY', no_resolve: false },
      ],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.id === 'cn-ip-no-resolve-0' && w.severity === 'warning')).toBe(true)
    expect(warnings.some((w) => w.id === 'cn-ip-no-resolve-1' && w.severity === 'warning')).toBe(true)
  })

  it('flags proxy IP rules lacking no-resolve', () => {
    const p = makeProfile({
      rule_providers: [
        { name: 'telegram-ip', behavior: 'ipcidr', format: 'mrs', url: 'https://example.com/tg.mrs', interval: 86400 },
      ],
      rules: [
        { type: 'IP-CIDR', value: '', values: ['1.1.1.1/32'], target: 'PROXY', no_resolve: false },
        { type: 'RULE-SET', value: 'telegram-ip', values: [], target: 'PROXY', no_resolve: false },
        { type: 'IP-CIDR', value: '', values: ['8.8.8.8/32'], target: 'PROXY', no_resolve: true },
        { type: 'MATCH', value: '', values: [], target: 'PROXY', no_resolve: false },
      ],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.id === 'proxy-ip-missing-no-resolve-0')).toBe(true)
    expect(warnings.some((w) => w.id === 'proxy-ip-missing-no-resolve-1')).toBe(true)
    expect(warnings.some((w) => w.id === 'proxy-ip-missing-no-resolve-2')).toBe(false)
  })

  it('detects orphan proxy groups while respecting group, rule, and chain references', () => {
    const p = makeProfile({
      groups: [
        { ...newGroup('PROXY'), members: [{ kind: 'group', name: 'AUTO' }] },
        newGroup('AUTO'),
        newGroup('CHAIN_VIA'),
        newGroup('ORPHAN'),
      ],
      chains: [{ node: { kind: 'node', node_id: 1 }, via: { kind: 'group', name: 'CHAIN_VIA' } }],
    })
    const warnings = lintProfile(p)
    expect(warnings.some((w) => w.id === 'orphan-group-ORPHAN')).toBe(true)
    expect(warnings.some((w) => w.id === 'orphan-group-PROXY')).toBe(false)
    expect(warnings.some((w) => w.id === 'orphan-group-AUTO')).toBe(false)
    expect(warnings.some((w) => w.id === 'orphan-group-CHAIN_VIA')).toBe(false)
  })
})
