'use strict'

const PROJECT_LEAD = 'hermes-01'
const SUPERVISOR = 'hermes-02'

// Human-friendly labels only. Stable Hermes names and A01-A30 identities
// remain the routing, authorization, task ownership, and audit keys.
const AGENT_DISPLAY_NAMES = Object.freeze({
  'hermes-01': 'Allen',
  'hermes-02': 'Mackenzie',
  'hermes-03': 'Ethan',
  'hermes-04': 'Olivia',
  'hermes-05': 'Liam',
  'hermes-06': 'Ava',
  'hermes-07': 'Noah',
  'hermes-08': 'Emma',
  'hermes-09': 'Mason',
  'hermes-10': 'Sophia',
  'hermes-11': 'Lucas',
  'hermes-12': 'Amelia',
  'hermes-13': 'James',
  'hermes-14': 'Harper',
  'hermes-15': 'Benjamin',
  'hermes-16': 'Mia',
  'hermes-17': 'Aarav',
  'hermes-18': 'Aanya',
  'hermes-19': 'Arjun',
  'hermes-20': 'Diya',
  'hermes-21': 'Rohan',
  'hermes-22': 'Isha',
  'hermes-23': 'Vihaan',
  'hermes-24': 'Kavya',
  'hermes-25': 'Aditya',
  'hermes-26': 'Meera',
  'hermes-27': 'Rahul',
  'hermes-28': 'Priya',
  'hermes-29': 'Vikram',
  'hermes-30': 'Ananya',
  'hermes-31': 'Jonah',
  'hermes-32': 'Milo',
  'hermes-33': 'Nico',
  'hermes-34': 'David',
  'hermes-35': 'Orla',
  'hermes-36': 'Luca',
  'hermes-37': 'Eliza',
  'hermes-38': 'Kiran',
  'hermes-39': 'Nova',
  'hermes-40': 'Levi',
  'hermes-41': 'Dylan',
  'hermes-42': 'Esme',
  'hermes-43': 'Oscar',
  'hermes-44': 'Ruby',
  'hermes-45': 'Wren',
  'hermes-46': 'Ezra',
  'hermes-47': 'Zane',
  'hermes-48': 'Theo',
  'hermes-49': 'Sam',
  'hermes-50': 'Isaac',
  'hermes-51': 'Nina',
  'hermes-52': 'Maya',
  'hermes-53': 'Aiden',
  'hermes-54': 'Owen',
  'hermes-55': 'Cora',
  'hermes-56': 'Alice',
  'hermes-57': 'Aria',
  'hermes-58': 'Finn',
  'hermes-59': 'Yusuf',
  'hermes-60': 'Soren',
  'hermes-61': 'Rosa',
  'hermes-62': 'Toby',
  'hermes-63': 'Rowan',
  'hermes-64': 'Mateo',
  'hermes-65': 'Sara',
  'hermes-66': 'Adam',
  'hermes-67': 'Quinn',
  'hermes-68': 'Jade',
  'hermes-69': 'June',
  'hermes-70': 'Mila',
  'hermes-71': 'Lena',
  'hermes-72': 'Naomi',
  'hermes-73': 'Sofia',
  'hermes-74': 'Luna',
  'hermes-75': 'Zara',
  'hermes-76': 'Felix',
  'hermes-77': 'Clara',
  'hermes-78': 'Asher',
  'hermes-79': 'Iris',
  'hermes-80': 'Kai',
  'hermes-81': 'Eden',
  'hermes-82': 'Remy',
  'hermes-83': 'Freya',
  'hermes-84': 'Ella',
  'hermes-85': 'Leo',
  'hermes-86': 'Sage',
  'hermes-87': 'Isla',
  'hermes-88': 'Skye',
  'hermes-89': 'Axel',
  'hermes-90': 'Vera',
  'hermes-91': 'Nora',
  'hermes-92': 'Hugo',
  'hermes-93': 'Blake',
  'hermes-94': 'Tessa',
  'hermes-95': 'Otis',
  'hermes-96': 'Seth',
})

function agentRole(name) {
  if (name === PROJECT_LEAD) return 'Project Lead'
  if (name === SUPERVISOR) return 'Supervisor'
  if (/^hermes-(0[3-9]|[1-8][0-9]|9[0-6])$/.test(String(name))) return 'Worker'
  return 'Agent'
}

function agentDisplayName(name) {
  return AGENT_DISPLAY_NAMES[String(name)] || String(name)
}

function isImplementationWorker(name) {
  return agentRole(name) === 'Worker'
}

function resolveAgentTarget(value) {
  const normalized = String(value || '').trim().toLowerCase().replace(/[ _]+/g, '-')
  if (normalized === 'all') return 'all'
  if (['project-lead', 'lead'].includes(normalized)) return PROJECT_LEAD
  if (normalized === 'supervisor') return SUPERVISOR
  const worker = normalized.match(/^worker-?(\d{1,2})$/)
  if (worker) {
    const number = Number(worker[1])
    if (number >= 1 && number <= 94) return `hermes-${String(number + 2).padStart(2, '0')}`
  }
  if (/^hermes-\d{2}$/.test(normalized)) return normalized
  return null
}

function displayAgentReferences(value) {
  return String(value ?? '').replace(/\bhermes-(\d{2})\b/gi, (match, digits) => {
    const name = `hermes-${digits}`.toLowerCase()
    return agentDisplayName(name)
  })
}

module.exports = {
  PROJECT_LEAD, SUPERVISOR, agentRole, agentDisplayName,
  isImplementationWorker, resolveAgentTarget, displayAgentReferences,
}
