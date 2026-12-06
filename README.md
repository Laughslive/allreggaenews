# allreggaenews.com

A reggae and dancehall news site that keeps itself up to date:

- **News sites and artist websites**: every 2 hours a GitHub Action reads their RSS feeds and saves the latest headlines to `public/data/news.json`. The site shows the headline, a short teaser and a link to the original story.
- **Instagram and Facebook**: paste post links into `public/data/social.json` and they show as official embeds in the sidebar.
- **Hosting**: Cloudflare Pages, free. Every time the Action saves new headlines, Cloudflare republishes the site on its own.

```
sources.json                    ← the list of news sites and artist feeds
scripts/fetch-feeds.mjs         ← reads the feeds (no installs needed)
.github/workflows/update-news.yml  ← runs it every 2 hours
public/index.html               ← the website
public/data/news.json           ← headlines (written by the Action)
public/data/social.json         ← Instagram / Facebook post links (you edit)
```

---

## Setup (about 30 minutes, one time)

### 1. Put the files on GitHub

1. On github.com, click **New repository**. Name it `allreggaenews`, leave everything else as is, click **Create repository**.
2. Easiest way to upload: install **GitHub Desktop** (desktop.github.com), choose *File → Add local repository*, pick the unzipped `allreggaenews` folder, then **Publish repository** to the one you just made.
   - If you upload by dragging files into the github.com page instead: Macs hide the `.github` folder, so it gets skipped. After uploading, click **Add file → Create new file**, type `.github/workflows/update-news.yml` as the name, paste in the contents of that file, and commit.

### 2. Let the Action save headlines

1. In the repo: **Settings → Actions → General**.
2. Under *Workflow permissions*, pick **Read and write permissions**. Save.
3. Go to the **Actions** tab, click **Update reggae news**, then **Run workflow**. After a minute, `public/data/news.json` should be full of stories. From then on it runs by itself every 2 hours.

### 3. Host it on Cloudflare Pages

1. In the Cloudflare dashboard: **Workers & Pages → Create → Pages → Connect to Git**.
2. Pick the `allreggaenews` repo.
3. Build settings:
   - Framework preset: **None**
   - Build command: *(leave empty)*
   - Build output directory: **`public`**
4. **Save and Deploy**. You'll get a `something.pages.dev` address to check it.

### 4. Point allreggaenews.com at it

In the Pages project: **Custom domains → Set up a custom domain → allreggaenews.com**. If the domain's DNS is already on Cloudflare, it's connected in a couple of clicks. Add `www.allreggaenews.com` too.

---

## Everyday editing (all in the github.com website, no tools needed)

### Add an Instagram or Facebook post

Open `public/data/social.json`, click the pencil icon, and add the link at the top of the list:

```json
{
  "posts": [
    { "url": "https://www.instagram.com/p/ABC123xyz/", "artist": "Koffee" },
    { "url": "https://www.facebook.com/somepage/posts/123456789", "artist": "Beres Hammond" }
  ]
}
```

Get the link from the post's **⋯ → Copy link** menu. Only public posts work; Stories can't be embedded. Commit, and the site updates in about a minute.

### Add a news site or artist website

Open `sources.json` and add a line. Most WordPress sites have a feed at `/feed`.

```json
{ "name": "Artist Name", "url": "https://artistsite.com/feed", "site": "https://artistsite.com", "type": "artist" }
```

- Use `"type": "news"` for news sites and `"type": "artist"` for an artist's own site.
- **YouTube channels work too**, which is great for artists who post videos:
  `https://www.youtube.com/feeds/videos.xml?channel_id=THEIR_CHANNEL_ID`
- For general news sites that cover more than reggae, add `"keywords": ["reggae", "dancehall"]` so only matching stories get through (see the Jamaica Observer entry).

If a feed stops working, the Action log (Actions tab) shows a ✗ next to it. The rest of the site keeps updating.

### Things you might want to change

- **How often it updates**: the `cron` line in `.github/workflows/update-news.yml`. Every 2 hours stays inside Cloudflare's free 500 builds a month; hourly would go over.
- **Contact email**: the footer of `public/index.html` says `hello@allreggaenews.com`.

## Ground rules this site follows

- Headlines and short teasers only, always linked to the publisher. Never copy whole articles.
- Social posts are shown with each platform's official embed, which keeps the artist's name, link and rights attached.
- X/Twitter isn't connected yet. It needs a paid X API account (pay per use) and can be added later.
