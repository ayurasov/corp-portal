/**
 * Инициалы и цвет аватара (перенесено из todo-planner/src/utils/avatar.js).
 * "Иван Петров" -> "ИП"; цвет — стабильный хэш по имени из палитры 10 цветов.
 */
export function getInitials(name) {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 1) return parts[0].charAt(0).toUpperCase()
  return (parts[0].charAt(0) + parts[1].charAt(0)).toUpperCase()
}

const AVATAR_PALETTE = [
  '#4f7cff', '#e8a13a', '#e5484d', '#1e9e4d', '#7c5cd6',
  '#0f9fae', '#d6499a', '#8a6d3b', '#5b6b8c', '#c2410c',
]

export function getAvatarColor(nameOrId) {
  const s = String(nameOrId || '')
  let hash = 0
  for (let i = 0; i < s.length; i++) {
    hash = (hash * 31 + s.charCodeAt(i)) & 0xffffffff
  }
  return AVATAR_PALETTE[Math.abs(hash) % AVATAR_PALETTE.length]
}

export function getShortName(name) {
  if (!name) return ''
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 1) return parts[0]
  return `${parts[0]} ${parts[1].charAt(0).toUpperCase()}.`
}
