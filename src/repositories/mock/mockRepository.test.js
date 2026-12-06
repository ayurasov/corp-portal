import { describe, expect, it } from 'vitest'

import {
  mockAnnouncements, mockDirectories, mockDuties, mockEmployees, mockPolicies,
} from './mockData'

describe('mock-данные стенда', () => {
  it('содержат все разделы портала', () => {
    expect(mockEmployees.length).toBeGreaterThan(0)
    expect(mockPolicies.length).toBeGreaterThan(0)
    expect(mockDuties.length).toBeGreaterThan(0)
    expect(mockAnnouncements.length).toBeGreaterThan(0)
    expect(mockDirectories.departments.length).toBeGreaterThan(0)
  })

  it('у действующих положений статус утверждения «УТВЕРЖДЕН»', () => {
    for (const p of mockPolicies) {
      if (p.actionStatus === 'ДЕЙСТВУЕТ') {
        expect(p.approvalStatus).toBe('УТВЕРЖДЕН')
      }
    }
  })
})
