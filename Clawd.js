// Variables used by Scriptable.
// These must be at the very top of the file. Do not edit.
// icon-color: deep-gray; icon-glyph: paw;
// Clawd on the phone (Scriptable). As a widget: Clawd's face, streak, mission and today's quote on the expedition photo.
// Tapped or run in the app: check in. The Mac widget writes clawd/phone.json + photo.jpg and imports clawd/inbox/*.json.
// Checkin.app installs this file; edit checkin-widget/Clawd.js on the Mac and rebuild, not here.

const fm = FileManager.iCloud()
const dir = fm.joinPath(fm.documentsDirectory(), 'clawd'), inbox = fm.joinPath(dir, 'inbox')
if (!fm.fileExists(inbox)) fm.createDirectory(inbox, true)
const FACES = ['( ×_× )', '( •_• )', '( •‿• )', '( •̀ᴗ•́ )و', 'ᕦ( ò_ó )ᕤ']
const BARS = ['▁', '▂', '▄', '▆', '█']
const pad = n => String(n).padStart(2, '0')
const iso = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
const now = new Date(), today = iso(now), slot = now.getHours() < 15 ? 'am' : 'pm'
const accent = new Color(slot == 'am' ? '#ffb02e' : '#c4b5ff'), ink = new Color('#f1efe8')
const bus = (now.getDay() == 5 && now.getHours() >= 17) || now.getDay() == 6 || now.getDay() == 0 // the night bus has clawd

async function local(p) { if (!fm.fileExists(p)) return null; await fm.downloadFileFromiCloud(p); return p }
async function json(p) { try { return JSON.parse(fm.readString(await local(p))) } catch (e) { return null } }
const inboxFile = s => fm.joinPath(inbox, `${today}-${s}.json`)

// The Mac's view of today, plus check-ins made here that it hasn't picked up yet.
const S = (await json(fm.joinPath(dir, 'phone.json'))) || {}, fresh = S.today == today
const mine = { am: await json(inboxFile('am')), pm: await json(inboxFile('pm')) }
const done = s => !!mine[s] || !!(fresh && S[s])
const mission = mine.am?.mission || (fresh && S.mission) || ''
const mood = (mine.pm || mine.am)?.mood || (fresh && S.mood) || 3
const streak = (S.streak || 0) + ((mine.am || mine.pm) && !(fresh && (S.am || S.pm)) ? 1 : 0)
const won = (mine.pm?.mission_done || (fresh && S.mission_done)) == 'done'
const label = bus ? 'on the night bus' : slot == 'am' ? (done('am') ? 'on mission' : 'systems check')
  : !done('pm') ? 'debrief' : won ? 'mission complete' : 'day logged'
const face = bus ? '( ˘ω˘ ) zz' : FACES[mood - 1]
const extra = !fresh ? null : S.drop?.kind == 'dare' ? { q: 'dare: ' + S.drop.text, a: 'supply drop' } : S.quote

function text(stack, s, font, color = ink, lines = 1) {
  const t = stack.addText(s); t.font = font; t.textColor = color; t.lineLimit = lines; t.minimumScaleFactor = 0.6
  t.shadowColor = new Color('#000000', 0.8); t.shadowRadius = 3
  return t
}
const mono = n => Font.semiboldMonospacedSystemFont(n), round = n => Font.boldRoundedSystemFont(n)

async function widget() {
  const fam = config.widgetFamily || 'medium', w = new ListWidget()
  w.refreshAfterDate = new Date(Date.now() + 15 * 60e3)
  w.url = URLScheme.forRunningScript() // tap = check in

  if (fam == 'accessoryInline') { w.addText(`${face} streak ${streak}`); return w }
  if (fam.startsWith('accessory')) { // lock screen: iOS tints these itself
    const circ = fam == 'accessoryCircular'
    w.addAccessoryWidgetBackground = circ
    text(w, face, round(circ ? 11 : 15), Color.white())
    text(w, circ ? `${streak}d` : `streak ${streak} · ${label}`, mono(circ ? 12 : 11), Color.white())
    if (!circ) text(w, bus ? 'back monday' : mission ? '> ' + mission : 'tap to check in', mono(11), Color.white())
    return w
  }

  const p = await local(fm.joinPath(dir, 'photo.jpg'))
  if (p) { // darken the photo the way the card does, so the text stays readable
    const img = Image.fromFile(p), c = new DrawContext()
    c.size = img.size; c.opaque = true; c.respectScreenScale = false
    c.drawImageAtPoint(img, new Point(0, 0))
    c.setFillColor(new Color('#05070a', 0.55)); c.fillRect(new Rect(0, 0, img.size.width, img.size.height))
    w.backgroundImage = c.getImage()
  } else w.backgroundColor = new Color('#1c2421')
  w.setPadding(14, 16, 14, 16)

  const top = w.addStack(); top.centerAlignContent()
  text(top, '● ', mono(9), accent); text(top, label, mono(10)); top.addSpacer(); text(top, `streak ${streak}`, mono(10))
  w.addSpacer()
  // Clawd himself (clawd.png, saved by the pet app with today's gear and sticker), then the mood face.
  const row = w.addStack(); row.bottomAlignContent()
  const sprite = !bus && await local(fm.joinPath(dir, 'clawd.png'))
  if (sprite) { row.addImage(Image.fromFile(sprite)).imageSize = new Size(48, 30); row.addSpacer(8) }
  const chip = row.addStack(); chip.backgroundColor = new Color('#000000', 0.7); chip.cornerRadius = 6; chip.setPadding(2, 8, 2, 8)
  text(chip, face, round(fam == 'small' ? 13 : 16), accent)
  w.addSpacer(6)
  const line = bus ? 'clawd is on the night bus. back monday.' : !done(slot) ? 'tap to check in' : mission ? '> ' + mission : '> freestyle'
  text(w, line, mono(11), ink, 2)
  if (fam != 'small' && extra && !bus) {
    w.addSpacer(6)
    text(w, `“${extra.q}”`, Font.mediumSystemFont(12), ink, fam == 'large' ? 4 : 2)
    text(w, extra.a || '', mono(9), new Color('#f1efe8', 0.75))
  }
  return w
}

// MARK: check-in, same questions as the desktop card. One file per check-in, so the phone and the Mac never edit the same file.
async function scale(title) {
  const a = new Alert(); a.title = title
  ;[1, 2, 3, 4, 5].forEach(v => a.addAction(`${v}  ${BARS[v - 1]}`))
  a.addCancelAction('later')
  const i = await a.presentSheet()
  if (i < 0) throw 'cancel'
  return i + 1
}
async function choose(title, opts) {
  const a = new Alert(); a.title = title; opts.forEach(o => a.addAction(o)); a.addCancelAction('later')
  const i = await a.presentSheet()
  if (i < 0) throw 'cancel'
  return opts[i]
}
async function ask(title, fields) {
  const a = new Alert(); a.title = title
  fields.forEach(f => a.addTextField(f))
  a.addAction('log it'); a.addCancelAction('later')
  if (await a.present() < 0) throw 'cancel'
  return fields.map((_, i) => a.textFieldValue(i).trim().slice(0, 120))
}
async function say(f, msg) { const a = new Alert(); a.title = f; a.message = msg; a.addAction('nice'); await a.present() }

async function checkIn() {
  if (done(slot)) return (await widget()).presentMedium() // nothing to ask: show the widget instead
  const row = { date: today, time: pad(now.getHours()) + ':' + pad(now.getMinutes()), slot }
  if (slot == 'pm' && mission) row.mission_done = await choose(`mission: ${mission}`, ['done', 'partly', 'no'])
  row.energy = await scale('energy'); row.mood = await scale('mood'); row.motivation = await scale('motivation'); row.focus = await scale('focus')
  if (slot == 'am') {
    ;[row.mission] = await ask("today's mission?", ['mission'])
    row.pet = row.energy <= 2 ? 'nap:low fuel day. we pace it' : 'cheer:mission locked' + (row.mission ? ': ' + row.mission.slice(0, 40) : '') + ". let's go!"
  } else {
    ;[row.drained, row.best] = await ask('debrief', ['what drained you?', 'best moment?'])
    row.pet = row.mission_done == 'done' ? 'lap:mission complete!' : row.energy <= 2 ? 'nap:big day. rest up'
      : row.mission_done == 'partly' ? 'cheer:good push today' : "cheer:day logged. tomorrow's another climb"
  }
  fm.writeString(inboxFile(slot), JSON.stringify(row))
  await say(FACES[row.mood - 1], row.pet.split(':').slice(1).join(':') + '\n\nclawd on the mac will hear about it.')
}

if (config.runsInWidget) Script.setWidget(await widget())
else try { await checkIn() } catch (e) { if (e != 'cancel') throw e }
Script.complete()
