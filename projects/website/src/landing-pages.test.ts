import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { LOGO_PATH, SITE_HOST } from './path-map-plugin'
import { faq } from './site-text'

const PAGES = ['index.html', 'pigrocrm.html', 'privacy.html', 'terms.html', 'startup.html'] as const
const html = Object.fromEntries(
  PAGES.map((name) => [name, readFileSync(join(__dirname, name), 'utf-8')]),
) as Record<(typeof PAGES)[number], string>

function meta(page: string, name: string): string | undefined {
  return page.match(new RegExp(`<meta\\s+(?:name|property)="${name}"\\s+content="([^"]*)"`))?.[1]
}

describe.each(PAGES)('%s', (name) => {
  const page = html[name]

  it('is in Italian and says so', () => {
    expect(page).toMatch(/<html lang="it">/)
  })

  it('carries its own title, description and Open Graph', () => {
    const title = page.match(/<title>([^<]+)<\/title>/)?.[1] ?? ''
    // Until 2026-09-10 every page here titled itself PigroCRM, including the two
    // legal pages. ORB-36: privacy.html and terms.html are served on
    // letsrebase.com, not on pigro.letsrebase.com, and it is the hub's own signup
    // wizards that link to them, so they title themselves after the site they are on
    // rather than after the CRM. index.html is the landing, at / since ORB-145, and
    // still names the CRM in its title, the largest of the perks, regardless of
    // Ivan's separate «freelance» (ORB-24, positioning.md line 85); see the
    // brand-link assertion below for the same title/brand split.
    expect(title).toContain(name === 'index.html' ? 'PigroCRM' : 'rebase')
    const description = meta(page, 'description') ?? ''
    expect(description.length).toBeGreaterThan(40)
    // The trap named in spec 9.2: the previous system's index.html still carries "Studio Rossi is
    // the AI optimization platform for human and AI agents" from the scaffold it
    // was generated out of (.reference-*/website/index.html:7-10), describing
    // a product that exists nowhere in that codebase. It is the easiest mistake
    // to repeat, and it is text Google reads during verification.
    expect(description).not.toMatch(/AI optimization platform/i)
    // All three pages' og:title already begins "rebase" (index.html's own title
    // keeps the "Con PigroCRM gratis" suffix, but its og:title does not repeat it),
    // so this one assertion covers every page in PAGES with no ternary.
    expect(meta(page, 'og:title')).toContain('rebase')
    expect(meta(page, 'og:description')).toBeTruthy()
    expect(meta(page, 'og:type')).toBe('website')
  })

  it('requests nothing from another origin, bar the one script it declares', () => {
    // REB-111: `<link rel="canonical">` carries this page's own absolute address, on
    // this origin. It is metadata a crawler reads, never a request anywhere, and is
    // checked on its own two lines below rather than against the allowlist here; only
    // that exact value is exempt, not every same-origin absolute URL.
    const canonical = page.match(/<link\b[^>]*\brel="canonical"[^>]*\bhref="([^"]*)"/)?.[1]
    // REB-410: the Gmail and Drive section links the Google API Services User Data
    // Policy, which Google's verification requires. Allowed as an `<a href>` the reader
    // clicks and nothing else: the same host as a `src`, or as a `<link>`, still fails
    // the allowlist below.
    const hrefOnlyLinks = new Set(
      [...page.matchAll(/<a\b[^>]*\bhref="(https:\/\/developers\.google\.com\/[^"]*)"/g)].map(
        (anchor) => anchor[1]!,
      ),
    )
    for (const match of page.matchAll(/(?:href|src)="(https?:\/\/[^"]+)"/g)) {
      const url = match[1]!
      if (url === canonical) continue
      if (hrefOnlyLinks.has(url) && !page.includes(`src="${url}"`)) continue
      // An href the reader clicks -- the repository, the hosted signup, or OpenAI's
      // own privacy policy, which the cookie section has to point at -- is fine; a
      // subresource is not. `humancraft.tech` left this list with REB-704 (2026-10-20):
      // the policy pages name Rebase S.r.l. as titolare, as the law asks,
      // but no page links its site any more.
      // `www.linkedin.com` since ORB-151: the four voices' avatars link to their public
      // profiles. An href, never a src: the photos themselves are served from here.
      // `posthog.com` since ORB-183: the cookie section links PostHog's policy the way
      // it links OpenAI's. The SDK itself is on `i.posthog.com`, which is not here and
      // never will be: `pixel.test.ts` keeps it out of every page.
      // `www.anthropic.com` since REB-515: the new team builder section on privacy.html
      // links Anthropic's own privacy page, the same way the cookie section links
      // PostHog's and OpenAI's. Nothing on this site calls Anthropic's API directly
      // (that call is the hub's, over `rebase_core/llm.py`): this host only ever appears
      // as an `<a href>` a reader clicks.
      expect(url, 'external subresource').toMatch(
        /^https:\/\/(?:github\.com|pigro\.letsrebase\.com|openai\.com|posthog\.com|www\.linkedin\.com|www\.anthropic\.com)\//,
      )
    }
    expect(page).not.toMatch(/fonts\.googleapis\.com|fonts\.gstatic\.com/)
    // REB-111: the one `<link>` allowed an absolute href is its own canonical, and only
    // when it points back at this origin; a stylesheet or a preconnect fetched from
    // anywhere else is still banned, which is what this assertion used to say outright.
    for (const tag of page.match(/<link\b[^>]*>/g) ?? []) {
      const href = tag.match(/\bhref="(https?:\/\/[^"]+)"/)?.[1]
      if (href === undefined) continue
      expect(tag, 'the only <link> allowed an absolute href').toMatch(/\brel="canonical"/)
      expect(href.startsWith(`${SITE_HOST}/`), `canonical link ${href} is not on this origin`).toBe(true)
    }
    // Still no third-party tag written into the markup. Since 2026-09-09 index.html
    // *does* fetch one script from another origin -- the ChatGPT Ads measurement SDK,
    // injected by the inline snippet in its head -- and that is the single exception,
    // owned by `pixel.test.ts`: which pages may carry it, which must not, and that no
    // second analytics stack arrives beside it. Leaving this assertion as an
    // unqualified "nothing from another origin" would have made it a sentence that
    // passes while being false, which is worse than no assertion.
    expect(page).not.toMatch(/<script[^>]+src="https?:/)
  })

  it('offers a way into an existing installation', () => {
    // REB-317: whoever opens the root of their own instance must not be stranded
    // on advertising copy. Until 2026-09-21 this sent everyone to PigroCRM's own
    // login (`/app/`), a leftover from before the hub had one of its own; the hub
    // is the front door now, and a member reaches PigroCRM from inside it
    // (`Area.tsx`'s "Apri PigroCRM") or with its own URL directly. REB-319 then
    // renamed the hub's own `/accedi` to `/login`; the hub keeps a redirect from
    // the old path, but this link points at the new one directly.
    expect(page).toMatch(/href="\/hub\/login"/)
    expect(page).toContain('Accedi')
  })

  it('signs itself with the four-tile glyph before the name', () => {
    // Until 2026-09-10 the landing signed as Orbiters and the two legal pages kept
    // PigroCRM, on the reasoning that a legal page belongs to the product it
    // covers. ORB-36 reopened that: privacy.html and terms.html are served on
    // letsrebase.com, not on pigro.letsrebase.com, the hub's own signup wizards are
    // what link to them, and their own text already covers rebase's data (the
    // signup) alongside PigroCRM's. All three pages here sign as rebase now; the
    // titolare del trattamento the two legal pages name, and the substance of what
    // each policy says, did not move with the brand.
    expect(page).toMatch(
      /<a class="brand" href="\/"><span class="glyph" aria-hidden="true"><\/span>rebase<\/a>/,
    )
  })

  it('carries no reveal library and no grain: what moves is the page\'s own', () => {
    // Since ORB-145 index.html does rise in, block by block, but with its own
    // `data-reveal` attribute and its own script (landing.js), gated so that a page
    // without the script shows everything; `landing-style.test.ts` holds the gate.
    // What stays out is a third-party reveal script and the old grain overlay.
    expect(page).not.toMatch(/class="[^"]*\brise\b|reveal\.js|class="grain"/)
  })
})

describe('index.html', () => {
  const page = html['index.html']
  /** One band of the page, by the id its heading carries. */
  const section = (id: string) => page.match(new RegExp(`<section[^>]*aria-labelledby="${id}"[\\s\\S]*?<\\/section>`))?.[0] ?? ''

  it('opens with the community and its claim, then presents the perks as a set, the CRM the largest', () => {
    // Since 2026-09-08 PigroCRM is what a member of rebase gets: the page says what
    // rebase is first, in its own words (beside the team builder since REB-676), and
    // only then what the perks are. Since
    // REB-68 the CRM is named as one of a set, not the whole answer: its own kicker
    // is just "PigroCRM", never "il perk", and the set names both members before the
    // CRM's own expanded block follows.
    const claim = page.indexOf('ma non da soli.')
    const perks = page.indexOf('>I perk<')
    const crmDetail = page.indexOf('>PigroCRM</p>')
    expect(claim).toBeGreaterThan(0)
    expect(perks).toBeGreaterThan(claim)
    expect(page).toContain('<h3>PigroCRM</h3>')
    expect(page).toContain('<h3>La guida</h3>')
    expect(crmDetail).toBeGreaterThan(perks)
    expect(page).not.toContain('PigroCRM, il perk')
    // The hero lead is the one line the pitch deck's cover uses (Ivan, ORB-150); the
    // roles by name moved to the description and the steps, checked further down.
    expect(page.replace(/\s+/g, ' ')).toContain(
      '<p class="lead measure">La community di chi fa software in proprio in Italia.</p>',
    )
    expect(page).toContain('Gratis per chi è in community.')
  })

  it('carries the team builder in the hero (REB-676): a prompt box between the lead and the doors', () => {
    // Ivan, 2026-10-07: the first thing a visitor sees is the box with the examples and
    // the chance to build their team, and nothing the hero said goes away. So the hero
    // keeps its claim, its lead, its two doors and its fine print, and between the lead
    // and the doors sits the builder: one line, the composer with «Proponi il team»
    // inside it, the four examples. The form is a plain GET to the hub's page, which
    // fills its box from `?description=`, so a visitor without JavaScript still gets a
    // team one page later; team.js turns the same form into a call to the hub's API.
    const hero = page.match(/<section class="hero">([\s\S]*?)<\/section>/)?.[1] ?? ''
    const order = ['<h1 class="measure-tight">', '<p class="lead measure">', '<form class="team-form', '<div class="team-result', '<p class="actions">', 'Sei già dentro?']
    const at = order.map((mark) => hero.indexOf(mark))
    expect(at.every((index) => index >= 0)).toBe(true)
    expect([...at].sort((x, y) => x - y)).toEqual(at)
    expect(hero).toMatch(/<form class="team-form ph-no-capture" action="\/hub\/team" method="get" data-team data-result="#team-result">/)
    expect(hero).toContain('<p class="team-claim">Hai un progetto? Descrivilo: <span class="accent">ti proponiamo il team.</span></p>')
    // The hub page's own four examples, each a description the API takes as it stands.
    expect(hero.match(/<button type="button" class="chip" data-example="[^"]{40,}" data-people="[1-9]">[^<]+<\/button>/g)).toHaveLength(4)
    expect(hero).toContain('>Web app per una fintech</button>')
    expect(hero).toContain('>Un FDE nel team di un cliente</button>')
    // The box: the hub's placeholder, its own label for a screen reader, and the
    // lengths the API takes, which is what a browser enforces without the script.
    expect(hero).toMatch(/<label class="sr-only" for="team-description">Descrizione del progetto<\/label>/)
    expect(hero).toMatch(
      /<textarea id="team-description" name="description" rows="3" required minlength="40" maxlength="4000" placeholder="Descrivi il progetto: cosa va fatto, per quanto tempo, dove, con che tecnologie"><\/textarea>/,
    )
    expect(hero).toMatch(/<p class="team-error" id="team-error" role="alert"><\/p>/)
    // The headcount beside the button, as the hub's page asks it: ten options, one selected.
    expect(hero).toMatch(/<label class="composer-count">\s*<span>Quante persone<\/span>\s*<select name="people">/)
    expect(hero.match(/<option value="(\d+)"/g)).toHaveLength(10)
    expect(hero).toContain('<option value="1" selected>1 persona</option>')
    expect(hero).toContain('<option value="10">10 persone</option>')
    // Each example says how many people its own text implies, like the hub's.
    expect(hero.match(/data-people="[1-9]"/g)).toHaveLength(4)
    // The button sits inside the composer, under the box, so the two read as one control.
    expect(hero).toMatch(/<div class="composer">[\s\S]*?<textarea[\s\S]*?<div class="composer-bar">[\s\S]*?<button class="cta" type="submit">Proponi il team<\/button>\s*<\/div>\s*<\/div>/)
    // Where the result lands: empty and hidden until the script fills it, which then
    // moves the focus to its heading; no live region, since one hidden until that same
    // tick is announced by few readers.
    expect(hero).toMatch(/<div class="team-result ph-no-capture" id="team-result" hidden><\/div>/)
    // Nothing of the project, the team or the proposal's id reaches PostHog: the SDK
    // skips `ph-no-capture` elements in autocapture and blocks them in a recording.
    expect(hero.match(/class="[^"]*ph-no-capture[^"]*"/g)).toHaveLength(2)
    // The script, loaded before the page script that mounts it.
    expect(page).toMatch(/<script type="module" src="\.\/team\.js"><\/script>\s*<script type="module" src="\.\/typewriter\.js">/)
  })

  it('keeps the hero\'s two doors, both into the hub, and no third', () => {
    // The hub (projects/hub) is where somebody signs up since 2026-09-09: the freelancer
    // wizard and the company wizard. Same origin, different deployable; the paths are
    // relative so the page has one origin in every environment. Both are read inside
    // the hero's own `.actions` paragraph: the services band further down carries the
    // same wizard doors, so a page-wide match would still pass with a hero door missing.
    const hero = page.match(/<section class="hero">([\s\S]*?)<\/section>/)?.[1] ?? ''
    const actions = hero.match(/<p class="actions">([\s\S]*?)<\/p>/)?.[1] ?? ''
    expect(actions).toMatch(/<a class="cta" href="\/hub\/freelance">Entra come talento<\/a>/)
    expect(actions).toMatch(/<a class="cta secondary" href="\/hub\/companies">[^<]+<\/a>/)
    expect(actions.match(/<a class="cta[^"]*" href="\/hub\//g)).toHaveLength(2)
    // The third door of REB-608 is gone: the builder itself sits where it pointed, and
    // the services band still carries one (checked further down).
    expect(hero).not.toContain('href="/hub/team"')
    expect(hero).toContain('Entra nella tua area')
    // The old door, the email form on `/`, is not what this page sells any more.
    expect(page).not.toMatch(/<a class="cta" href="\/community">/)
    // Whoever is already in finds the CRM through its own page (ORB-165): the landing
    // no longer links the registration form directly.
    expect(page).toMatch(/<a class="cta" href="\/pigrocrm">Scopri PigroCRM<\/a>/)
    expect(page).not.toContain('pigro.letsrebase.com/app/registrati')
    // No invented plan or trial: the one price is "be in the community". The services
    // band is the one place a subscription is real, the talent cloud's (REB-681), so the
    // guard reads the page without it.
    expect(page.replace(section('companies'), '')).not.toMatch(/Prova gratis|abbonamento|piano (Pro|Business)/i)
  })

  it('explains itself in three steps and says what is inside', () => {
    expect(page).toContain('Come funziona')
    // The deck's agenda since ORB-145: three numbered steps on the dark band, no card.
    // Since REB-605 the selection carries four of its own, further down, so the count
    // is taken inside each section rather than over the whole page.
    const steps = (id: string) => section(id).match(/<span class="step-number" aria-hidden="true">0[1-4]<\/span>/g) ?? []
    expect(steps('come-funziona')).toHaveLength(3)
    expect(steps('selezione')).toHaveLength(4)
    expect(page.match(/<span class="step-number" aria-hidden="true">0[1-4]<\/span>/g)).toHaveLength(7)
    expect(page).toContain('Cosa trovi dentro')
  })

  it('carries the selection, the services, the events and the questions (REB-605)', () => {
    // The order on the page: the five sections sit between the hero and the perks,
    // and the bands still alternate, so the kicker list is read in sequence. A sixth,
    // «I numeri», four figures under the hero, went the same day (Ivan, 2026-09-29).
    const kickers = [...page.matchAll(/<p class="kicker[^"]*"[^>]*>([^<]+)<\/p>/g)].map((m) => m[1])
    // No kicker over the claim since REB-676 (Ivan: the brand is in the header already).
    expect(kickers).toEqual([
      'Come funziona',
      'Cosa trovi dentro',
      'La selezione',
      'Per le aziende',
      'Porta qualcuno',
      'Hanno lavorato con noi',
      'Gli eventi',
      'Le domande',
      'I perk',
      'PigroCRM',
    ])
    const bands = [...page.matchAll(/<section class="band( dark| referral)?/g)].map((m) => (m[1] === ' dark' ? 'dark' : m[1] ? 'referral' : 'light'))
    // The bands alternate, with one exception on purpose: «Porta qualcuno» (REB-711) is a
    // light band of its own between «Per le aziende» and the ink of «Hanno lavorato con noi».
    const alternating = bands.map((band) => (band === 'referral' ? 'light' : band))
    for (let index = 1; index < bands.length; index += 1) {
      if (bands[index] === 'referral') {
        expect(bands[index - 1], 'before the referral band').toBe('light')
        expect(bands[index + 1], 'after the referral band').toBe('dark')
        continue
      }
      expect(alternating[index], `band ${index}`).not.toBe(alternating[index - 1])
    }
    // The three cards sell what REB-681 settled (the deck's slide still carries its own
    // wording, REB-682), and «top 1%» enters through the selection, nowhere else: the
    // hero is unchanged.
    expect(page).not.toContain('I numeri')
    expect(page).toContain('Il top 1% di chi fa software')
    expect(page.match(/top 1%/g)).toHaveLength(1)
    expect(page.indexOf('top 1%')).toBeGreaterThan(page.indexOf('>La selezione<'))
    const cards = section('companies').match(/<article[\s\S]*?<\/article>/g) ?? []
    expect(cards).toHaveLength(3)
    for (const [name, price] of [
      ['Team guidato', 'Pensiamo a tutto noi, prezzo su misura.'],
      ['Team builder', 'Gratis, fai da te. Paghi solo chi assumi.'],
      ['Talent cloud', 'Abbonamento mensile a partire da 100 € al giorno.'],
    ]) {
      const card = cards.find((c) => c.includes(`<h3>${name}</h3>`)) ?? ''
      expect(card, name).toContain(`<p class="price">${price}</p>`)
    }
    expect(section('companies')).toContain('Ricerca continua: apri una posizione')
    expect(section('companies')).not.toContain('<h3>Ricerca</h3>')
    // Seven roles, and the line that keeps the door open for an eighth.
    expect(page.match(/<ul class="roles"[\s\S]*?<\/ul>/)?.[0]?.match(/<li>/g)).toHaveLength(7)
    expect(page).toContain('Candidati lo stesso')
    // The events are the roadmap's, and only the ones still ahead: REB-703 took off the
    // three that had passed by 2026-10-20. SFSCon (roadmap #295) is a maybe until the
    // end of October: not on the page until it is decided.
    const events = [...section('eventi').matchAll(/<h3>([^<]+)<\/h3>/g)].map((m) => m[1])
    expect(events).toEqual(['Codemotion'])
    expect(section('eventi')).not.toContain('<a ')
    expect(page).not.toContain('SFSCon')
    // Eight questions, each followed by its answer, in the same words the page uses
    // elsewhere.
    const faq = section('domande')
    expect(faq.match(/<h3>[^<]+\?<\/h3>\s*<p>/g)).toHaveLength(8)
    expect(faq).toContain('cancelliamo quando ce lo chiedi')
    // The contract answer promises the CTO only where the cards do (REB-685).
    expect(faq).toContain('Con Team guidato selezione e CTO sono inclusi.')
    expect(faq).not.toContain('Selezione e il CTO che segue il progetto sono inclusi.')
    // The names come within 48 hours and the CTO with the guided team, on every spot
    // of the page outside the client quotes (REB-686).
    expect(faq).toContain('Con Team guidato, due o tre nomi giusti entro 48 ore.')
    expect(faq).toContain("Con Team guidato c'è un CTO di rebase dentro dal primo giorno")
    expect(section('companies')).toContain('entro 48 ore ti portiamo due o tre')
    expect(page.replace(/<figure class="testimonial"[\s\S]*?<\/figure>/g, '')).not.toMatch(/sette giorni|7 giorni|una settimana/i)
    // The two company doors under the services are hub links, so utm.js carries the
    // campaign into them like the hero's.
    expect(page).toMatch(/<a class="cta secondary" href="\/hub\/team">Prova il team builder<\/a>/)
  })

  it('has one section for the four voices, real people, no placeholder left', () => {
    // Until 2026-09-11 the four tiles were placeholders marked `data-placeholder`, to
    // be counted here when the real ones arrived. They did (Ivan, ORB-145): four people
    // of rebase, a role each, one sentence each about the platform.
    expect(page).toContain('Hanno lavorato con noi')
    const tiles = page.match(/<figure class="testimonial"[^>]*>/g) ?? []
    expect(tiles).toHaveLength(4)
    expect(page).not.toContain('data-placeholder')
    // Two talents and two companies, the role line saying which (ORB-146).
    for (const [name, role] of [
      ['Ivan Sala', 'Fractional CTO · talento'],
      ['Lorenzo Fiore', 'Fractional CTO · azienda'],
      ['Luca Franzesi', 'Head of Software Solution · azienda'],
      ['Andrea Ciceri', 'Lead Infrastructure Engineer · talento'],
    ]) {
      expect(page).toMatch(new RegExp(`<strong>${name}</strong><br /><span class="role">${role}</span>`))
    }
    expect(page).not.toMatch(/Mario Rossi|XYZ|Nome Cognome/)
    expect(page.match(/<blockquote>/g)).toHaveLength(4)
    // ORB-151: each tile is the person's face, served from this site, and a link to the
    // profile. Four faces, four LinkedIn links, and no image fetched from LinkedIn.
    const faces = [...page.matchAll(/<a class="avatar" href="(https:\/\/www\.linkedin\.com\/in\/[^"]+)" aria-label="[^"]+ su LinkedIn"><img src="\.\/voices\/([a-z-]+)\.webp" alt="" width="96" height="96" loading="lazy" \/><\/a>/g)]
    expect(faces.map((m) => m[2])).toEqual(['ivan-sala', 'lorenzo-fiore', 'luca-franzesi', 'andrea-ciceri'])
    expect(page).not.toMatch(/src="https?:\/\/[^"]*linkedin/)
  })

  it('says who it is for, in the words that qualify a reader in fifteen seconds', () => {
    // The words are docs/design/positioning.md's (ORB-24): the roles by name, the
    // fiscal reality, the price.
    for (const word of ['developer', 'ai engineer', 'fractional', 'forfettario', 'self-hosted', 'gratis', 'tariffa']) {
      expect(page.toLowerCase()).toContain(word)
    }
    expect(page).toMatch(/\bCTO\b/)
  })

  it('keeps "freelance" as the fiscal category and in the title, never as the claim', () => {
    // It stays in the sentence about forfettario, where it is the legal status, in the
    // hub's route, which is code, and in the <title> and og:title, which Ivan kept on
    // 2026-09-09 for continuity. It is gone from the claim, the descriptions and the CTAs.
    expect(page.match(/<title>([^<]+)<\/title>/)?.[1]).toContain('freelance')
    expect(meta(page, 'og:title')).toBe('rebase — freelance, ma non da soli')
    const headlines = [
      meta(page, 'description'),
      meta(page, 'og:description'),
      page.match(/<h1[^>]*>([\s\S]*?)<\/h1>/)?.[1]?.replace(/<[^>]+>/g, ' '),
      ...[...page.matchAll(/<a class="cta[^"]*" href="[^"]+">([^<]+)<\/a>/g)].map((m) => m[1]),
    ]
    expect(headlines.length).toBeGreaterThanOrEqual(7)
    for (const headline of headlines) expect(headline?.toLowerCase()).not.toContain('freelance')
    expect(page.toLowerCase()).toContain('freelance in italia, spesso in forfettario')
  })

  it('says where the CV goes before asking for it', () => {
    // The wizard takes a CV; a landing that sends people there owes them one sentence
    // about what happens to it, and the link to the rest.
    expect(page).toMatch(/Il CV resta nel nostro database/)
    expect(page).toMatch(/cancelliamo quando ce lo chiedi/)
  })

  it('links the two pages Google reads during verification', () => {
    expect(page).toMatch(/href="\/privacy"/)
    expect(page).toMatch(/href="\/terms"/)
  })

  it('carries WebSite and Organization structured data, with nothing invented', () => {
    // REB-113, extended by REB-701: one hand-written block here (the FAQPage is added at
    // build time from the page's own questions, site-text.test.ts). The legal entity,
    // its VAT number and its contact address are the ones privacy.html and terms.html
    // already state.
    const scripts = [...page.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    expect(scripts).toHaveLength(1)
    const data = JSON.parse(scripts[0]![1]!)
    expect(data['@context']).toBe('https://schema.org')
    expect(data['@graph']).toHaveLength(2)
    const website = data['@graph'].find((node: { '@type': string }) => node['@type'] === 'WebSite')
    const organization = data['@graph'].find((node: { '@type': string }) => node['@type'] === 'Organization')
    // toMatchObject alone would not fail on an extra, invented property (a postal
    // address, say); the exact key set is checked too, so the "nothing invented" rule
    // this test's name promises actually holds. The seat and the tax identifiers are
    // Rebase S.r.l.'s own, from its registry filing, not an invention.
    expect(Object.keys(website).sort()).toEqual(['@type', '@id', 'name', 'url', 'inLanguage', 'publisher'].sort())
    expect(website).toMatchObject({
      name: 'rebase',
      url: 'https://letsrebase.com/',
      publisher: { '@id': organization['@id'] },
    })
    expect(Object.keys(organization).sort()).toEqual(
      ['@type', '@id', 'name', 'legalName', 'url', 'logo', 'description', 'vatID', 'taxID', 'address', 'email', 'sameAs'].sort(),
    )
    expect(organization).toMatchObject({
      name: 'rebase',
      legalName: 'Rebase S.r.l.',
      url: 'https://letsrebase.com/',
      vatID: '14971460960',
      taxID: '14971460960',
      address: {
        '@type': 'PostalAddress',
        streetAddress: 'Via Podgora 11',
        postalCode: '20122',
        addressLocality: 'Milano',
        addressRegion: 'MI',
        addressCountry: 'IT',
      },
      email: 'ciao@letsrebase.com',
      sameAs: ['https://github.com/letsrebase'],
    })
    // Checked against what the page and the build already say rather than a second
    // literal: the description is the og:description, the logo the fixed-name copy of
    // the favicon's mark, and the one profile the organisation the FAQ links into.
    expect(organization.description).toBe(meta(page, 'og:description'))
    expect(organization.logo).toBe(`${SITE_HOST}${LOGO_PATH}`)
    expect(page).toMatch(/<link rel="icon" type="image\/svg\+xml" href="\.\/rebase-logo\.svg" \/>/)
    expect(page).toContain('href="https://github.com/letsrebase/rebase"')
  })

  it('signs its footer with the site alone, never with a fixture', () => {
    // ORB-116 put the studio behind the site in this footer; REB-704 (2026-10-20) took
    // it off, and since REB-1123 the footer carries the company line of the srl, which
    // is not a studio. A fixture host on a public page still fails here and in
    // links.test.ts.
    const footer = page.match(/<footer[\s\S]*?<\/footer>/)?.[0] ?? ''
    expect(footer).not.toMatch(/humancraft/i)
    expect(page).not.toMatch(/Studio Rossi|example\.com/)
  })

  it('never links the admin area from a public footer', () => {
    // REB-337: the ORB-105 door (Ivan, 2026-09-10) put the admin URL in plain sight
    // for anyone who reads the page source. Removed; the hub's own login is the way
    // in for whoever already knows the area exists.
    expect(page).not.toMatch(/href="\/hub\/admin/)
  })

  it('mounts the field behind the whole page, from the shared script', () => {
    // Ivan, 2026-09-09: one fixed canvas right after <body>, the same id, the same
    // mount options in landing.js.
    expect(page).toMatch(/<body>\s*(?:<!--[\s\S]*?-->\s*)?<canvas id="field" aria-hidden="true"><\/canvas>/)
    expect(page).not.toContain('hero-field')
    expect(page).toMatch(/<script type="module" src="\.\/field\.js"><\/script>\s*<script type="module" src="\.\/landing\.js">/)
  })

  it('collects nothing, and measures only after the visitor has agreed to it', () => {
    // Nothing about the visitor is typed on this page: the signup forms live in the
    // hub. The one form here is the team builder's (REB-676), a project description
    // and no field about a person, a GET to the hub's own page without a script and a
    // call to the hub's own API with it; no input, no email, nothing stored. What
    // arrived on 2026-09-09 is the measurement pixel, because this is a page an ad
    // lands on -- so "measures nothing" stopped being true, and pretending otherwise
    // here would have meant a test asserting the absence of a string that is in the
    // file. What the page carries is the consent script, and only that can load the
    // pixel; `pixel.test.ts` and `consent.test.ts` hold the gate itself.
    expect(page.match(/<form/gi)).toHaveLength(1)
    expect(page).toMatch(/<form class="team-form ph-no-capture" action="\/hub\/team" method="get"/)
    expect(page).not.toMatch(/<input/i)
    expect(page).not.toMatch(/type="email"|name="email"|autocomplete="email"/i)
    expect(page).not.toMatch(/gtag|googletagmanager|plausible|fathom|hotjar/i)
    expect(page).not.toContain('oaiq')
    expect(page.match(/<script[^>]+consent\.js/g)).toHaveLength(1)
  })
})

describe('company.html', () => {
  const page = readFileSync(join(__dirname, 'company.html'), 'utf-8')
  const slides = page.split('<section class="slide').slice(1)

  it('prices each of the three services on the slide right after the day rates', () => {
    // REB-586: the one slide a company reads the price of every service on. The three
    // services and prices are the landing's (REB-681, REB-682), pinned by the 2026-10-08
    // row of docs/design/DECISIONS.md: a change to any of them is a change to that row,
    // to the landing's cards and to this slide, which is why they are pinned here rather
    // than read off the page.
    const rates = slides.findIndex((s) => s.includes('>Le tariffe<'))
    const services = slides.findIndex((s) => s.includes('>I nostri servizi<'))
    expect(rates).toBeGreaterThan(0)
    expect(services).toBe(rates + 1)
    expect(slides[rates]).toContain('Sono le giornate delle persone, qualunque strada scegli. Con Team guidato selezione, contratto e CTO sono nel prezzo.')
    const slide = slides[services] ?? ''
    expect(slide).toContain('<h3 style="font-size: 56px; white-space: nowrap;">Team guidato</h3>')
    expect(slide).not.toContain('>Ricerca</h3>')
    expect(slide).not.toContain('data-count="400"')
    expect(slide).toContain('>Su misura</div>')
    expect(slide).toContain('Pensiamo a tutto noi. Il prezzo segue il progetto.')
    expect(slide).toContain('<h3 style="font-size: 56px; white-space: nowrap;">Team builder</h3>')
    expect(slide).toContain('>Gratis</div>')
    expect(slide).toContain('Fai da te. Paghi solo chi assumi.')
    expect(slide).toContain('<h3 style="font-size: 56px; white-space: nowrap;">Talent cloud</h3>')
    // The heading said «Private» until REB-586 renamed it after slide 12's kicker; the
    // restriction now lives in the description and this line is what keeps it there.
    expect(slide).toContain('Solo per le aziende che ammettiamo.')
    expect(slide).toContain('Ricerca continua: apri una posizione')
    expect(slide).toContain('<small>da</small> <span data-count="100">100</span><small>&nbsp;€</small>')
    expect(slide).toContain('al giorno, in abbonamento mensile, per posizione aperta.')
    expect(slide).not.toContain('data-count="3000"')
  })

  it('promises the names within 48 hours and the CTO with the guided team', () => {
    // REB-686: the offer slide, the services slide and the flow slide say the same
    // delay, and the CTO is the guided team's on each of them.
    expect(page).not.toMatch(/sette giorni|7 giorni|una settimana/i)
    expect(page).toContain('Il freelance giusto entro 48 ore.')
    expect(page).toContain('<h3>48 ore</h3>')
    expect(page).toContain('Con Team guidato un CTO di rebase segue il progetto')
    expect(page).toContain('Parti da una call: entro 48 ore due o tre nomi giusti')
    expect(page).toContain('<span class="t">48 ore</span><small>per ricevere due o tre nomi giusti</small>')
    expect(page).toContain('di rebase con Team guidato, che segue il progetto fino alla fine')
  })

  it('sells the talent cloud on its own slide the way the services slide does', () => {
    // REB-684: the slide after the team builder's describes the offer, not only the
    // tool: the search that runs for the whole subscription, then what is inside.
    const slide = slides.find((s) => s.includes('>Il talent cloud<')) ?? ''
    expect(slide).toContain('Una posizione aperta, <span class="accent">una ricerca che non si ferma</span>. Per le aziende che ammettiamo.')
    for (const point of ['Ricerca continua', 'Profili completi', 'Richiesta diretta', 'Abbonamento mensile']) expect(slide).toContain(`<h3 style="font-size: 46px;">${point}</h3>`)
    expect(slide.match(/<h3 style="font-size: 46px;">/g)).toHaveLength(4)
    expect(slide).toContain("Per tutta la durata dell'abbonamento cerchiamo nella community e fuori, e ti portiamo i profili che passano la selezione.")
    expect(slide).toContain('Da 100 € al giorno per posizione. Cambi posizione quando vuoi; si chiede da letsrebase.com/hub/team.')
    expect(slide).not.toContain('>Su richiesta</h3>')
  })

  it('names no presenter on its cover, since more than one person shows it', () => {
    const cover = slides[0] ?? ''
    expect(cover).toContain('>letsrebase.com</p>')
    expect(cover).not.toContain('Ivan Sala')
  })
})

describe('privacy.html', () => {
  const page = html['privacy.html']

  it('discloses the work profile: what comes in, who sees it, how long, on what basis', () => {
    // REB-1139. Facts, not markup: the section has to say each of these.
    const start = page.indexOf('Il profilo di lavoro</h2>')
    expect(start).toBeGreaterThan(-1)
    const text = page
      .slice(start, page.indexOf('<h2>', start + 1))
      .replace(/<[^>]+>/g, ' ')
      .replace(/\s+/g, ' ')
    for (const fact of [
      'facoltativo',
      'rebase-verify',
      'non arriva niente a rebase',
      'profilo in formato json, senza nomi di clienti, prodotti, persone o repository',
      'niente log',
      'niente codice',
      'una persona di rebase',
      '«Verificato da rebase»',
      'le aziende con cui lavoriamo possono vedere il riassunto, gli ambiti di lavoro e i settori dei progetti rappresentativi del tuo profilo, insieme al tuo nome e alla tua scheda',
      'fornitore di intelligenza artificiale',
      'al massimo 12 mesi dall\'invio',
      'puoi cancellarlo prima dalla tua area, oppure scrivendoci',
      'resta il «Verificato da rebase»: per toglierlo scrivici',
      'consenso',
    ]) {
      expect(text.toLowerCase()).toContain(fact.toLowerCase())
    }
    expect(page).toContain('https://github.com/letsrebase/verify/blob/main/PRIVACY.md')
  })

  it('names both restricted Gmail scopes, in full', () => {
    // Spec 13, criterion 26. Not pedantry: Google's review of a restricted scope
    // checks that the privacy policy states what the application does with the
    // data. Without this text 5B-1 stays in Testing, where a consumer refresh
    // token expires every seven days.
    expect(page).toContain('https://www.googleapis.com/auth/gmail.readonly')
    expect(page).toContain('https://www.googleapis.com/auth/gmail.send')
  })

  it('says what is read, what is stored, and what is never touched', () => {
    for (const claim of [
      'indirizzi email già presenti',
      'non leggiamo',
      'non trasferiamo',
      'sul tuo server',
      'revocare',
    ]) {
      expect(page.toLowerCase()).toContain(claim.toLowerCase())
    }
  })

  it('says what the customer proposals read, and that they store nothing', () => {
    // REB-223 reads the owner's sent mail to propose customers, which the first text
    // ruled out («non elenca la tua casella»). The Google review compares the policy
    // with what the app does (REB-410), so the two move together.
    for (const claim of ['hai scritto tu', 'mittente', 'non l\'oggetto', 'non salva nulla']) {
      expect(page.toLowerCase()).toContain(claim.toLowerCase())
    }
    expect(page).not.toContain('non elenca la tua casella')
  })

  it('names both Drive scopes and the Limited Use commitment', () => {
    // The verification of a restricted scope asks the policy for the exact scopes and
    // for the User Data Policy's Limited Use statement, linked (REB-410).
    expect(page).toContain('https://www.googleapis.com/auth/drive.readonly')
    expect(page).toContain('https://www.googleapis.com/auth/drive.file')
    expect(page).toContain('https://developers.google.com/terms/api-services-user-data-policy')
    expect(page).toContain('Limited Use')
  })

  it('names the scopes it deliberately does not ask for', () => {
    // The consent screen shows what is requested; the policy is where "and not
    // these" belongs. gmail.modify would let the product touch the mailbox, and
    // it never does: the state lives in the CRM.
    expect(page).toContain('gmail.modify')
    expect(page).toContain('https://mail.google.com/')
  })

  it('gives a date, so a reviewer can tell when it was last true', () => {
    expect(page).toMatch(/<time datetime="\d{4}-\d{2}-\d{2}">/)
  })
})

describe('terms.html', () => {
  const page = html['terms.html']

  it('is honest that there is no service being provided', () => {
    for (const claim of ['nessuna garanzia', 'software', 'licenza']) {
      expect(page.toLowerCase()).toContain(claim)
    }
    expect(page).not.toMatch(/abbonamento|canone|SLA/i)
  })
})

describe('startup.html (REB-1237)', () => {
  const page = html['startup.html']

  it('is one click from the home, where art. 25 c. 11 DL 179/2012 wants it', () => {
    expect(html['index.html']).toMatch(/<a class="quiet-link" href="\/startup">/)
  })

  it('has a filled row for each of the ten items of art. 25 c. 12, in the law\'s order', () => {
    const rows = [...page.matchAll(/<th scope="row">([^<]+)<\/th>\s*<td>([\s\S]*?)<\/td>/g)]
    expect(rows.map((row) => row[1])).toEqual([
      'Costituzione e notaio',
      'Sede principale e sedi periferiche',
      'Oggetto sociale',
      'Attività, ricerca e sviluppo',
      'Soci',
      'Società partecipate',
      'Titoli di studio ed esperienze di soci e personale',
      'Relazioni con incubatori certificati, investitori, università e centri di ricerca',
      'Ultimo bilancio depositato',
      'Diritti di privativa su proprietà industriale e intellettuale',
    ])
    for (const [, item, value] of rows) expect(value!.replace(/<[^>]+>/g, '').trim(), item).not.toBe('')
  })

  it('gives the R&D forecast as a percentage, never as an amount', () => {
    // Up to the footer, whose company line legitimately states the share capital.
    const main = page.match(/<main[\s\S]*<footer/)![0]
    expect(main).toContain('31,8%')
    expect(main).not.toMatch(/€|\beuro\b|\b\d{1,3}\.\d{3}\b/i)
  })
})

describe('pigrocrm.html structured data (REB-701)', () => {
  const page = html['pigrocrm.html']

  it('describes the CRM as a SoftwareApplication, with only what the site already says', () => {
    const scripts = [...page.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    expect(scripts).toHaveLength(1)
    const app = JSON.parse(scripts[0]![1]!)
    expect(Object.keys(app).sort()).toEqual(
      [
        '@context', '@type', '@id', 'name', 'url', 'description', 'applicationCategory', 'inLanguage',
        'featureList', 'offers', 'isAccessibleForFree', 'publisher',
      ].sort(),
    )
    expect(app).toMatchObject({
      '@type': 'SoftwareApplication',
      name: 'PigroCRM',
      url: `${SITE_HOST}/pigrocrm`,
      offers: { '@type': 'Offer', price: '0', priceCurrency: 'EUR' },
    })
    // The publisher is the home's own Organization: same @id, name and url.
    const home = JSON.parse(html['index.html'].match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)![1]!)
    const organization = home['@graph'].find((node: { '@type': string }) => node['@type'] === 'Organization')
    expect(app.publisher).toEqual({
      '@type': 'Organization',
      '@id': organization['@id'],
      name: organization.name,
      url: organization.url,
    })
    expect(app.description).toBe(meta(page, 'description'))
    // The four features are the four card titles of «Cosa c'è dentro», read off the page.
    for (const feature of app.featureList as string[]) expect(page).toContain(`<h3>${feature}</h3>`)
    // Free is what the home's FAQ answers to «Quanto costa entrare?».
    const cost = faq(html['index.html']).find((q) => q.question === 'Quanto costa entrare?')
    expect(cost?.answerHtml).toMatch(/^Niente\./)
  })
})

describe('who to write to, and who stands behind the site (REB-704)', () => {
  it('names the legal entity, its seat and its tax identifiers on the two policy pages, with ciao@ as the address', () => {
    for (const name of ['privacy.html', 'terms.html'] as const) {
      const page = html[name].replace(/\s+/g, ' ')
      expect(page, name).toContain(
        '<strong>Rebase S.r.l.</strong>, con sede legale in Via Podgora 11, 20122 Milano (MI), partita IVA e codice fiscale 14971460960, PEC',
      )
      expect(page, name).toContain('href="mailto:rebase.srl@legalmail.it"')
      expect(page, name).toContain('href="mailto:ciao@letsrebase.com"')
    }
  })

  it('names Rebase S.r.l. in the meta descriptions and the liability clause, and no one else', () => {
    expect(meta(html['privacy.html'], 'og:description')).toMatch(/^Titolare Rebase S\.r\.l\. /)
    expect(meta(html['terms.html'], 'description')).toContain('A quali condizioni Rebase S.r.l. offre')
    expect(html['terms.html']).toContain('Rebase S.r.l. non risponde di perdite di dati')
    const decks = ['company.html', 'pitch.html', 'talks/technical-interviews.html'] as const
    for (const name of [...PAGES, ...decks] as const) {
      const page = (decks as readonly string[]).includes(name) ? readFileSync(join(__dirname, name), 'utf-8') : html[name as (typeof PAGES)[number]]
      expect(page, name).not.toMatch(/humancraft|14518240\d{3}/i)
    }
  })

  it('shows the company line of the srl in the footer of every page, the decks on their closing slide', () => {
    const line =
      'Rebase S.r.l. · Via Podgora 11, 20122 Milano · P.IVA e C.F. 14971460960 · REA MI-2819107 · Capitale sociale 10.000 € (versato 2.500 €)'
    for (const name of ['index.html', 'pigrocrm.html', 'privacy.html', 'terms.html', 'startup.html', 'company.html', 'pitch.html', 'talks/technical-interviews.html'] as const) {
      const page = readFileSync(join(__dirname, name), 'utf-8')
      const footers = [...page.matchAll(/<footer\b[\s\S]*?<\/footer>/g)].map((m) => m[0])
      expect(footers.length, name).toBeGreaterThan(0)
      expect(footers.at(-1), name).toContain(line)
    }
  })

  it('carries no personal address and no link to the studio on any public page', () => {
    for (const name of PAGES) {
      expect(html[name], name).not.toMatch(/ivansala@|humancraft\.tech/)
    }
  })
})
