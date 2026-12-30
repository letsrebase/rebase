# website

letsrebase.com: the public site. Today that is the rebase landing at `/` and the
two policy pages (`/privacy`, `/terms`), with the company data a startup innovativa has
to publish at `/startup`; it is called `website` rather than `landing`
because it is expected to grow past those.

Eight HTML pages, eight scripts, four stylesheets. No React, no Tailwind, no router.
That absence is the requirement rather than an omission: this is the first page a
visitor loads, and it does not drag an application bundle behind it. The build takes
about 300 milliseconds. Anything added here should keep that true.

## Commands

```
pnpm --filter website dev        # :5173, with /api proxied to a running CRM API
pnpm --filter website build      # dist/
pnpm --filter website test       # vitest, no services, about a second
pnpm --filter website test:e2e   # Playwright against `vite preview` on :4173
pnpm --filter website lint
```

`WEBSITE_API_URL` repoints the dev and preview proxy (default `http://localhost:8000`).

## The pages

| Page | Served at | What it is |
|---|---|---|
| `src/index.html` | `letsrebase.com/` | The rebase landing: the team builder on the first screen (REB-676) with the community's claim and its two doors into the hub beside it, how it works, what is inside, the selection with the roles, the three services with a price each, the four voices, the events, the questions, the perks. Since 2026-09-11 (ORB-145); the five content sections were added by REB-605 |
| `src/pigrocrm.html` | `/pigrocrm` | PigroCRM's own page (ORB-159): one door into rebase beside a drawn Claude conversation, the four things inside, the guide, the closing box. Its own `pigrocrm.css` on top of `landing.css` |
| `src/privacy.html` | `/privacy` | Privacy notice |
| `src/terms.html` | `/terms` | Terms |
| `src/startup.html` | `/startup` | The data art. 25 c. 12 DL 179/2012 asks a startup innovativa to publish (REB-1237), one table row per item, linked from the home's footer. The comment above the table names the document behind each value: update the page when a filing changes one, and at the yearly confirmation of the requirements |
| `src/pitch.html` | `/pitch` | The pitch deck, nineteen slides with keyboard, swipe and wheel navigation; shared by link, `noindex`. Its own stylesheet, `pitch.css`; its pictures under `src/pitch/`; its script, `deck.js`, shared with the page below |
| `src/company.html` | `/company` | The deck for companies hiring a freelancer (REB-553): fifteen slides on the same stage, `pitch.css` and `deck.js`, the numbers, the selection, the day rates, the three services with a price each, the team builder, the talent cloud; shared by link, `noindex`. Its own picture under `src/company/` |
| `src/talks/technical-interviews.html` | `/talks/technical-interviews` | The deck of the talk *Technical interviews are useless in the AI era* (REB-1172), Ivan Sala and Lorenzo Fiore at AI Socratic, November 2026: nineteen slides in English on the same stage, `pitch.css` and `deck.js`, plus two full-colour slide styles of its own; shared by link, `noindex`. Two segments deep, so it names its files from the root (`/pitch.css`) |

The community page (its own signup form, at `/community`) is gone (REB-72): the name
301s to `/` now, a week after the landing had held the front door long enough that
nothing still pointed people at the old one. Its older name, `/orbiters`, answered the
same 301 until 2026-10-20 (REB-670) and is a 404 now. The
hub owns every signup since 2026-09-09 (REB-17), so the page's own form was not
carried forward.

The landing's two doors point at `/hub/freelance` and `/hub/companies`, the hub's
wizards, and the team builder in its hero (REB-676, `src/team.js`) asks the hub's own
`POST /api/hub/team/proposals` and sends the visitor to `/hub/team?proposal=<id>` for the
whole team, which the hub reads back by that id (REB-675); without JavaScript the form is
a GET to `/hub/team` with the description. Every one of those is served by the rebase hub
(`projects/hub`) on the same origin: they are the things this project does not own, and
why the dev server proxies `/api` and leaves `/hub/` alone. The hero's third door of
REB-608 went with the builder itself taking its place; the services band still carries
one.

## Measurement

Two trackers, and one door for both: `src/consent.js` shows the cookie notice and
injects the ChatGPT Ads pixel and PostHog only after «Va bene». Before that click no
page requests either host; a refusal is remembered. `src/pixel.test.ts` is the rule book
(which pages may carry a tracker, that no page carries one in its markup, that the
PostHog literals equal `shared/analytics`), `src/consent.test.ts` drives the gate in a
DOM, and `e2e/site.spec.ts` watches the network. The policy pages describe both in
`privacy.html` § Cookie e misurazione. Design: `docs/design/2026-09-12-posthog-analytics-design.md`.

## Colour, typeface and the mark

All three come from [`shared/brand`](../../shared/brand), and none of them may be
restated here:

- **Palette.** `src/palette-plugin.ts` reads the seven shared tokens out of
  `@rebase/brand/palette.css` at build time and prepends them to its two consumers
  (`landing.css`, `pitch.css`) as plain custom properties. The
  application consumes the same file as part of its Tailwind theme. A hex pasted into a
  stylesheet here is the fork both mechanisms exist to prevent, and the plugin fails the
  build if the palette stops being extractable.
- **Typeface.** Outfit, self-hosted, declared once in `@rebase/brand/font.css` and
  prepended the same way. Nothing is fetched from a CDN, on purpose: PigroCRM is sold
  on self-hosting, and a webfont request hands every visitor's IP to a third party.
- **The mark.** The four tiles are `.glyph` in `src/system.css` here, used by
  `landing.css` alone now that the community page is gone (REB-72), a second, larger
  drawing of the same four colours in `pitch.css` for the deck's own chrome, and
  Tailwind classes in `@rebase/ui`'s `brand-mark.tsx`. The first and third assert
  their order against
  `@rebase/brand/mark`, so those two cannot drift.

## How it is served

Its own container. `Dockerfile` builds the pages into an nginx image, `docker-compose.yml`
runs it on 127.0.0.1:8082 (8083 for preview), and `deploy/nginx.conf` inside the image
holds the path map: which extensionless path is which file, and a 404 for anything
else. That map and `src/path-map-plugin.ts` say the same
thing twice, once for production and once for the dev and preview servers. Change one
and change the other: `path-map-plugin.test.ts` reads `nginx.conf` and fails until you
have.

`robots.txt` (REB-109), `sitemap.xml` (REB-110) and `llms.txt` (REB-701) are a third
kind of build output, next to the pages and the hashed assets:
`src/path-map-plugin.ts`'s own `writeBundle` hook writes them straight into `dist/`,
since none has an HTML input in `vite.config.ts` to build it from. `GENERATED_PATHS` in
that file lists them, and is where the next file made this way goes. The same hook
copies the brand mark to `/assets/rebase-logo.svg`, a name that never changes, for the
Organization's logo.

What a search engine or an AI assistant reads about the site is derived from the pages,
never written a second time (`src/site-text.ts`). `llms.txt` lists the indexable pages
with their own `<title>` and meta description, the hub doors the home offers as
buttons, and the home's «Le domande» with their answers. The home's FAQPage structured
data is added at build time from that same section. The WebSite, Organization (home)
and SoftwareApplication (`/pigrocrm`) blocks are hand-written in the heads, and their
tests hold every value to something the site already says. So a new question in «Le
domande» needs no other edit; a new fact in a JSON-LD block needs the page to say it
first.

Search Console's domain property for `letsrebase.com` is owned by the team's Google
accounts; the sitemap is submitted there. Only the five pages in the sitemap are
meant to be indexed: `/pitch` and `/company` say `noindex`, the hub's SPA says
`noindex` on every route, and PigroCRM's host answers `Disallow: /`.

`deploy/letsrebase.conf` is the host's vhost: it terminates TLS and sends everything
here except what belongs to the other tenants of the origin: `/hub/`, `/api/hub/`,
`/api/community/signups` and `/health` go to the rebase hub (`projects/hub`), and
`/app` and `/app/` redirect to `pigro.letsrebase.com`, which is the CRM.

Deploys are `deploy-website.yml`: preview on a push to `main` that touched this project,
production on a `website-v<semver>` tag. Until 2026-09-09 this project had no deployable
of its own and was carried inside the CRM's web image; the four public paths that
answered on `pigro.letsrebase.com` are now 301s to this site, so a policy page has one
canonical copy.
