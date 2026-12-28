/** The workflow as drawn on the architecture page. Matches backend/app/workflows/graph.py. */
export const REPO = 'https://github.com/Aayush0735/influencer-desk'
export const code = (path: string) => `${REPO}/blob/main/${path}`

export type Path = 'brief' | 'list'
export interface Step {
  id: string; name: string; short: [string, string?]; x: number; y: number; who: string; human?: boolean; parallel?: boolean; only?: Path
  does: string; model: string; fails: string; file: string
}
const W = 128, H = 54
export const SIZE = { w: 1220, h: 474, node: { w: W, h: H } }
const col = (n: number) => 6 + n * 154
const TOP = 36, LIST = 146, MID = 91, LOW = 292, END = 410

export const STEPS: Step[] = [
  { id: 'understand', name: 'Read the brief', short: ['Read the', 'brief'], x: col(1), y: TOP, only: 'brief', who: 'Campaign Understanding Agent', does: 'Turns a client’s brief into search criteria: niche, place, follower range, engagement, language and budget. It never guesses a missing niche or country.', model: 'Claude reads the brief. Offline rules take over without a key.', fails: 'If Claude is unavailable, the offline rules read the brief, and the result says so.', file: 'backend/app/agents/campaign_understanding.py' },
  { id: 'clarify', name: 'Answer questions', short: ['Answer', 'questions'], x: col(2), y: TOP, only: 'brief', human: true, who: 'A person', does: 'If the brief leaves out the niche or the country, the run stops here and asks. The answers go back to the previous step.', model: 'None.', fails: 'The run waits, using no server resources, until someone answers.', file: 'backend/app/workflows/nodes.py' },
  { id: 'discover', name: 'Find influencers', short: ['Find', 'influencers'], x: col(3), y: TOP, only: 'brief', who: 'Influencer Discovery Agent', does: 'Searches every connected data source page by page, and remembers which source found each person.', model: 'Claude may suggest up to four extra keyword searches.', fails: 'One failing source does not stop the others. Temporary errors are retried up to four times.', file: 'backend/app/agents/discovery.py' },
  { id: 'validate', name: 'Check the file', short: ['Check the', 'file'], x: col(1), y: LIST, only: 'list', who: 'Input validation', does: 'Reads a CSV or Excel file, matches its columns, and lists invalid and repeated rows with the reason.', model: 'None.', fails: 'Bad rows are reported by row number. The good rows continue.', file: 'backend/app/services/imports.py' },
  { id: 'dedupe', name: 'Remove duplicates', short: ['Remove', 'duplicates'], x: col(4), y: MID, who: 'Duplicate detection', does: 'Links each person to the campaign once, and leaves out anyone who has asked not to be contacted. It runs before any data is paid for.', model: 'None.', fails: 'A database constraint makes a duplicate impossible, even with two runs at once.', file: 'backend/app/services/crm.py' },
  { id: 'enrich', name: 'Fill in profiles', short: ['Fill in', 'profiles'], x: col(5), y: MID, parallel: true, who: 'Profile Enrichment Agent', does: 'Combines what each source knows. Every value keeps its source, and every record its retrieval time. Missing values stay marked as unavailable.', model: 'Claude names a niche only when no source gives one.', fails: 'A profile nobody knows stays in the run with missing data. Rate limits are waited out.', file: 'backend/app/agents/enrichment.py' },
  { id: 'evaluate', name: 'Score', short: ['Score'], x: col(6), y: MID, parallel: true, who: 'Influencer Evaluation Agent', does: 'Gives points for niche, engagement, location, followers and content, with a reason for each. It also raises flags for a person to check.', model: 'Claude can influence 10 of the 100 points. The rest is arithmetic.', fails: 'One bad record is marked as failed and the rest continue.', file: 'backend/app/agents/evaluation.py' },
  { id: 'rank', name: 'Rank', short: ['Rank'], x: col(7), y: MID, who: 'Ranking', does: 'Orders everyone and proposes a shortlist. People who break a stated requirement go last, whatever their score.', model: 'None.', fails: 'Repeating this step gives the same order.', file: 'backend/app/workflows/nodes.py' },
  { id: 'shortlist', name: 'Approve the shortlist', short: ['Approve', 'shortlist'], x: col(7), y: LOW, only: 'brief', human: true, who: 'A person', does: 'Someone looks at the scores, reasons and flags, then decides who will be contacted. An uploaded list skips this, because the agency already chose those people.', model: 'None.', fails: 'Nobody is contacted until this is done.', file: 'backend/app/workflows/nodes.py' },
  { id: 'write', name: 'Write messages', short: ['Write', 'messages'], x: col(6), y: LOW, parallel: true, who: 'Outreach Message Agent', does: 'Writes a personal draft for each creator, based on their real posts. Drafts are checked for length, placeholders, unknown links and promises.', model: 'Claude writes the drafts. Offline templates take over without a key.', fails: 'If Claude declines or fails, that person gets a template draft, labelled as such.', file: 'backend/app/agents/messaging.py' },
  { id: 'approve', name: 'Approve messages', short: ['Approve', 'messages'], x: col(5), y: LOW, human: true, who: 'A person', does: 'Approval stores a fingerprint of the exact text. Any later edit changes the fingerprint, so the message needs approval again.', model: 'None.', fails: 'There is no way to send an unapproved message.', file: 'backend/app/services/messages.py' },
  { id: 'send', name: 'Send', short: ['Send or', 'hand over'], x: col(4), y: LOW, who: 'Outreach Execution Agent', does: 'Checks the fingerprint and the do-not-contact list again, then sends. Instagram does not let an app write first, so a first message to a real person is handed to the team to send by hand.', model: 'None.', fails: 'Each message goes out at most once. If the result is unclear, a person checks before anyone tries again.', file: 'backend/app/services/messages.py' },
  { id: 'wait', name: 'Wait for replies', short: ['Wait for', 'replies'], x: col(3), y: LOW, human: true, who: 'A person', does: 'The run sleeps in PostgreSQL for as long as it takes. Replies arrive from a file, by hand or from Instagram. The team closes the run when it is done.', model: 'None.', fails: 'A server restart changes nothing. The run is still waiting.', file: 'backend/app/workflows/graph.py' },
  { id: 'classify', name: 'Sort replies', short: ['Sort', 'replies'], x: col(2), y: LOW, who: 'Response Analysis Agent', does: 'Puts each reply in one of eight categories, and picks out phone numbers and emails that appear word for word in the text.', model: 'Claude reads the reply, but a fixed rule for “stop messaging me” always wins.', fails: 'An unclear reply goes to a person.', file: 'backend/app/agents/response_analysis.py' },
  { id: 'contacts', name: 'Check contacts', short: ['Check', 'contacts'], x: col(1), y: LOW, who: 'Contact Verification Agent', does: 'Checks the format of each phone number and email. A valid format is never shown as “verified”: only a person can confirm that.', model: 'None.', fails: 'Incomplete details are kept and flagged for review.', file: 'backend/app/agents/contact_verification.py' },
  { id: 'crm', name: 'Update records', short: ['Update', 'records'], x: col(0), y: LOW, who: 'CRM and Reporting Agent', does: 'Updates each person’s status, adds opt-outs to a list that covers every campaign, and goes back to waiting for more replies.', model: 'None.', fails: 'Contact details are encrypted before they are stored.', file: 'backend/app/services/crm.py' },
  { id: 'report', name: 'Final report', short: ['Final', 'report'], x: col(3), y: END, who: 'CRM and Reporting Agent', does: 'Adds up the campaign and offers six reports as Excel or CSV. Late replies are still handled after this.', model: 'None.', fails: 'Reports are built from saved records, so they can be made again at any time.', file: 'backend/app/services/reports.py' },
]

const right = (y: number, from: number, to: number) => `M${from + W} ${y + H / 2} H${to - 6}`
const left = (from: number, to: number) => `M${col(from)} ${LOW + H / 2} H${col(to) + W + 6}`
export const EDGES: { d: string; only?: Path; label?: [string, number, number] }[] = [
  { d: right(TOP, col(0), col(1)), only: 'brief' }, { d: right(LIST, col(0), col(1)), only: 'list' },
  { d: right(TOP, col(1), col(2)), only: 'brief' }, { d: right(TOP, col(2), col(3)), only: 'brief' },
  { d: `M${col(3) + W} ${TOP + H / 2} H${col(4) - 13} V${MID + H / 2} H${col(4) - 6}`, only: 'brief' },
  { d: `M${col(1) + W} ${LIST + H / 2} H${col(4) - 13} V${MID + H / 2} H${col(4) - 6}`, only: 'list' },
  { d: right(MID, col(4), col(5)) }, { d: right(MID, col(5), col(6)) }, { d: right(MID, col(6), col(7)) },
  { d: `M${col(7) + W / 2} ${MID + H} V${LOW - 6}`, only: 'brief' }, { d: left(7, 6), only: 'brief' },
  { d: `M${col(7) + 26} ${MID + H} V218 H${col(6) + W / 2} V${LOW - 6}`, only: 'list' },
  { d: left(6, 5) }, { d: left(5, 4) }, { d: left(4, 3) }, { d: left(3, 2) }, { d: left(2, 1) }, { d: left(1, 0) },
  { d: `M${col(0) + W / 2} ${LOW} V246 H${col(3) + W / 2} V${LOW - 6}`, label: ['until the team closes the run', col(1) + W / 2 + 14, 238] },
  { d: `M${col(3) + W / 2} ${LOW + H} V${END - 6}` },
]
export const STARTS: { path: Path; text: string; y: number }[] = [{ path: 'brief', text: 'Client brief', y: TOP }, { path: 'list', text: 'List of handles', y: LIST }]
export const startX = col(0)
export const walk = (path: Path) => STEPS.filter((s) => (!s.only || s.only === path) && s.id !== 'clarify')
